from __future__ import annotations

import frappe
from frappe.utils import add_days, nowdate


def purge_expired_jobs() -> None:
    """Delete retained private uploads while preserving generated Print Formats."""
    settings = frappe.get_single("Print Studio Settings")
    cutoff = add_days(nowdate(), -int(settings.retention_days or 7))
    for job in frappe.get_all(
        "Print Studio Job", filters={"creation": ["<", cutoff]}, pluck="name"
    ):
        file_url = frappe.db.get_value("Print Studio Job", job, "uploaded_file")
        if file_url:
            file_name = frappe.db.get_value("File", {"file_url": file_url}, "name")
            if file_name:
                frappe.delete_doc("File", file_name, ignore_permissions=True)
        frappe.db.set_value(
            "Print Studio Job", job, {"uploaded_file": None, "extracted_text": None}
        )
