from __future__ import annotations

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import nowdate

from print_studio.compiler import compile_layout
from print_studio.mapping_review import layout_from_decisions
from print_studio.validation import validate_layout


def check_access(doctype: str) -> None:
    settings = frappe.get_single("Print Studio Settings")
    roles = {row.role for row in settings.allowed_roles} or {"System Manager"}
    if not roles.intersection(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    if not frappe.has_permission("Print Format", "create") or not frappe.has_permission(
        doctype, "print"
    ):
        frappe.throw(
            _("Print and Print Format creation permissions are required"), frappe.PermissionError
        )
    meta = frappe.get_meta(doctype)
    if meta.istable or meta.issingle or meta.is_virtual:
        frappe.throw(_("Choose a non-virtual parent DocType"))


def schema_for(doctype: str) -> dict:
    meta = frappe.get_meta(doctype)
    fields = {}
    for field in meta.fields:
        if not field.fieldname or field.fieldtype in {
            "Section Break",
            "Column Break",
            "Tab Break",
            "HTML",
            "Button",
            "Password",
        }:
            continue
        info = {"label": field.label or field.fieldname, "fieldtype": field.fieldtype}
        if field.fieldtype == "Table" and field.options:
            child = frappe.get_meta(field.options)
            info["children"] = {
                f.fieldname: {"label": f.label or f.fieldname, "fieldtype": f.fieldtype}
                for f in child.fields
                if f.fieldname
                and f.fieldtype
                not in {"Section Break", "Column Break", "Tab Break", "HTML", "Button", "Password"}
            }
        fields[field.fieldname] = info
    return fields


def _job_for_current_user(job_name: str):
    job = frappe.get_doc("Print Studio Job", job_name)
    job.check_permission("read")
    if job.created_by != frappe.session.user and "System Manager" not in frappe.get_roles():
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    check_access(job.reference_doctype)
    return job


@frappe.whitelist()
def get_schema(doctype: str) -> dict:
    check_access(doctype)
    return schema_for(doctype)


@frappe.whitelist(methods=["POST"])
def start_analysis(
    doctype: str, file_name: str, comments: str = "", consent: int = 0, mode: str = "local"
) -> str:
    check_access(doctype)
    settings = frappe.get_single("Print Studio Settings")
    if mode not in {"local", "ai"}:
        frappe.throw(_("Invalid analysis mode."))
    if mode == "ai" and settings.require_consent and not frappe.utils.cint(consent):
        frappe.throw(
            _("Please acknowledge that the file will be sent to the configured AI provider.")
        )
    if mode == "ai" and (
        not settings.provider
        or not settings.model_name
        or not settings.get_password("api_key", raise_exception=False)
    ):
        frappe.throw(_("Configure an AI provider, model and API key in Print Studio Settings."))
    if len(comments or "") > 4000:
        frappe.throw(_("Comments are too long."))
    file = frappe.get_doc("File", file_name)
    file.check_permission("read")
    if not file.is_private or file.owner != frappe.session.user:
        frappe.throw(_("Upload your reference as a private file."), frappe.PermissionError)
    max_bytes = int(settings.max_upload_size_mb or 10) * 1024 * 1024
    if file.file_size and file.file_size > max_bytes:
        frappe.throw(_("The reference file exceeds the upload limit."))
    data = file.get_content()
    if not isinstance(data, bytes):
        frappe.throw(_("The reference file could not be read."))
    from print_studio.extraction import extract_reference

    try:
        extract_reference(data, max_bytes, int(settings.max_pages or 5))
    except ValueError as exc:
        frappe.throw(_("Invalid reference file: {0}").format(str(exc)))
    count = frappe.db.count("Print Studio Job", {"creation": [">=", nowdate()]})
    if count >= int(settings.daily_job_cap or 50):
        frappe.throw(_("The daily generation limit has been reached."))
    job = frappe.get_doc(
        {
            "doctype": "Print Studio Job",
            "reference_doctype": doctype,
            "uploaded_file": file.file_url,
            "comments": comments or "",
            "status": "Queued",
            "file_hash": hashlib.sha256(data).hexdigest(),
            "created_by": frappe.session.user,
            "consent_acknowledged": frappe.utils.cint(consent),
            "provider": settings.provider if mode == "ai" else "Local",
            "model": settings.model_name if mode == "ai" else "",
        }
    )
    job.insert()
    frappe.enqueue(
        "print_studio.jobs.run_analysis",
        studio_job=job.name,
        file_name=file.name,
        queue="long",
        timeout=600,
        enqueue_after_commit=True,
    )
    return job.name


@frappe.whitelist()
def get_analysis(job_name: str) -> dict:
    job = _job_for_current_user(job_name)
    return {
        "status": job.status,
        "reference_doctype": job.reference_doctype,
        "provider": job.provider,
        "error": job.error_log,
        "layout": json.loads(job.parsed_ir) if job.parsed_ir else None,
        "html": job.generated_html,
        "css": job.generated_css,
        "print_format": job.linked_print_format,
        "mappings": [
            {
                "detected_value": row.detected_value,
                "expression": row.expression,
                "confidence": row.confidence,
            }
            for row in job.mapping_decisions
        ],
    }


@frappe.whitelist(methods=["POST"])
def cancel_analysis(job_name: str) -> None:
    job = _job_for_current_user(job_name)
    status = frappe.db.get_value("Print Studio Job", job.name, "status", for_update=True)
    if status not in {"Queued", "Reading", "Analysing", "Mapping", "Building", "Validating"}:
        frappe.throw(_("This job can no longer be cancelled."))
    job.db_set("status", "Cancelled")


@frappe.whitelist(methods=["POST"])
def review_job_mappings(
    job_name: str, choices: str, modified: str, table_columns: str = "[]"
) -> None:
    job = _job_for_current_user(job_name)
    job.check_permission("write")
    if job.status not in {"Needs Review", "Ready"} or job.provider != "Local":
        frappe.throw(_("This job is not ready for local mapping review."))
    frappe.db.get_value("Print Studio Job", job.name, "name", for_update=True)
    job.reload()
    if str(job.modified) != modified:
        frappe.throw(_("This job changed. Reload it before applying mappings."))
    choices = frappe.parse_json(choices)
    table_columns = frappe.parse_json(table_columns)
    if not isinstance(choices, list) or len(choices) != len(job.mapping_decisions):
        frappe.throw(_("Review every detected element."))
    if not isinstance(table_columns, list) or len(table_columns) > 100:
        frappe.throw(_("Invalid table columns."))
    by_name = {row.name: row for row in job.mapping_decisions}
    reviewed = []
    for choice in choices:
        if not isinstance(choice, dict) or choice.get("name") not in by_name:
            frappe.throw(_("Invalid mapping selection."))
        row = by_name.pop(choice["name"])
        action, expression = choice.get("decision"), choice.get("expression", "")
        if action not in {"Map", "Hide"}:
            frappe.throw(_("Choose a field or hide every detected element."))
        reviewed.append({"row": row, "decision": action, "expression": expression})
    fields = schema_for(job.reference_doctype)
    already_mapped = {item["expression"] for item in reviewed if item["decision"] == "Map"}
    extra_columns = []
    for expression in table_columns:
        if not isinstance(expression, str) or expression.count(".") != 1:
            frappe.throw(_("Choose valid table columns."))
        table, column = expression.split(".")
        info = fields.get(table, {})
        if info.get("fieldtype") != "Table" or column not in info.get("children", {}):
            frappe.throw(_("Choose valid table columns."))
        if expression not in already_mapped:
            extra_columns.append({"decision": "Map", "expression": expression})
            already_mapped.add(expression)
    try:
        previous = json.loads(job.parsed_ir or "{}")
        layout = layout_from_decisions(reviewed + extra_columns, fields, previous.get("copies"))
        html, css = compile_layout(layout, fields)
        frappe.get_jenv().parse(html)
    except (ValueError, TypeError):
        frappe.throw(_("Choose valid fields and include at least one mapped element."))
    for item in reviewed:
        item["row"].decision = item["decision"]
        item["row"].expression = item["expression"] if item["decision"] == "Map" else ""
    for item in extra_columns:
        table, column = item["expression"].split(".")
        job.append(
            "mapping_decisions",
            {
                "detected_value": fields[table]["children"][column]["label"],
                "expression": item["expression"],
                "decision": "Map",
            },
        )
    job.update(
        {
            "parsed_ir": json.dumps(layout, ensure_ascii=False),
            "generated_html": html,
            "generated_css": css,
            "status": "Ready",
        }
    )
    job.save()


@frappe.whitelist(methods=["POST"])
def save_layout(doctype: str, title: str, layout: str) -> str:
    check_access(doctype)
    if not title or len(title) > 80:
        frappe.throw(_("Enter a title of at most 80 characters"))
    try:
        parsed_layout = frappe.parse_json(layout)
        fields = schema_for(doctype)
        warnings = validate_layout(parsed_layout, fields)
        if any(warning.get("possible_data") for warning in warnings):
            frappe.throw(_("The layout contains possible sample data. Remove it before saving."))
        html, css = compile_layout(parsed_layout, fields)
    except (ValueError, TypeError):
        frappe.throw(_("The layout contains invalid or unknown fields"))
    frappe.get_jenv().parse(html)
    base = f"{doctype} - {title.strip()}"
    name = base
    index = 2
    while frappe.db.exists("Print Format", name):
        name = f"{base} ({index})"
        index += 1
    doc = frappe.get_doc(
        {
            "doctype": "Print Format",
            "name": name,
            "print_format_for": "DocType",
            "doc_type": doctype,
            "standard": "No",
            "custom_format": 1,
            "print_format_type": "Jinja",
            "html": html,
            "css": css,
        }
    )
    doc.insert()
    return doc.name


@frappe.whitelist(methods=["POST"])
def apply_mapping_decisions(job_name: str, layout: str, decisions: str = "[]") -> dict:
    """Persist reviewed data-only layout; model output never becomes executable template code."""
    job = _job_for_current_user(job_name)
    if job.status not in {"Needs Review", "Ready"}:
        frappe.throw(_("This job is not ready for mapping review."))
    try:
        parsed_layout = frappe.parse_json(layout)
        parsed_decisions = frappe.parse_json(decisions)
        if not isinstance(parsed_decisions, list) or len(parsed_decisions) > 200:
            raise ValueError
        warnings = validate_layout(
            parsed_layout, schema_for(job.reference_doctype), job.extracted_text or ""
        )
        if any(warning.get("possible_data") for warning in warnings):
            frappe.throw(_("The layout contains possible sample data. Remove it before saving."))
        html, css = compile_layout(parsed_layout, schema_for(job.reference_doctype))
        frappe.get_jenv().parse(html)
    except (ValueError, TypeError):
        frappe.throw(_("The mapping decisions contain an invalid field or layout."))
    job.set("mapping_decisions", [])
    for decision in parsed_decisions:
        if not isinstance(decision, dict):
            frappe.throw(_("Invalid mapping decision."))
        element, action, field = (
            decision.get("element"),
            decision.get("action"),
            decision.get("field"),
        )
        if (
            not isinstance(element, str)
            or len(element) > 140
            or action not in {"Map", "Static Text", "Hide", "Blank"}
        ):
            frappe.throw(_("Invalid mapping decision."))
        if action == "Map" and (
            not isinstance(field, str) or field not in schema_for(job.reference_doctype)
        ):
            frappe.throw(_("Choose a field from the selected DocType."))
        job.append(
            "mapping_decisions",
            {"detected_value": element, "expression": field or "", "decision": action},
        )
    job.update(
        {
            "parsed_ir": json.dumps(parsed_layout, ensure_ascii=False),
            "generated_html": html,
            "generated_css": css,
            "status": "Ready",
        }
    )
    job.save()
    return {"html": html, "css": css}


@frappe.whitelist(methods=["POST"])
def save_job_as_print_format(job_name: str, title: str) -> str:
    """Create a new custom Print Format; deliberately never updates an existing format."""
    job = _job_for_current_user(job_name)
    if job.status != "Ready" or not job.parsed_ir:
        frappe.throw(_("Complete analysis and mapping review before saving."))
    print_format = save_layout(job.reference_doctype, title, job.parsed_ir)
    job.db_set("linked_print_format", print_format, commit=True)
    return print_format


@frappe.whitelist()
def get_job_for_print_format(print_format: str) -> str | None:
    if not frappe.has_permission("Print Format", "read", print_format):
        frappe.throw(frappe._("Not permitted"), frappe.PermissionError)
    return frappe.db.get_value("Print Studio Job", {"linked_print_format": print_format}, "name")
