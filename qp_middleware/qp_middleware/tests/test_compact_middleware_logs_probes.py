import json
import os
import sys
import types
import unittest

fake_frappe = types.ModuleType("frappe")
fake_frappe.db = None
sys.modules["frappe"] = fake_frappe

from qp_middleware.patches import compact_middleware_logs  # noqa: E402


class FakeDB:

    def __init__(self, rows_by_doctype):
        self.rows_by_doctype = {
            doctype: list(names) for doctype, names in rows_by_doctype.items()
        }
        self.selects = []
        self.deletes = []
        self.commits = 0
        self.interrupt_on_select = None
        self._select_count = 0

    def sql(self, query, params=None, as_list=False):
        if query.startswith("SELECT name FROM `tabVersion`"):
            doctype, limit = params
            self._select_count += 1
            if self.interrupt_on_select == self._select_count:
                raise RuntimeError("interruption")
            selected = self.rows_by_doctype.get(doctype, [])[:limit]
            self.selects.append((doctype, limit, as_list))
            return [[name] for name in selected]
        if query.startswith("DELETE FROM `tabVersion`"):
            names, = params
            self.deletes.append(list(names))
            for doctype in self.rows_by_doctype:
                self.rows_by_doctype[doctype] = [
                    name for name in self.rows_by_doctype[doctype]
                    if name not in names
                ]
            return None
        raise AssertionError("Consulta no esperada: {0}".format(query))

    def commit(self):
        self.commits += 1


class TestCompactMiddlewareLogsProbes(unittest.TestCase):
    DOCTYPES = (
        "qp_md_Document",
        "qp_md_invoice_sync",
        "qp_md_Patient",
        "qp_md_PatientSyncLog",
        "qp_md_DimensionPatient",
    )

    def _use(self, rows):
        db = FakeDB(rows)
        compact_middleware_logs.frappe.db = db
        return db

    def _rows(self, counts):
        rows = {}
        idx = 0
        for doctype, count in counts.items():
            rows[doctype] = []
            for _ in range(count):
                idx += 1
                rows[doctype].append("v{0:05d}".format(idx))
        return rows

    def test_default_batch_1000_and_commit_per_batch(self):
        db = self._use(self._rows({"qp_md_Document": 2500}))
        res = compact_middleware_logs.run(ref_doctypes="qp_md_Document")
        self.assertEqual(res, {"qp_md_Document": 2500})
        self.assertEqual([len(d) for d in db.deletes], [1000, 1000, 500])
        self.assertEqual(db.commits, 3)
        self.assertTrue(all(limit == 1000 for _, limit, _ in db.selects))
        self.assertTrue(all(as_list is True for _, _, as_list in db.selects))

    def test_string_args_filter_dups_and_unrelated_untouched(self):
        rows = self._rows({dt: 1 for dt in self.DOCTYPES})
        rows["qp_md_Glosa"] = ["g1"]
        db = self._use(rows)
        res = compact_middleware_logs.run(
            ref_doctypes=" qp_md_Patient , qp_md_Document , qp_md_Patient ",
            batch_size="1",
            sleep_seconds="0",
        )
        self.assertEqual(res, {"qp_md_Patient": 1, "qp_md_Document": 1})
        self.assertEqual(db.rows_by_doctype["qp_md_Glosa"], ["g1"])
        self.assertEqual(
            db.rows_by_doctype["qp_md_invoice_sync"],
            rows["qp_md_invoice_sync"],
        )

    def test_sleep_seconds_optional(self):
        original_time = compact_middleware_logs.time
        calls = []
        compact_middleware_logs.time = types.SimpleNamespace(
            sleep=lambda seconds: calls.append(seconds)
        )
        try:
            self._use(self._rows({"qp_md_Document": 5}))
            res = compact_middleware_logs.run(
                ref_doctypes="qp_md_Document",
                batch_size=2,
                sleep_seconds="0.25",
            )
            self.assertEqual(res, {"qp_md_Document": 5})
            self.assertTrue(calls)
            self.assertTrue(all(call == 0.25 for call in calls))
            calls[:] = []
            self._use(self._rows({"qp_md_Document": 1}))
            compact_middleware_logs.run(
                ref_doctypes="qp_md_Document",
                batch_size=2,
                sleep_seconds=0,
            )
            self.assertEqual(calls, [])
        finally:
            compact_middleware_logs.time = original_time

    def test_resumable_after_interruption(self):
        rows = self._rows({"qp_md_Document": 2500, "qp_md_Patient": 1})
        db = self._use(rows)
        db.interrupt_on_select = 3
        with self.assertRaises(RuntimeError):
            compact_middleware_logs.run(
                ref_doctypes="qp_md_Document", batch_size=1000
            )
        self.assertEqual(len(db.rows_by_doctype["qp_md_Document"]), 500)
        self.assertEqual(
            db.rows_by_doctype["qp_md_Patient"],
            rows["qp_md_Patient"],
        )
        self.assertEqual(db.commits, 2)
        db.interrupt_on_select = None
        res = compact_middleware_logs.run(
            ref_doctypes="qp_md_Document", batch_size=1000
        )
        self.assertEqual(res, {"qp_md_Document": 500})
        self.assertEqual(db.rows_by_doctype["qp_md_Document"], [])
        self.assertEqual(db.commits, 3)

    def test_validation_errors_do_not_touch_data(self):
        for kwargs in [
            dict(ref_doctypes="qp_md_NoExiste"),
            dict(ref_doctypes=["qp_md_Document", "qp_md_NoExiste"]),
            dict(ref_doctypes=""),
            dict(ref_doctypes=[]),
            dict(ref_doctypes="qp_md_Document", batch_size=0),
            dict(ref_doctypes="qp_md_Document", batch_size=-1),
            dict(ref_doctypes="qp_md_Document", batch_size="0"),
            dict(ref_doctypes="qp_md_Document", sleep_seconds=-0.1),
        ]:
            with self.subTest(kwargs=kwargs):
                rows = self._rows(
                    {"qp_md_Document": 2, "qp_md_Patient": 1}
                )
                db = self._use(rows)
                with self.assertRaises(ValueError):
                    compact_middleware_logs.run(**kwargs)
                self.assertEqual(db.selects, [])
                self.assertEqual(db.deletes, [])
                self.assertEqual(db.commits, 0)
                self.assertEqual(db.rows_by_doctype, rows)

    def test_json_track_changes_scope(self):
        base = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "doctype"
        )
        seen = set()
        for folder in os.listdir(base):
            path = os.path.join(base, folder, folder + ".json")
            if not os.path.isfile(path):
                continue
            with open(path) as handle:
                data = json.load(handle)
            name = data.get("name")
            seen.add(name)
            if name in self.DOCTYPES:
                self.assertEqual(data.get("track_changes"), 0, name)
            else:
                self.assertEqual(data.get("track_changes"), 1, name)
        self.assertTrue(set(self.DOCTYPES).issubset(seen))

    def test_not_registered_in_patches_txt(self):
        patches = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "..",
            "..",
            "patches.txt",
        )
        with open(patches) as handle:
            content = handle.read()
        self.assertNotIn("compact_middleware_logs", content)


if __name__ == "__main__":
    unittest.main()
