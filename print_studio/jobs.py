from __future__ import annotations

import json

import frappe

from print_studio.api import schema_for
from print_studio.compiler import compile_layout
from print_studio.extraction import extract_reference
from print_studio.providers import ProviderError, analyse
from print_studio.validation import validate_layout


def run_analysis(job_name: str, file_name: str) -> None:
    job = frappe.get_doc("Print Studio Job", job_name)
    try:
        settings = frappe.get_single("Print Studio Settings")
        job.db_set("status", "Reading", commit=True)
        file = frappe.get_doc("File", file_name)
        if not file.is_private or file.file_url != job.uploaded_file:
            raise ValueError("Reference file is no longer available")
        pages = extract_reference(
            file.get_content(),
            int(settings.max_upload_size_mb or 10) * 1024 * 1024,
            int(settings.max_pages or 5),
        )
        job.db_set("status", "Analysing", commit=True)
        layout = analyse(
            job.provider,
            settings.get_password("api_key"),
            job.model,
            pages,
            schema_for(job.reference_doctype),
            job.comments or "",
        )
        job.db_set("status", "Validating", commit=True)
        warnings = validate_layout(
            layout, schema_for(job.reference_doctype), "\n".join(page.text for page in pages)
        )
        html, css = compile_layout(layout, schema_for(job.reference_doctype))
        frappe.get_jenv().parse(html)
        job.db_set(
            {
                "status": "Needs Review",
                "parsed_ir": json.dumps(layout, ensure_ascii=False),
                "generated_html": html,
                "generated_css": css,
                "extracted_text": "\n".join(page.text for page in pages)[:100000],
            },
            commit=True,
        )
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
    except (ValueError, ProviderError):
        frappe.db.rollback()
        job.db_set(
            {
                "status": "Failed",
                "error_log": (
                    "Could not analyse the reference. "
                    "Check the file and provider settings and try again."
                ),
            },
            commit=True,
        )
    except Exception:
        frappe.db.rollback()
        job.db_set(
            {"status": "Failed", "error_log": "The job could not be completed. Please try again."},
            commit=True,
        )
