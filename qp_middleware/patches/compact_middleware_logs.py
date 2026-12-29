import time

import frappe

VERSION_REF_DOCTYPES = (
    "qp_md_Document",
    "qp_md_invoice_sync",
    "qp_md_Patient",
    "qp_md_PatientSyncLog",
    "qp_md_DimensionPatient",
)
VERSION_DELETE_BATCH = 1000
VERSION_SLEEP_SECONDS = 0.0


def _normalize_ref_doctypes(ref_doctypes):
    if ref_doctypes is None or ref_doctypes == "all":
        return list(VERSION_REF_DOCTYPES)
    if isinstance(ref_doctypes, str):
        ref_doctypes = [
            item.strip() for item in ref_doctypes.split(",") if item.strip()
        ]
    normalized = []
    for doctype in ref_doctypes:
        if doctype not in VERSION_REF_DOCTYPES:
            raise ValueError(
                "Doctype no permitido: {0}. Usar: all, {1}".format(
                    doctype, ", ".join(VERSION_REF_DOCTYPES)
                )
            )
        if doctype not in normalized:
            normalized.append(doctype)
    if not normalized:
        raise ValueError("Debe indicar al menos un doctype")
    return normalized


def _purge_version_rows(ref_doctype, batch_size=None, sleep_seconds=None):
    if batch_size is None:
        batch_size = VERSION_DELETE_BATCH
    if sleep_seconds is None:
        sleep_seconds = VERSION_SLEEP_SECONDS
    batch_size = int(batch_size)
    if batch_size < 1:
        raise ValueError("batch_size debe ser >= 1")
    sleep_seconds = float(sleep_seconds)
    if sleep_seconds < 0:
        raise ValueError("sleep_seconds debe ser >= 0")
    deleted = 0
    while True:
        rows = frappe.db.sql(
            "SELECT name FROM `tabVersion` "
            "WHERE ref_doctype = %s LIMIT %s",
            (ref_doctype, batch_size),
            as_list=True,
        ) or []
        if not rows:
            break
        names = [row[0] for row in rows]
        frappe.db.sql(
            "DELETE FROM `tabVersion` WHERE name IN %s",
            (tuple(names),),
        )
        frappe.db.commit()
        deleted += len(names)
        if sleep_seconds:
            time.sleep(sleep_seconds)
    return deleted


def run(ref_doctypes=None, batch_size=None, sleep_seconds=None):
    results = {}
    for doctype in _normalize_ref_doctypes(ref_doctypes):
        results[doctype] = _purge_version_rows(
            doctype, batch_size, sleep_seconds
        )
    return results
