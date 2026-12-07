frappe.pages["print-studio"].on_page_load = function (wrapper) {
  const page = frappe.ui.make_app_page({
    parent: wrapper,
    title: __("AI Print Studio"),
    single_column: true,
  });
  const body = $(page.body);
  body.append(`<div class="ps-builder">
		<label>${__(
      "Analysis method",
    )}</label><select class="form-control ps-mode"><option value="local">${__(
      "Local matching — no AI",
    )}</option><option value="ai">${__(
      "AI provider",
    )}</option></select><p class="text-muted">${__(
      "Local matching requires a PDF with selectable text. It suggests fields but does not recreate the original layout.",
    )}</p>
		<div class="alert alert-info ps-ai-notice hide">${__(
      "Your private reference and extracted text will be sent to the configured AI provider when you generate a format.",
    )}</div>
		<h4>${__("1. Choose a DocType")}</h4><div class="ps-doctype"></div>
		<h4>${__("2. Upload a reference")}</h4><p class="text-muted">${__(
      "PDF, PNG, JPG, JPEG and WebP only. Word and Excel are not supported yet.",
    )}</p><button class="btn btn-default ps-upload">${__(
      "Choose reference file",
    )}</button><span class="ps-file text-muted"></span>
		<h4>${__(
      "3. Add instructions",
    )}</h4><textarea class="form-control ps-comments" maxlength="4000" rows="4" placeholder="${__(
      "For example: show HSN column; put logo top-left; use three copies.",
    )}"></textarea>
		<label class="checkbox ps-ai-notice hide"><input class="ps-consent-check" type="checkbox"> ${__(
      "I understand that this reference will be sent to the configured AI provider.",
    )}</label>
		<button class="btn btn-primary ps-generate" disabled>${__(
      "Generate",
    )}</button> <button class="btn btn-default ps-cancel hide">${__(
      "Cancel",
    )}</button><div class="ps-status" aria-live="polite"></div>
		<div class="ps-review hide"><h4>${__(
      "4. Review generated format",
    )}</h4><p class="text-muted">${__(
      "Detected labels come from the reference. Choose the matching field from the selected DocType, or hide an element. Suggestions can be wrong.",
    )}</p><div class="ps-mappings"></div><details><summary>${__(
      "Advanced layout JSON",
    )}</summary><textarea class="form-control ps-layout" rows="18" spellcheck="false"></textarea></details><label>${__(
      "Copy labels (one per line; leave blank for a single copy)",
    )}</label><textarea class="form-control ps-copies" rows="3"></textarea><div class="ps-title"></div><button class="btn btn-primary ps-save">${__(
      "Save as new Print Format",
    )}</button></div>
	</div>`);
  const panel = body.find(".ps-builder");
  const doctype = frappe.ui.form.make_control({
    parent: panel.find(".ps-doctype"),
    df: {
      fieldtype: "Link",
      fieldname: "doctype",
      label: __("DocType"),
      options: "DocType",
      reqd: 1,
    },
    render_input: true,
  });
  const title = frappe.ui.form.make_control({
    parent: panel.find(".ps-title"),
    df: {
      fieldtype: "Data",
      fieldname: "title",
      label: __("Format title"),
      reqd: 1,
    },
    render_input: true,
  });
  let uploadedFile,
    jobName,
    jobDoctype,
    layout,
    schema,
    mappings = [];
  const renderMappings = () => {
    const container = panel.find(".ps-mappings").empty();
    layout.blocks.forEach((block, index) => {
      const original = { ...block };
      const row = $('<div class="form-group"></div>').appendTo(container);
      $("<label></label>")
        .text(
          mappings[index]
            ? __("Detected: {0} | Suggested: {1} | Confidence: {2}", [
                mappings[index].detected_value,
                mappings[index].expression || __("None"),
                mappings[index].confidence,
              ])
            : __("Element {0}", [index + 1]),
        )
        .appendTo(row);
      const select = $('<select class="form-control"></select>').appendTo(row);
      const option = (value, label) =>
        $("<option></option>").val(value).text(label).appendTo(select);
      if (mappings[index] && mappings[index].confidence !== "High") {
        option("review", __("Review suggestion before saving"));
        select.addClass("ps-needs-review");
      }
      if (block.type === "table") {
        option("keep", __("Keep table: {0}", [block.field]));
      } else {
        if (block.type === "label")
          option("keep", __("Keep label: {0}", [block.text]));
        Object.entries(schema).forEach(([name, info]) => {
          if (info.fieldtype !== "Table")
            option(`field:${name}`, `${info.label} (${name})`);
        });
      }
      option("hide", __("Hide"));
      if (block.type === "field" && !select.hasClass("ps-needs-review"))
        select.val(`field:${block.field}`);
      select.on("change", () => {
        const value = select.val();
        if (value === "review") return;
        select.removeClass("ps-needs-review");
        if (value === "hide") block._hidden = true;
        else {
          delete block._hidden;
          if (value === "keep") {
            Object.keys(block).forEach((key) => delete block[key]);
            Object.assign(block, original);
          }
          if (value.startsWith("field:")) {
            delete block.text;
            block.type = "field";
            block.field = value.slice(6);
          }
        }
        panel.find(".ps-layout").val(JSON.stringify(layout, null, 2));
      });
    });
  };
  const setStatus = (message, kind = "text-muted") =>
    panel
      .find(".ps-status")
      .html(`<p class="${kind}">${frappe.utils.escape_html(message)}</p>`);
  const canGenerate = () =>
    panel
      .find(".ps-generate")
      .prop("disabled", !(doctype.get_value() && uploadedFile));
  panel
    .find(".ps-mode")
    .on("change", () =>
      panel
        .find(".ps-ai-notice")
        .toggleClass("hide", panel.find(".ps-mode").val() !== "ai"),
    );
  doctype.$input.on("change", canGenerate);
  panel.find(".ps-upload").on(
    "click",
    () =>
      new frappe.ui.FileUploader({
        folder: "Home/Attachments",
        is_private: 1,
        restrictions: {
          allowed_file_types: [".pdf", ".png", ".jpg", ".jpeg", ".webp"],
        },
        on_success(file) {
          uploadedFile = file.name;
          panel.find(".ps-file").text(` ${file.file_name}`);
          canGenerate();
        },
      }),
  );
  const poll = async () => {
    const result = (
      await frappe.call({
        method: "print_studio.api.get_analysis",
        args: { job_name: jobName },
      })
    ).message;
    setStatus(__("Status: {0}", [result.status]));
    if (
      [
        "Queued",
        "Reading",
        "Analysing",
        "Mapping",
        "Building",
        "Validating",
      ].includes(result.status)
    )
      return setTimeout(poll, 1500);
    if (result.status === "Failed" || result.status === "Cancelled") {
      panel.find(".ps-cancel").addClass("hide");
      return setStatus(
        result.error || __("Generation did not complete."),
        "text-danger",
      );
    }
    panel.find(".ps-cancel").addClass("hide");
    if (result.provider === "Local") {
      frappe.set_route("Form", "Print Studio Job", jobName);
      return;
    }
    layout = result.layout;
    mappings = result.mappings || [];
    jobDoctype = result.reference_doctype;
    schema = (
      await frappe.call({
        method: "print_studio.api.get_schema",
        args: { doctype: jobDoctype },
      })
    ).message;
    panel.find(".ps-layout").val(JSON.stringify(layout, null, 2));
    renderMappings();
    panel.find(".ps-review").removeClass("hide");
  };
  panel.find(".ps-generate").on("click", async () => {
    if (
      panel.find(".ps-mode").val() === "ai" &&
      !panel.find(".ps-consent-check").prop("checked")
    )
      return frappe.msgprint(__("Please acknowledge the AI-provider notice."));
    setStatus(__("Queueing analysis…"));
    jobDoctype = doctype.get_value();
    jobName = (
      await frappe.call({
        method: "print_studio.api.start_analysis",
        args: {
          doctype: jobDoctype,
          file_name: uploadedFile,
          comments: panel.find(".ps-comments").val(),
          consent: 1,
          mode: panel.find(".ps-mode").val(),
        },
        freeze: true,
      })
    ).message;
    panel.find(".ps-cancel").removeClass("hide");
    poll();
  });
  panel.find(".ps-cancel").on("click", async () => {
    await frappe.call({
      method: "print_studio.api.cancel_analysis",
      args: { job_name: jobName },
      freeze: true,
    });
    panel.find(".ps-cancel").addClass("hide");
    setStatus(__("Cancelled"));
  });
  panel.find(".ps-save").on("click", async () => {
    if (!title.get_value()) return frappe.msgprint(__("Enter a format title."));
    if (panel.find(".ps-needs-review").length)
      return frappe.msgprint(
        __("Review each uncertain field suggestion before saving."),
      );
    try {
      layout = JSON.parse(panel.find(".ps-layout").val());
    } catch (error) {
      return frappe.msgprint(
        __("The layout is not valid JSON. Correct it before saving."),
      );
    }
    const decisions = layout.blocks.map((block, index) => ({
      element:
        mappings[index]?.detected_value || __("Element {0}", [index + 1]),
      action: block._hidden
        ? "Hide"
        : block.type === "field"
          ? "Map"
          : "Static Text",
      field: block.type === "field" && !block._hidden ? block.field : "",
    }));
    layout.blocks = layout.blocks.filter((block) => !block._hidden);
    const copies = panel
      .find(".ps-copies")
      .val()
      .split("\n")
      .map((value) => value.trim())
      .filter(Boolean);
    if (copies.length > 10)
      return frappe.msgprint(__("Use at most 10 copies."));
    if (copies.length) layout.copies = copies;
    else delete layout.copies;
    await frappe.call({
      method: "print_studio.api.apply_mapping_decisions",
      args: {
        job_name: jobName,
        layout: JSON.stringify(layout),
        decisions: JSON.stringify(decisions),
      },
      freeze: true,
    });
    const result = await frappe.call({
      method: "print_studio.api.save_job_as_print_format",
      args: { job_name: jobName, title: title.get_value() },
      freeze: true,
    });
    frappe.set_route("Form", "Print Format", result.message);
  });
  wrapper.ps_open_job = (name) => {
    jobName = name;
    poll();
  };
};

frappe.pages["print-studio"].on_page_show = function (wrapper) {
  if (frappe.route_options && frappe.route_options.job && wrapper.ps_open_job) {
    const name = frappe.route_options.job;
    frappe.route_options = null;
    wrapper.ps_open_job(name);
  }
};
