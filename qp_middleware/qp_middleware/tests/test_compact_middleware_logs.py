import json
import os
import sys
import unittest
from unittest.mock import MagicMock

fake_frappe = MagicMock()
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

    def sql(self, query, params=None, as_list=False):
        if query.startswith("SELECT name FROM `tabVersion`"):
            doctype, limit = params
            self.selects.append((doctype, limit))
            rows = self.rows_by_doctype.get(doctype, [])
            return [[name] for name in rows[:limit]]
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


class TestCompactMiddlewareLogs(unittest.TestCase):

    def _db(self, rows_by_doctype):
        db = FakeDB(rows_by_doctype)
        fake_frappe.db = db
        return db

    def test_default_purga_los_5_doctypes(self):
        db = self._db({
            "qp_md_Document": ["v1", "v2", "v3"],
            "qp_md_invoice_sync": ["v4"],
        })
        result = compact_middleware_logs.run()
        self.assertEqual(result, {
            "qp_md_Document": 3,
            "qp_md_invoice_sync": 1,
            "qp_md_Patient": 0,
            "qp_md_PatientSyncLog": 0,
            "qp_md_DimensionPatient": 0,
        })
        self.assertEqual(db.deletes, [["v1", "v2", "v3"], ["v4"]])
        self.assertEqual(db.commits, 2)
        self.assertEqual(
            [doctype for doctype, _ in db.selects],
            [
                "qp_md_Document",
                "qp_md_Document",
                "qp_md_invoice_sync",
                "qp_md_invoice_sync",
                "qp_md_Patient",
                "qp_md_PatientSyncLog",
                "qp_md_DimensionPatient",
            ],
        )

    def test_purga_por_lotes(self):
        db = self._db({"qp_md_Document": ["v1", "v2", "v3", "v4", "v5"]})
        result = compact_middleware_logs.run(
            ref_doctypes="qp_md_Document", batch_size=2
        )
        self.assertEqual(result, {"qp_md_Document": 5})
        self.assertEqual(db.deletes, [["v1", "v2"], ["v3", "v4"], ["v5"]])
        self.assertEqual(db.commits, 3)
        self.assertEqual(db.rows_by_doctype["qp_md_Document"], [])

    def test_filtro_por_doctype_no_toca_otros(self):
        db = self._db({
            "qp_md_Document": ["v1"],
            "qp_md_Patient": ["v2"],
        })
        result = compact_middleware_logs.run(ref_doctypes="qp_md_Patient")
        self.assertEqual(result, {"qp_md_Patient": 1})
        self.assertEqual(db.deletes, [["v2"]])
        self.assertEqual(db.rows_by_doctype["qp_md_Document"], ["v1"])

    def test_lista_duplicada_se_normaliza(self):
        db = self._db({"qp_md_Patient": ["v1"]})
        result = compact_middleware_logs.run(
            ref_doctypes=["qp_md_Patient", "qp_md_Patient"]
        )
        self.assertEqual(result, {"qp_md_Patient": 1})
        self.assertEqual(len(db.deletes), 1)

    def test_doctype_invalido(self):
        with self.assertRaises(ValueError):
            compact_middleware_logs.run(ref_doctypes="qp_md_NoExiste")

    def test_lista_vacia(self):
        with self.assertRaises(ValueError):
            compact_middleware_logs.run(ref_doctypes="")

    def test_batch_invalido(self):
        self._db({"qp_md_Document": ["v1"]})
        with self.assertRaises(ValueError):
            compact_middleware_logs.run(batch_size=0)

    def test_idempotente_tabla_vacia(self):
        db = self._db({})
        result = compact_middleware_logs.run()
        self.assertEqual(result, {
            "qp_md_Document": 0,
            "qp_md_invoice_sync": 0,
            "qp_md_Patient": 0,
            "qp_md_PatientSyncLog": 0,
            "qp_md_DimensionPatient": 0,
        })
        self.assertEqual(db.deletes, [])
        self.assertEqual(db.commits, 0)

    def test_json_track_changes_cero(self):
        base = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "doctype"
        )
        for doctype in compact_middleware_logs.VERSION_REF_DOCTYPES:
            folder = doctype.lower()
            path = os.path.join(base, folder, folder + ".json")
            with open(path) as handle:
                data = json.load(handle)
            self.assertEqual(
                data.get("track_changes"), 0,
                "{0} debe tener track_changes 0".format(doctype),
            )


if __name__ == "__main__":
    unittest.main()
