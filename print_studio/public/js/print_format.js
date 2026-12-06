frappe.ui.form.on("Print Format", {
  refresh(frm) {
    if (!frm.doc.custom_format || frm.is_new()) return;
    frappe.call({
      method: "print_studio.api.get_job_for_print_format",
      args: { print_format: frm.doc.name },
      callback: ({ message }) => {
        if (message)
          frm.add_custom_button(__("Edit visually"), () =>
            frappe.set_route("print-studio", { job: message }),
          );
      },
    });
  },
});
