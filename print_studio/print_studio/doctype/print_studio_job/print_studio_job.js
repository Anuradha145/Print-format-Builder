frappe.ui.form.on("Print Studio Job", {
  refresh(frm) {
    if (frm.is_new()) return;
    frm.add_custom_button(__("Open Field Mapping"), () => {
      frappe.route_options = { job: frm.doc.name };
      frappe.set_route("print-studio");
    }).addClass("btn-primary");
    if (frm.doc.print_format) {
      frm.add_custom_button(__("Open Print Format"), () =>
        frappe.set_route("Form", "Print Format", frm.doc.print_format),
      );
    }
    if (frm.doc.status !== "Completed") {
      frm.add_custom_button(__("Run Again"), () =>
        frappe.call({
          method: "print_studio.api.retry_job",
          args: { job_name: frm.doc.name },
          callback: () => frm.reload_doc(),
        }),
      );
    }
    if (["Queued", "Processing"].includes(frm.doc.status)) {
      setTimeout(() => frm.reload_doc(), 3000);
    }
  },
});
