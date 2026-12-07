from __future__ import annotations

import json

import frappe

from print_studio.api import schema_for
from print_studio.compiler import compile_layout
from print_studio.extraction import extract_reference
from print_studio.matching import suggest_layout
from print_studio.providers import ProviderError, analyse
from print_studio.validation import validate_layout


class JobCancelled(Exception):
    pass


def set_stage(job, status: str) -> None:
    """Lock the job so a cancellation cannot be overwritten by a later stage."""
    current = frappe.db.get_value("Print Studio Job", job.name, "status", for_update=True)
    if current == "Cancelled":
        frappe.db.rollback()
        raise JobCancelled
    job.db_set("status", status, commit=True)


def run_analysis(studio_job: str, file_name: str) -> None:
    job = frappe.get_doc("Print Studio Job", studio_job)
    try:
        settings = frappe.get_single("Print Studio Settings")
        set_stage(job, "Reading")
        file = frappe.get_doc("File", file_name)
        if not file.is_private or file.file_url != job.uploaded_file:
            raise ValueError("Reference file is no longer available")
        pages = extract_reference(
            file.get_content(),
            int(settings.max_upload_size_mb or 10) * 1024 * 1024,
            int(settings.max_pages or 5),
        )
        set_stage(job, "Analysing")
        decisions = []
        if job.provider == "Local":
            layout, decisions = suggest_layout(pages, schema_for(job.reference_doctype))
        else:
            layout = analyse(
                job.provider,
                settings.get_password("api_key"),
                job.model,
                pages,
                schema_for(job.reference_doctype),
                job.comments or "",
            )
        set_stage(job, "Validating")
        warnings = validate_layout(
            layout, schema_for(job.reference_doctype), "\n".join(page.text for page in pages)
        )
        html, css = compile_layout(layout, schema_for(job.reference_doctype))
        frappe.get_jenv().parse(html)
        set_stage(job, "Building")
        current = frappe.db.get_value("Print Studio Job", job.name, "status", for_update=True)
        if current == "Cancelled":
            frappe.db.rollback()
            raise JobCancelled
        job.db_set(
            {
                "status": "Needs Review",
                "parsed_ir": json.dumps(layout, ensure_ascii=False),
                "generated_html": html,
                "generated_css": css,
                "extracted_text": "\n".join(page.text for page in pages)[:100000],
            },
            commit=False,
        )
        for decision in decisions:
            job.append("mapping_decisions", decision)
        for warning in warnings:
            if warning.get("possible_data"):
                job.append(
                    "mapping_decisions",
                    {
                        "detected_value": "Static text at block " + str(warning["index"]),
                        "confidence": "Low",
                        "decision": "Static Text",
                    },
                )
        job.save(ignore_permissions=True)
        frappe.db.commit()
    except JobCancelled:
        return
    except (ValueError, ProviderError) as exc:
        frappe.db.rollback()
        try:
            set_stage(job, "Failed")
        except JobCancelled:
            return
        job.db_set(
            {
                "status": "Failed",
                "error_log": str(exc)
                if job.provider == "Local" and isinstance(exc, ValueError)
                else (
                    "Could not analyse the reference. "
                    "Check the file and provider settings and try again."
                ),
            },
            commit=True,
        )
    except Exception:
        frappe.db.rollback()
        try:
            set_stage(job, "Failed")
        except JobCancelled:
            return
        job.db_set(
            {"status": "Failed", "error_log": "The job could not be completed. Please try again."},
            commit=True,
        )
