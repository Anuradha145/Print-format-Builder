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
