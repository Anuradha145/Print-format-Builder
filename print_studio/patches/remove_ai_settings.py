import frappe


def execute():
    """The AI provider settings are gone; drop the old DocType if it exists."""
    if frappe.db.exists("DocType", "Print Studio Settings"):
        frappe.delete_doc("DocType", "Print Studio Settings", force=True, ignore_missing=True)
