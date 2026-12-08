frappe.listview_settings["Print Studio Job"] = {
  add_fields: ["status"],
  get_indicator(doc) {
    const colors = {
      Queued: "gray",
      Processing: "blue",
      "Needs Mapping": "orange",
      Completed: "green",
      Failed: "red",
    };
    return [__(doc.status), colors[doc.status] || "gray", "status,=," + doc.status];
  },
  onload(listview) {
    listview.page.add_inner_button(__("New Print Format"), () => frappe.set_route("print-studio"));
  },
};
