import frappe
from frappe.model.document import Document


class PrintStudioJob(Document):
    def after_insert(self):
        enqueue_job(self.name)


def enqueue_job(name: str) -> None:
    # Note: "job_name" is reserved by frappe.enqueue, so the argument is called "job".
    frappe.enqueue(
        "print_studio.jobs.process_job",
        job=name,
        queue="long",
        timeout=900,
        enqueue_after_commit=True,
    )
