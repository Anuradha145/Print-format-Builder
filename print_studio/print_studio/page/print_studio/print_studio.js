frappe.pages["print-studio"].on_page_load = function (wrapper) {
  const page = frappe.ui.make_app_page({
    parent: wrapper,
    title: __("Print Format Builder"),
    single_column: true,
  });
  wrapper.builder = new PrintFormatBuilder(page, wrapper);
};

frappe.pages["print-studio"].on_page_show = function (wrapper) {
  const job = frappe.route_options && frappe.route_options.job;
  frappe.route_options = null;
  if (job) wrapper.builder.open_job(job);
  else if (!wrapper.builder.job) wrapper.builder.show_home();
};

const ACTIONS = ["Map to Field", "Keep Original Text", "Leave Blank"];
const BADGE = { Auto: "green", Review: "orange", Unmatched: "red" };
const STATUS = {
  Queued: "gray",
  Processing: "blue",
  "Needs Mapping": "orange",
  Completed: "green",
  Failed: "red",
};

class PrintFormatBuilder {
  constructor(page, wrapper) {
    this.page = page;
    this.wrapper = wrapper;
    this.$body = $('<div class="pfb-builder"></div>').appendTo(page.body);
    this.poll = null;
    frappe.realtime.on("print_studio_job_update", (data) => {
      if (this.job && data.job === this.job) this.open_job(this.job);
    });
    this.add_styles();
  }

  add_styles() {
    if ($("#pfb-styles").length) return;
    $(`<style id="pfb-styles">
      .pfb-builder { max-width: 1100px; margin: 0 auto; padding: 15px 0 40px; }
      .pfb-card { border: 1px solid var(--border-color); border-radius: var(--border-radius-md);
        padding: 20px; margin-bottom: 20px; background: var(--card-bg); }
      .pfb-card h4 { margin: 0 0 4px; }
      .pfb-help { color: var(--text-muted); margin-bottom: 15px; }
      .pfb-map-table td { vertical-align: middle !important; }
      .pfb-map-table .frappe-control { margin-bottom: 0; }
      .pfb-map-table .control-label { display: none; }
      .pfb-sample { color: var(--text-muted); max-width: 220px; overflow: hidden;
        text-overflow: ellipsis; white-space: nowrap; }
      .pfb-jobs tr { cursor: pointer; }
      .pfb-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 15px; }
    </style>`).appendTo("head");
  }

  stop_polling() {
    if (this.poll) clearTimeout(this.poll);
    this.poll = null;
  }

  // ---------- home: new job + recent jobs ----------
  show_home() {
    this.stop_polling();
    this.job = null;
    this.page.set_title(__("Print Format Builder"));
    this.page.clear_primary_action();
    this.$body.empty();

    const $new = $(`<div class="pfb-card">
        <h4>${__("New Print Format")}</h4>
        <div class="pfb-help">${__(
          "Pick the DocType, attach the format you want to copy (PDF works best, PNG/JPEG scans need Tesseract on the server) and click Build. The file is read in a background job. Labels are matched to fields automatically; anything unclear is shown for you to map.",
        )}</div>
        <div class="pfb-form"></div>
        <div class="pfb-actions"><button class="btn btn-primary btn-sm pfb-build">${__(
          "Build Print Format",
        )}</button></div>
      </div>`).appendTo(this.$body);

    this.form = new frappe.ui.FieldGroup({
      parent: $new.find(".pfb-form"),
      fields: [
        {
          fieldtype: "Link",
          fieldname: "doctype",
          label: __("DocType"),
          options: "DocType",
          reqd: 1,
          get_query: () => ({ filters: { istable: 0, issingle: 0 } }),
          description: __("For example Sales Order, Sales Invoice, Delivery Note"),
        },
        {
          fieldtype: "Attach",
          fieldname: "file_url",
          label: __("Reference Format (PDF / Image)"),
          reqd: 1,
        },
        { fieldtype: "Column Break" },
        {
          fieldtype: "Data",
          fieldname: "print_format_name",
          label: __("Print Format Name"),
          description: __("Optional"),
        },
        {
          fieldtype: "Small Text",
          fieldname: "comments",
          label: __("Custom Comments"),
          description: __(
            "Optional notes. Lines like <code>Ref No = name</code>, <code>Price = items.rate</code>, <code>Bank Details = text</code> or <code>Remarks = blank</code> force that mapping.",
          ),
        },
      ],
      body: $new.find(".pfb-form"),
    });
    this.form.make();

    $new.find(".pfb-build").on("click", () => {
      const values = this.form.get_values();
      if (!values) return;
      frappe.call({
        method: "print_studio.api.create_job",
        args: values,
        freeze: true,
        freeze_message: __("Creating job..."),
        callback: (r) => r.message && this.open_job(r.message),
      });
    });

    const $jobs = $(`<div class="pfb-card">
        <h4>${__("Recent Jobs")}</h4>
        <div class="pfb-help"><a href="/app/print-studio-job">${__("See all jobs")}</a></div>
        <div class="pfb-job-list text-muted">${__("Loading...")}</div>
      </div>`).appendTo(this.$body);

    frappe.db
      .get_list("Print Studio Job", {
        fields: ["name", "reference_doctype", "status", "print_format", "modified"],
        order_by: "modified desc",
        limit: 15,
      })
      .then((jobs) => {
        if (!jobs.length) {
          $jobs.find(".pfb-job-list").text(__("No jobs yet."));
          return;
        }
        const rows = jobs
          .map(
            (j) => `<tr data-job="${frappe.utils.escape_html(j.name)}">
              <td>${frappe.utils.escape_html(j.name)}</td>
              <td>${frappe.utils.escape_html(j.reference_doctype || "")}</td>
              <td><span class="indicator-pill ${STATUS[j.status] || "gray"}">${__(j.status)}</span></td>
              <td>${frappe.utils.escape_html(j.print_format || "")}</td>
              <td>${frappe.datetime.comment_when(j.modified)}</td></tr>`,
          )
          .join("");
        $jobs.find(".pfb-job-list").removeClass("text-muted").html(`
          <table class="table table-hover pfb-jobs"><thead><tr>
            <th>${__("Job")}</th><th>${__("DocType")}</th><th>${__("Status")}</th>
            <th>${__("Print Format")}</th><th>${__("Updated")}</th></tr></thead>
          <tbody>${rows}</tbody></table>`);
        $jobs.find("tr[data-job]").on("click", (e) => this.open_job($(e.currentTarget).data("job")));
      });
  }

  // ---------- job view ----------
  open_job(name) {
    this.stop_polling();
    this.job = name;
    frappe.call({
      method: "print_studio.api.get_job",
      args: { job_name: name },
      callback: (r) => r.message && this.render_job(r.message),
    });
  }

  render_job(job) {
    this.data = job;
    this.page.set_title(__("Print Format Builder") + " · " + job.name);
    this.page.set_indicator(__(job.status), STATUS[job.status] || "gray");
    this.page.clear_primary_action();
    this.page.set_secondary_action(__("New"), () => this.show_home());
    this.$body.empty();

    const file = frappe.utils.escape_html(job.reference_file || "");
    $(`<div class="pfb-card">
        <h4>${frappe.utils.escape_html(job.reference_doctype)}</h4>
        <div class="pfb-help">${__("Reference")}: <a href="${file}" target="_blank">${file}</a>
        · <a href="/app/print-studio-job/${encodeURIComponent(job.name)}">${__("Open job")}</a></div>
        ${job.comments ? `<div class="pfb-help">${__("Comments")}: ${frappe.utils.escape_html(job.comments)}</div>` : ""}
      </div>`).appendTo(this.$body);

    if (job.status === "Queued" || job.status === "Processing") {
      const $wait = $(`<div class="pfb-card text-center"><p>${__("Reading the file and matching fields...")}</p>
        <div class="text-muted">${__(
          "This page refreshes by itself. If it stays here, check that the background worker is running (bench start), then click Run Again.",
        )}</div>
        <div class="pfb-actions" style="justify-content:center"><button class="btn btn-default btn-sm pfb-retry">${__(
          "Run Again",
        )}</button></div></div>`).appendTo(this.$body);
      $wait.find(".pfb-retry").on("click", () => this.retry(job.name));
      this.poll = setTimeout(() => this.open_job(job.name), 3000);
      return;
    }
    if (job.status === "Failed") {
      $(`<div class="pfb-card"><div class="alert alert-danger">${frappe.utils.escape_html(
        job.error || __("The job failed."),
      )}</div><div class="pfb-help">${__(
        "Tip: a PDF exported from Word/Excel/another ERP works best. Scanned images need Tesseract OCR installed on the server.",
      )}</div><div class="pfb-actions"><button class="btn btn-default btn-sm pfb-retry">${__(
        "Run Again",
      )}</button></div></div>`)
        .appendTo(this.$body)
        .find(".pfb-retry")
        .on("click", () => this.retry(job.name));
      return;
    }
    this.render_result(job);
    this.render_mapping(job);
  }

  retry(name) {
    frappe.call({
      method: "print_studio.api.retry_job",
      args: { job_name: name },
      freeze: true,
      callback: () => this.open_job(name),
    });
  }

  render_result(job) {
    if (!job.print_format) {
      $(`<div class="alert alert-warning">${__(
        "Some labels could not be matched with confidence. Check the rows marked Review / Unmatched below, then click Build Print Format.",
      )}</div>`).appendTo(this.$body);
      return;
    }
    const pf = encodeURIComponent(job.print_format);
    const $done = $(`<div class="pfb-card">
        <h4>${__("Print Format ready")}: ${frappe.utils.escape_html(job.print_format)}</h4>
        <div class="pfb-actions">
          <a class="btn btn-default btn-sm" href="/app/print-format/${pf}">${__("Open Print Format")}</a>
        </div></div>`).appendTo(this.$body);
    if (job.preview_name) {
      const url =
        `/printview?doctype=${encodeURIComponent(job.reference_doctype)}` +
        `&name=${encodeURIComponent(job.preview_name)}&format=${pf}&no_letterhead=1&trigger_print=0`;
      $done.find(".pfb-actions").append(
        `<a class="btn btn-default btn-sm" target="_blank" href="${url}">${__("Preview with")} ${frappe.utils.escape_html(job.preview_name)}</a>`,
      );
      $done
        .find(".pfb-actions")
        .append(
          `<a class="btn btn-default btn-sm" target="_blank" href="/api/method/frappe.utils.print_format.download_pdf?doctype=${encodeURIComponent(
            job.reference_doctype,
          )}&name=${encodeURIComponent(job.preview_name)}&format=${pf}&no_letterhead=1">${__("PDF")}</a>`,
        );
    }
  }

  render_mapping(job) {
    const parent = job.options.filter((o) => !o.table);
    const child = job.options.filter((o) => o.table && o.table === job.table);
    const other_tables = job.options.filter((o) => o.table);
    const fmt = (o) => ({
      label: o.table ? `${o.table_label} › ${o.label} (${o.value})` : `${o.label} (${o.value})`,
      value: o.value,
    });
    // Labels and loose text can use any field; table fields there print the first row.
    const any_field = parent.map(fmt).concat(other_tables.map(fmt));
    const column_fields = child.map(fmt);

    const main = job.mappings.filter((m) => m.kind !== "Text" || m.sample_value);
    const other = job.mappings.filter((m) => m.kind === "Text" && !m.sample_value);

    const head = (first) => `<thead><tr>
          <th style="width:80px">${__("Type")}</th><th>${__(first)}</th>
          <th>${__("Sample Value")}</th><th style="width:90px">${__("Match")}</th>
          <th style="width:170px">${__("Action")}</th><th style="width:300px">${__("Field")}</th>
        </tr></thead>`;

    const $card = $(`<div class="pfb-card">
        <h4>${__("Field Mapping")}</h4>
        <div class="pfb-help">${__(
          "Like Data Import: each label found in your file is matched to a field. Change the field if the match is wrong. Keep Original Text prints the text from the file as it is; Leave Blank prints nothing. A table field chosen for a label prints the first row.",
        )}${
          job.table
            ? " " + __("Table columns come from the {0} table.", [`<b>${frappe.utils.escape_html(job.table)}</b>`])
            : ""
        }</div>
        <label class="checkbox"><input type="checkbox" class="pfb-only-review"> ${__(
          "Show only rows that need review",
        )}</label>
        <table class="table table-bordered pfb-map-table pfb-main">${head("Label in File")}<tbody></tbody></table>
        <div class="pfb-other-wrap ${other.length ? "" : "hide"}">
          <button class="btn btn-default btn-xs pfb-toggle-other">${__("Show other text in the file ({0})", [
            other.length,
          ])}</button>
          <div class="pfb-help pfb-other-help hide" style="margin-top:8px">${__(
            "Text without a label (company name, addresses, notes...). It is printed as it is unless you map it to a field.",
          )}</div>
          <table class="table table-bordered pfb-map-table pfb-other hide">${head("Text in File")}<tbody></tbody></table>
        </div>
        <div class="row"><div class="col-sm-6 pfb-name"></div></div>
        <div class="pfb-actions"><button class="btn btn-primary btn-sm pfb-save">${__(
          job.print_format ? "Rebuild Print Format" : "Build Print Format",
        )}</button></div>
      </div>`).appendTo(this.$body);

    const make_row = ($tbody, m) => {
      const $tr = $(`<tr data-confidence="${m.confidence}">
          <td>${__(m.kind)}</td>
          <td><b>${frappe.utils.escape_html(m.detected_label || "")}</b></td>
          <td><div class="pfb-sample" title="${frappe.utils.escape_html(m.sample_value || "")}">${frappe.utils.escape_html(m.sample_value || "")}</div></td>
          <td><span class="indicator-pill ${BADGE[m.confidence] || "gray"}" title="${m.match_score || 0}%">${__(m.confidence)}</span></td>
          <td class="pfb-action"></td><td class="pfb-field"></td></tr>`).appendTo($tbody);
      const action = frappe.ui.form.make_control({
        parent: $tr.find(".pfb-action"),
        df: { fieldtype: "Select", fieldname: "action", options: ACTIONS.join("\n") },
        render_input: true,
      });
      action.set_value(m.action || ACTIONS[0]);
      const field = frappe.ui.form.make_control({
        parent: $tr.find(".pfb-field"),
        df: {
          fieldtype: "Autocomplete",
          fieldname: "target_field",
          options: m.kind === "Column" ? column_fields : any_field,
          placeholder: __("Search field..."),
          max_items: 500,
        },
        render_input: true,
      });
      field.set_value(m.target_field || "");
      const toggle = () => field.$wrapper.toggle(action.get_value() === ACTIONS[0]);
      action.$input.on("change", toggle);
      toggle();
      return { name: m.name, action, field };
    };

    const $tbody = $card.find(".pfb-main tbody");
    this.rows = main.map((m) => make_row($tbody, m));
    const $other = $card.find(".pfb-other tbody");
    this.rows = this.rows.concat(other.map((m) => make_row($other, m)));
    $card.find(".pfb-toggle-other").on("click", () => {
      $card.find(".pfb-other, .pfb-other-help").toggleClass("hide");
    });

    $card.find(".pfb-only-review").on("change", (e) => {
      const only = $(e.currentTarget).is(":checked");
      $tbody.find("tr").each((_, tr) => {
        $(tr).toggle(!only || $(tr).data("confidence") !== "Auto");
      });
    });

    const name = frappe.ui.form.make_control({
      parent: $card.find(".pfb-name"),
      df: { fieldtype: "Data", fieldname: "print_format_name", label: __("Print Format Name") },
      render_input: true,
    });
    name.set_value(job.print_format || job.print_format_name || "");
    if (job.print_format) {
      name.df.read_only = 1;
      name.refresh();
    }

    $card.find(".pfb-save").on("click", () => {
      const mappings = this.rows.map((r) => ({
        name: r.name,
        action: r.action.get_value(),
        target_field: r.field.get_value(),
      }));
      const missing = mappings.find((m) => m.action === ACTIONS[0] && !m.target_field);
      if (missing) {
        frappe.msgprint(__("Choose a field for every row set to Map to Field, or change its action."));
        return;
      }
      frappe.call({
        method: "print_studio.api.save_mappings",
        args: {
          job_name: job.name,
          mappings: JSON.stringify(mappings),
          print_format_name: name.get_value() || "",
        },
        freeze: true,
        freeze_message: __("Building print format..."),
        callback: (r) => {
          if (!r.message) return;
          frappe.show_alert({ message: __("Print Format {0} saved", [r.message]), indicator: "green" });
          this.open_job(job.name);
        },
      });
    });
  }
}
