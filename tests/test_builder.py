import jinja2

from print_studio.layout import extract_page
from print_studio.matching import AUTO, BLANK, KEEP, MAP, analyse, parse_hints, score_label, classify
from print_studio.render import build
from tests.sample_pdf import make

PARENT = [
    ("name", "ID", "Data"),
    ("customer_name", "Customer Name", "Data"),
    ("transaction_date", "Date", "Date"),
    ("delivery_date", "Delivery Date", "Date"),
    ("po_no", "Customer's Purchase Order", "Data"),
    ("address_display", "Address", "Small Text"),
    ("total", "Total", "Currency"),
    ("total_taxes_and_charges", "Total Taxes and Charges", "Currency"),
    ("grand_total", "Grand Total", "Currency"),
    ("in_words", "In Words", "Data"),
    ("terms", "Terms and Conditions Details", "Text Editor"),
]
CHILD = [
    ("idx", "Sr No", "Int"),
    ("item_code", "Item Code", "Link"),
    ("description", "Description", "Text Editor"),
    ("qty", "Quantity", "Float"),
    ("uom", "UOM", "Link"),
    ("rate", "Rate", "Currency"),
    ("amount", "Amount", "Currency"),
]
CATALOG = [{"value": v, "label": l, "fieldtype": t} for v, l, t in PARENT] + [
    {"value": "items." + v, "label": l, "fieldtype": t, "table": "items", "table_label": "Items"}
    for v, l, t in CHILD
]


class Row(dict):
    def get_formatted(self, field, doc=None):
        return str(self.get(field, ""))

    @property
    def idx(self):
        return self["idx"]


class Doc(Row):
    name = "SO-TEST-0001"


def _analyse(tmp_path, comments=""):
    path = tmp_path / "so.pdf"
    make(str(path))
    layout = extract_page(path.read_bytes())
    return analyse(layout, CATALOG, parse_hints(comments, CATALOG))


def test_fuzzy_scores():
    assert classify(score_label("Qty", [o for o in CATALOG if o.get("table")], {}))[0] == "items.qty"
    assert classify(score_label("Customer Name", CATALOG, {}))[2] == AUTO
    assert classify(score_label("Zebra Stripes", CATALOG, {}))[0] == ""


def test_finds_fields_and_table(tmp_path):
    layout, rows = _analyse(tmp_path, "GST 18% = total_taxes_and_charges")
    targets = {r["detected_label"]: r["target_field"] for r in rows}
    assert targets["Customer Name"] == "customer_name"
    assert targets["Order No"] == "name"
    assert targets["Grand Total"] == "grand_total"
    assert targets["GST 18%"] == "total_taxes_and_charges"
    assert targets["Qty"] == "items.qty"
    assert targets["Rate"] == "items.rate"
    assert layout["table"]["field"] == "items"
    assert len(layout["table"]["columns"]) == 6
    assert len(layout["table"]["body_ids"]) == 18  # 3 sample rows x 6 cells are dropped


def test_render_replaces_samples_with_fields(tmp_path):
    layout, rows = _analyse(tmp_path)
    for row in rows:
        if row["detected_label"] == "Terms":
            row["action"] = BLANK
        if row["detected_label"] == "Customer PO":
            row["action"] = KEEP
    html, css = build(layout, rows, CATALOG)
    doc = Doc(customer_name="Global Exports", grand_total="5,900.00", terms="Net 15")
    doc["items"] = [Row(idx=i, description=f"Thing {i}", qty="1", uom="Nos", rate="1", amount="1") for i in (1, 2)]
    out = jinja2.Environment().from_string(html).render(doc=doc)
    assert "Global Exports" in out and "Sharma Traders" not in out
    assert "Thing 2" in out and "Steel Bolt" not in out
    assert "SO-TEST-0001" in out
    assert "PO-7781" in out  # kept as original text
    assert "Net 15" not in out and "Payment within" not in out  # left blank
    assert "ACME Industries" in out  # static text kept
    assert ".print-format" in css


def test_static_text_cannot_inject_jinja(tmp_path):
    layout, rows = _analyse(tmp_path)
    layout["texts"][0]["text"] = "{{ frappe.db.sql('x') }}"
    html, _ = build(layout, rows, CATALOG)
    assert "frappe.db.sql" in html and "{{ frappe" not in html


def test_rejects_unknown_field(tmp_path):
    layout, rows = _analyse(tmp_path)
    rows[0]["action"], rows[0]["target_field"] = MAP, "items.bad field"
    try:
        build(layout, rows, CATALOG)
    except ValueError:
        return
    raise AssertionError("invalid field accepted")


# ---------- a bordered challan with grouped headings (generic, not one customer's format) ----------

DN_CATALOG = (
    [{"value": v, "label": l, "fieldtype": t} for v, l, t in [
        ("name", "ID", "Data"), ("owner", "Created By", "Link"), ("customer_name", "Customer Name", "Data"),
        ("posting_date", "Date", "Date"), ("address_display", "Billing Address", "Text Editor"),
        ("status", "Status", "Select"), ("total", "Total", "Currency"), ("net_total", "Net Total", "Currency"),
        ("in_words", "In Words", "Data"),
    ]]
    + [{"value": "items." + v, "label": l, "fieldtype": t, "table": "items", "table_label": "Items"} for v, l, t in [
        ("idx", "Sr No", "Int"), ("item_code", "Item Code", "Link"), ("description", "Description", "Text Editor"),
        ("qty", "Quantity", "Float"), ("rate", "Rate", "Currency"), ("amount", "Amount", "Currency"),
        ("net_amount", "Net Amount", "Currency"),
    ]]
)


def _bordered(tmp_path):
    from tests.sample_bordered_pdf import make as make_bordered

    path = tmp_path / "challan.pdf"
    make_bordered(str(path))
    return analyse(extract_page(path.read_bytes()), DN_CATALOG, {}, doctype="Delivery Note")


def test_grouped_multiline_headers(tmp_path):
    layout, rows = _bordered(tmp_path)
    table = layout["table"]
    labels = [c["label"] for c in table["columns"]]
    assert labels == ["Sr No", "Item Description", "Qty.", "Rate (Rs)", "Taxable Value",
                      "GST Rate (%)", "GST Amount (Rs)", "Total"]
    assert table["bordered"] and len(table["header_rows"]) == 2
    columns = {r["detected_label"]: r for r in rows if r["kind"] == "Column"}
    assert columns["Sr No"]["target_field"] == "items.idx"
    assert columns["Rate (Rs)"]["target_field"] == "items.rate"
    assert columns["Taxable Value"]["target_field"] == "items.net_amount"
    assert columns["GST Rate (%)"]["target_field"] != "items.rate"  # tax % is not the item rate


def test_colon_labels_multiline_values_and_totals(tmp_path):
    layout, rows = _bordered(tmp_path)
    fields = {r["detected_label"]: r for r in rows if r["kind"] == "Field"}
    assert fields["Name"]["target_field"] == "customer_name"
    assert fields["Address"]["sample_value"] == "12 Hill St, Block B Mumbai 400001"
    assert fields["Challan No."]["target_field"] == "name"
    assert fields["Challan Date"]["target_field"] == "posting_date"
    assert fields["Prepared By"]["target_field"] == "owner"
    totals = [r for r in rows if r["detected_label"].startswith("Total under")]
    assert any(r["target_field"] == "net_total" and r["sample_value"] == "50.00" for r in totals)
    # every sample number is either mapped or blank: nothing from the sample is hard-coded
    for r in rows:
        if r["kind"] != "Column" and r["sample_value"] and r["sample_value"][0].isdigit():
            assert r["action"] in (MAP, BLANK), r


def test_bordered_render_uses_fields(tmp_path):
    layout, rows = _bordered(tmp_path)
    for r in rows:
        if r["detected_label"] == "Address":
            r["action"], r["target_field"] = MAP, "address_display"
        if r["kind"] == "Text" and r["detected_label"] == "Northwind Tools Ltd":
            r["action"], r["target_field"] = MAP, "items.item_code"  # table field outside the table
    html, _ = build(layout, rows, DN_CATALOG)
    doc = Doc(customer_name="Zen Stores", net_total="1,000.00", address_display="1 New Rd")
    doc["items"] = [Row(idx=1, item_code="BOLT-1", description="Bolt", qty="4", rate="250", net_amount="1,000.00")]
    out = jinja2.Environment().from_string(html).render(doc=doc)
    assert "Zen Stores" in out and "Acme Retail" not in out
    assert "1 New Rd" in out and "Hill St" not in out
    assert "CH-0099" not in out and "02.03.2026" not in out
    assert "Hex bolt" not in out and "BOLT-1" in out and ">Bolt<" in out
    assert "1,000.00" in out and "59.00" not in out
    assert 'colspan="2"' in html
