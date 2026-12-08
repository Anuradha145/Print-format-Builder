"""Background job: read the reference file, match fields, build the print format."""

from __future__ import annotations

import json
import os

import frappe
from frappe import _

from print_studio.layout import extract_page
from print_studio.matching import AUTO, analyse, parse_hints
from print_studio.render import build


def process_job(job: str) -> None:
    job = frappe.get_doc("Print Studio Job", job)
    job.db_set("status", "Processing", commit=True)
    _notify(job)
    try:
        from print_studio.api import field_catalog

        file_name = frappe.db.get_value("File", {"file_url": job.reference_file}, "name")
        if not file_name:
            raise ValueError(_("The attached file was not found."))
        content = frappe.get_doc("File", file_name).get_content()
        if isinstance(content, str):
            content = content.encode()
        catalog = field_catalog(job.reference_doctype)
        layout = extract_page(content)
        layout, rows = analyse(
            layout, catalog, parse_hints(job.comments or "", catalog), doctype=job.reference_doctype
        )
        if not rows:
            raise ValueError(
                _("No labels matching {0} fields were found in the file.").format(
                    job.reference_doctype
                )
            )
        job.layout_json = json.dumps(layout)
        job.set("mappings", rows)
        if all(row["confidence"] == AUTO for row in rows):
            build_print_format(job)
            job.status = "Completed"
        else:
            job.status = "Needs Mapping"
        job.error_log = ""
        job.save(ignore_permissions=True)
        frappe.db.commit()
    except Exception as exc:
        frappe.db.rollback()
        if not isinstance(exc, ValueError):
            frappe.log_error(title="Print Format Builder", message=frappe.get_traceback())
        message = str(exc) if isinstance(exc, ValueError) else _("Could not read the file: {0}").format(exc)
        job.reload()
        job.db_set({"status": "Failed", "error_log": message[:1000]}, commit=True)
    _notify(job)


def _notify(job) -> None:
    frappe.publish_realtime(
        "print_studio_job_update", {"job": job.name, "status": job.status}, user=job.owner
    )


def build_print_format(job) -> str:
    """Create or update the Print Format for this job from its layout + mappings."""
    from print_studio.api import field_catalog

    catalog = field_catalog(job.reference_doctype)
    rows = [row.as_dict() for row in job.mappings]
    html, css = build(json.loads(job.layout_json), rows, catalog)
    frappe.get_jenv().from_string(html)  # fail early on template errors

    if job.print_format and frappe.db.exists("Print Format", job.print_format):
        print_format = frappe.get_doc("Print Format", job.print_format)
    else:
        base = job.print_format_name or "{0} - {1}".format(
            job.reference_doctype,
            os.path.splitext(os.path.basename(job.reference_file or "Custom"))[0],
        )
        name, index = base[:120], 2
        while frappe.db.exists("Print Format", name):
            name = f"{base[:115]} ({index})"
            index += 1
        print_format = frappe.new_doc("Print Format")
        print_format.name = name
        print_format.__newname = name
        print_format.doc_type = job.reference_doctype
        print_format.module = frappe.get_meta(job.reference_doctype).module
        print_format.standard = "No"
    print_format.custom_format = 1
    print_format.print_format_type = "Jinja"
    print_format.disabled = 0
    print_format.html = html
    print_format.css = css
    meta = frappe.get_meta("Print Format")
    for field in ("margin_top", "margin_bottom", "margin_left", "margin_right"):
        if meta.has_field(field):
            print_format.set(field, 0)
    if print_format.is_new():
        print_format.insert(ignore_permissions=True)
    else:
        print_format.save(ignore_permissions=True)
    job.print_format = print_format.name
    return print_format.name
