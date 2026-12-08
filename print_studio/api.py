"""Whitelisted endpoints used by the Print Format Builder workspace page."""

from __future__ import annotations

import json

import frappe
from frappe import _

from print_studio.matching import BLANK, KEEP, MAP

LAYOUT_TYPES = {
    "Section Break",
    "Column Break",
    "Tab Break",
    "HTML",
    "Button",
    "Password",
    "Fold",
    "Heading",
}


def check_access(doctype: str) -> None:
    if not frappe.has_permission("Print Format", "create"):
        frappe.throw(_("You need permission to create Print Formats."), frappe.PermissionError)
    if not frappe.db.exists("DocType", doctype):
        frappe.throw(_("DocType {0} not found.").format(doctype))
    meta = frappe.get_meta(doctype)
    if meta.istable or meta.issingle:
        frappe.throw(_("Choose a normal DocType such as Sales Order (not a child table or single)."))


def field_catalog(doctype: str) -> list[dict]:
    """Every printable field of the DocType, plus the fields of its child tables."""
    meta = frappe.get_meta(doctype)
    catalog = [{"value": "name", "label": _("ID"), "fieldtype": "Data"}]
    tables = []
    for df in meta.fields:
        if not df.fieldname or df.fieldtype in LAYOUT_TYPES:
            continue
        if df.fieldtype == "Table" and df.options:
            tables.append(df)
            continue
        if df.fieldtype == "Table MultiSelect":
            continue
        catalog.append(
            {"value": df.fieldname, "label": _(df.label or df.fieldname), "fieldtype": df.fieldtype}
        )
    for table in tables:
        table_label = _(table.label or table.fieldname)
        catalog.append(
            {
                "value": f"{table.fieldname}.idx",
                "label": _("Sr No"),
                "fieldtype": "Int",
                "table": table.fieldname,
                "table_label": table_label,
            }
        )
        for df in frappe.get_meta(table.options).fields:
            if not df.fieldname or df.fieldtype in LAYOUT_TYPES or df.fieldtype == "Table":
                continue
            catalog.append(
                {
                    "value": f"{table.fieldname}.{df.fieldname}",
                    "label": _(df.label or df.fieldname),
                    "fieldtype": df.fieldtype,
                    "table": table.fieldname,
                    "table_label": table_label,
                }
            )
    return catalog


@frappe.whitelist()
def get_field_options(doctype: str) -> list[dict]:
    check_access(doctype)
    return field_catalog(doctype)


@frappe.whitelist(methods=["POST"])
def create_job(doctype: str, file_url: str, comments: str = "", print_format_name: str = "") -> str:
    check_access(doctype)
    if not file_url:
        frappe.throw(_("Attach the reference format first."))
    file_name = frappe.db.get_value("File", {"file_url": file_url}, "name")
    if not file_name:
        frappe.throw(_("The attached file was not found."))
    frappe.get_doc("File", file_name).check_permission("read")
    job = frappe.get_doc(
        {
            "doctype": "Print Studio Job",
            "reference_doctype": doctype,
            "reference_file": file_url,
            "comments": (comments or "")[:5000],
            "print_format_name": (print_format_name or "").strip()[:100],
            "status": "Queued",
        }
    )
    job.insert()
    return job.name


@frappe.whitelist(methods=["POST"])
def retry_job(job_name: str) -> None:
    """Read the file again (e.g. after the worker was down or the job failed)."""
    from print_studio.print_studio.doctype.print_studio_job.print_studio_job import enqueue_job

    job = frappe.get_doc("Print Studio Job", job_name)
    job.check_permission("write")
    check_access(job.reference_doctype)
    job.db_set({"status": "Queued", "error_log": ""})
    enqueue_job(job.name)


@frappe.whitelist()
def get_job(job_name: str) -> dict:
    job = frappe.get_doc("Print Studio Job", job_name)
    job.check_permission("read")
    options = []
    if frappe.db.exists("DocType", job.reference_doctype):
        options = field_catalog(job.reference_doctype)
    table = None
    if job.layout_json:
        layout = json.loads(job.layout_json)
        table = (layout.get("table") or {}).get("field")
    preview_name = None
    if job.print_format and frappe.has_permission(job.reference_doctype, "read"):
        found = frappe.get_list(job.reference_doctype, limit=1, pluck="name", order_by="modified desc")
        preview_name = found[0] if found else None
    return {
        "name": job.name,
        "status": job.status,
        "reference_doctype": job.reference_doctype,
        "reference_file": job.reference_file,
        "comments": job.comments,
        "print_format_name": job.print_format_name,
        "print_format": job.print_format,
        "error": job.error_log,
        "table": table,
        "preview_name": preview_name,
        "mappings": [
            {
                "name": row.name,
                "kind": row.kind,
                "detected_label": row.detected_label,
                "sample_value": row.sample_value,
                "action": row.action,
                "target_field": row.target_field,
                "confidence": row.confidence,
                "match_score": row.match_score,
            }
            for row in job.mappings
        ],
        "options": options,
    }


@frappe.whitelist(methods=["POST"])
def save_mappings(job_name: str, mappings: str, print_format_name: str = "") -> str:
    """Store the user's mapping choices and (re)build the print format."""
    from print_studio.jobs import build_print_format

    job = frappe.get_doc("Print Studio Job", job_name)
    job.check_permission("write")
    check_access(job.reference_doctype)
    if job.status in ("Queued", "Processing"):
        frappe.throw(_("The file is still being read. Try again in a moment."))
    if not job.layout_json:
        frappe.throw(_("This job has no layout. Create a new job."))
    choices = frappe.parse_json(mappings) or []
    if not isinstance(choices, list):
        frappe.throw(_("Invalid mappings."))
    valid = {o["value"]: o for o in field_catalog(job.reference_doctype)}
    table = (json.loads(job.layout_json).get("table") or {}).get("field")
    by_name = {row.name: row for row in job.mappings}
    for choice in choices:
        row = by_name.get(choice.get("name"))
        if not row:
            continue
        action = choice.get("action")
        target = (choice.get("target_field") or "").strip()
        if action not in (MAP, KEEP, BLANK):
            frappe.throw(_("Row {0}: choose an action.").format(row.idx))
        if action == MAP:
            option = valid.get(target)
            if not option:
                frappe.throw(_("Row {0} ({1}): choose a field.").format(row.idx, row.detected_label))
            if row.kind == "Column" and option.get("table") != table:
                frappe.throw(
                    _("Row {0} ({1}): pick a field from the {2} table.").format(
                        row.idx, row.detected_label, table
                    )
                )
            if row.kind == "Field" and option.get("table"):
                frappe.throw(
                    _("Row {0} ({1}): table fields can only be used in table columns.").format(
                        row.idx, row.detected_label
                    )
                )
        row.action = action
        row.target_field = target if action == MAP else ""
    if print_format_name:
        job.print_format_name = print_format_name.strip()[:100]
    build_print_format(job)
    job.status = "Completed"
    job.error_log = ""
    job.save()
    return job.print_format
