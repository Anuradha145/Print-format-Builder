frappe.ui.form.on("Print Studio Job", {
  async refresh(frm) {
    frm.set_df_property("mapping_decisions", "read_only", 1);
    if (
      frm.doc.provider !== "Local" ||
      !["Needs Review", "Ready"].includes(frm.doc.status)
    )
      return;
    const fields = (
      await frappe.call({
        method: "print_studio.api.get_schema",
        args: { doctype: frm.doc.reference_doctype },
      })
    ).message;
    const parent = frm.fields_dict.mapping_decisions.$wrapper;
    parent.find(".ps-job-review").remove();
    const review = $('<div class="ps-job-review"></div>').appendTo(parent);
    $("<p></p>")
      .text(
        __(
          "Choose a field for each detected label, or select Hide. Suggestions may be incorrect.",
        ),
      )
      .appendTo(review);
    (frm.doc.mapping_decisions || []).forEach((row) => {
      const group = $('<div class="form-group"></div>').appendTo(review);
      $("<label></label>")
        .text(
          `${row.detected_value} — ${__("Suggested")}: ${
            row.expression || __("None")
          } (${row.confidence || __("Unknown")})`,
        )
        .appendTo(group);
      const select = $('<select class="form-control"></select>')
        .attr("data-row", row.name)
        .appendTo(group);
      const add = (value, label) =>
        $("<option></option>").val(value).text(label).appendTo(select);
      add("", __("Select a field or hide"));
      add("__hide__", __("Hide"));
      Object.entries(fields).forEach(([name, info]) => {
        if (info.fieldtype === "Table") {
          Object.entries(info.children || {}).forEach(([child, detail]) =>
            add(
              `${name}.${child}`,
              `${info.label} → ${detail.label} (${name}.${child})`,
            ),
          );
        } else if (info.fieldtype !== "Table MultiSelect")
          add(name, `${info.label} (${name})`);
      });
      if (frm.doc.status === "Ready")
        select.val(row.decision === "Hide" ? "__hide__" : row.expression);
    });
    const tables = $('<div class="ps-table-columns"></div>').appendTo(review);
    $("<h5></h5>").text(__("Add table columns")).appendTo(tables);
    $('<p class="text-muted"></p>')
      .text(
        __(
          "Choose columns from the table you want to print. These appear together in a repeating table, not as document fields.",
        ),
      )
      .appendTo(tables);
    Object.entries(fields).forEach(([name, info]) => {
      if (
        info.fieldtype !== "Table" ||
        !Object.keys(info.children || {}).length
      )
        return;
      const details = $("<details></details>").appendTo(tables);
      $("<summary></summary>")
        .text(`${info.label} (${name})`)
        .appendTo(details);
      Object.entries(info.children).forEach(([child, detail]) => {
        const label = $(
          '<label style="display:block; font-weight:normal"></label>',
        ).appendTo(details);
        $('<input type="checkbox" class="ps-column">')
          .val(`${name}.${child}`)
          .appendTo(label);
        label.append(document.createTextNode(` ${detail.label} (${child})`));
      });
    });
    const button = $('<button type="button" class="btn btn-primary"></button>')
      .text(__("Apply mappings"))
      .appendTo(review);
    button.on("click", async () => {
      const choices = review
        .find("select")
        .toArray()
        .map((select) => ({
          name: select.dataset.row,
          decision: select.value === "__hide__" ? "Hide" : "Map",
          expression: select.value === "__hide__" ? "" : select.value,
        }));
      if (
        choices.some(
          (choice) => choice.decision === "Map" && !choice.expression,
        )
      )
        return frappe.msgprint(
          __("Choose a field or hide every detected element."),
        );
      await frappe.call({
        method: "print_studio.api.review_job_mappings",
        args: {
          job_name: frm.doc.name,
          choices: JSON.stringify(choices),
          table_columns: JSON.stringify(
            review
              .find(".ps-column:checked")
              .toArray()
              .map((input) => input.value),
          ),
          modified: frm.doc.modified,
        },
        freeze: true,
      });
      await frm.reload_doc();
      frappe.show_alert({
        message: __("Mappings applied."),
        indicator: "green",
      });
    });
    if (frm.doc.status === "Ready")
      frm.add_custom_button(__("Create Print Format"), () => {
        frappe.prompt(
          [
            {
              fieldname: "title",
              fieldtype: "Data",
              label: __("Format title"),
              reqd: 1,
            },
          ],
          async ({ title }) => {
            const result = await frappe.call({
              method: "print_studio.api.save_job_as_print_format",
              args: { job_name: frm.doc.name, title },
              freeze: true,
            });
            frappe.set_route("Form", "Print Format", result.message);
          },
          __("Create Print Format"),
        );
      });
  },
});
