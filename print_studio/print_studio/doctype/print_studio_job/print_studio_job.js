frappe.ui.form.on("Print Studio Job", {
  refresh(frm) {
    frm.set_df_property("mapping_decisions", "read_only", 1);
    if (["Needs Review", "Ready"].includes(frm.doc.status)) {
      frm.add_custom_button(__("Review field mappings"), () => {
        frappe.route_options = { job: frm.doc.name };
        frappe.set_route("print-studio");
      });
    }
  },
});
