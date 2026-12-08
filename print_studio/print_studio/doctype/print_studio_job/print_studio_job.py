import frappe
from frappe.model.document import Document


class PrintStudioJob(Document):
    def after_insert(self):
        frappe.enqueue(
            "print_studio.jobs.process_job",
            job_name=self.name,
            queue="long",
            timeout=900,
            enqueue_after_commit=True,
        )
