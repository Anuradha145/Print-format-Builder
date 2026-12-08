"""Fuzzy-match labels in the reference layout to DocType fields (no AI).

A *catalog* is the list of selectable fields for a DocType, e.g.::

    [{"value": "customer_name", "label": "Customer Name", "fieldtype": "Data"},
     {"value": "items.rate", "label": "Rate", "fieldtype": "Currency",
      "table": "items", "table_label": "Items"}]

``analyse`` finds "Label: value" pairs and the items table header in the page,
scores every label against the catalog and returns mapping rows. Rows that are
not a clear match are marked for review so the user can pick the field, just
like the column mapping step of Data Import.
"""

from __future__ import annotations

import re
import statistics
from difflib import SequenceMatcher

AUTO = "Auto"
REVIEW = "Review"
UNMATCHED = "Unmatched"

MAP = "Map to Field"
KEEP = "Keep Original Text"
BLANK = "Leave Blank"

# Common print labels -> likely fieldnames (checked only if the field exists).
PARENT_ALIASES = {
    "order no": ["name"],
    "order number": ["name"],
    "order id": ["name"],
    "so no": ["name"],
    "so number": ["name"],
    "sales order no": ["name"],
    "invoice no": ["name"],
    "invoice number": ["name"],
    "bill no": ["name"],
    "quotation no": ["name"],
    "quote no": ["name"],
    "document no": ["name"],
    "ref": ["name"],
    "ref no": ["name"],
    "reference": ["name"],
    "reference no": ["name"],
    "net payable": ["rounded_total", "grand_total"],
    "total payable": ["rounded_total", "grand_total"],
    "voucher no": ["name"],
    "challan no": ["name"],
    "date": ["transaction_date", "posting_date"],
    "order date": ["transaction_date"],
    "so date": ["transaction_date"],
    "quotation date": ["transaction_date"],
    "invoice date": ["posting_date"],
    "bill date": ["posting_date"],
    "delivery date": ["delivery_date"],
    "due date": ["due_date"],
    "valid till": ["valid_till"],
    "customer": ["customer_name", "customer"],
    "customer name": ["customer_name"],
    "name": ["customer_name", "supplier_name", "party_name"],
    "party name": ["customer_name", "supplier_name", "party_name"],
    "consignee": ["customer_name"],
    "ph no": ["contact_mobile", "contact_phone"],
    "phone no": ["contact_mobile", "contact_phone"],
    "tel": ["contact_mobile", "contact_phone"],
    "vehicle no": ["vehicle_no"],
    "lr no": ["lr_no"],
    "transporter": ["transporter_name", "transporter"],
    "party": ["customer_name", "supplier_name"],
    "buyer": ["customer_name"],
    "m s": ["customer_name"],
    "bill to": ["customer_name"],
    "sold to": ["customer_name"],
    "supplier": ["supplier_name", "supplier"],
    "vendor": ["supplier_name", "supplier"],
    "po no": ["po_no"],
    "po number": ["po_no"],
    "customer po": ["po_no"],
    "purchase order no": ["po_no"],
    "po date": ["po_date"],
    "sub total": ["total", "net_total"],
    "subtotal": ["total", "net_total"],
    "total": ["total", "grand_total"],
    "net total": ["net_total"],
    "grand total": ["grand_total", "rounded_total"],
    "total amount": ["grand_total"],
    "net amount": ["net_total"],
    "amount payable": ["rounded_total", "grand_total"],
    "rounded total": ["rounded_total"],
    "round off": ["rounding_adjustment"],
    "amount in words": ["in_words"],
    "in words": ["in_words"],
    "rupees": ["in_words"],
    "total tax": ["total_taxes_and_charges"],
    "tax": ["total_taxes_and_charges"],
    "taxes": ["total_taxes_and_charges"],
    "discount": ["discount_amount"],
    "total qty": ["total_qty"],
    "total quantity": ["total_qty"],
    "terms": ["terms"],
    "terms and conditions": ["terms"],
    "address": ["address_display"],
    "billing address": ["address_display"],
    "shipping address": ["shipping_address"],
    "ship to": ["shipping_address"],
    "phone": ["contact_mobile", "contact_phone"],
    "mobile": ["contact_mobile"],
    "contact": ["contact_display"],
    "contact person": ["contact_display"],
    "email": ["contact_email"],
    "currency": ["currency"],
    "company": ["company"],
    "payment terms": ["payment_terms_template"],
    "place of supply": ["place_of_supply"],
    "gstin": ["billing_address_gstin", "customer_gstin", "company_gstin"],
    "customer gstin": ["billing_address_gstin", "customer_gstin"],
    "company gstin": ["company_gstin"],
    "sales person": ["sales_partner"],
    "project": ["project"],
    "cost center": ["cost_center"],
    "remarks": ["remarks"],
}

CHILD_ALIASES = {
    "s no": ["idx"],
    "sno": ["idx"],
    "sr no": ["idx"],
    "srno": ["idx"],
    "sl no": ["idx"],
    "slno": ["idx"],
    "sr": ["idx"],
    "sl": ["idx"],
    "sn": ["idx"],
    "s n": ["idx"],
    "no": ["idx"],
    "#": ["idx"],
    "item": ["item_code", "item_name"],
    "item code": ["item_code"],
    "material code": ["item_code"],
    "material": ["item_code", "item_name"],
    "product code": ["item_code"],
    "code": ["item_code"],
    "part no": ["item_code"],
    "sku": ["item_code"],
    "item name": ["item_name"],
    "product": ["item_name"],
    "product name": ["item_name"],
    "particulars": ["item_name", "description"],
    "description": ["description"],
    "item description": ["description"],
    "description of goods": ["description"],
    "description of goods services": ["description"],
    "batch": ["batch_no"],
    "batch no": ["batch_no"],
    "serial no": ["idx", "serial_no"],
    "details": ["description"],
    "hsn": ["gst_hsn_code"],
    "hsn sac": ["gst_hsn_code"],
    "hsn code": ["gst_hsn_code"],
    "sac": ["gst_hsn_code"],
    "qty": ["qty"],
    "quantity": ["qty"],
    "uom": ["uom"],
    "unit": ["uom"],
    "units": ["uom"],
    "rate": ["rate"],
    "price": ["rate"],
    "unit price": ["rate"],
    "unit rate": ["rate"],
    "rate per unit": ["rate"],
    "amount": ["amount"],
    "total": ["amount"],
    "line total": ["amount"],
    "value": ["amount"],
    "net amount": ["net_amount", "amount"],
    "taxable value": ["net_amount", "amount"],
    "discount": ["discount_percentage"],
    "disc": ["discount_percentage"],
    "mrp": ["price_list_rate"],
    "list price": ["price_list_rate"],
    "delivery date": ["delivery_date"],
    "warehouse": ["warehouse"],
    "weight": ["total_weight"],
    "image": ["image"],
}

_NUMERIC = re.compile(r"^[\s\-+(]*[₹$€£¥]?\s*[\d.,]+\s*%?\)?\s*[A-Za-z]{0,3}$")
_FIELDNAME = re.compile(r"^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)?$")
_HINT = re.compile(r"^\s*(.+?)\s*(?:=|->|→)\s*([A-Za-z_][\w. ]*?)\s*$")


_UNIT = re.compile(r"\((?:rs\.?|inr|₹|usd|\$|eur|€|gbp|£)\)", re.I)
TAX_WORDS = {"sgst", "cgst", "igst", "utgst", "gst", "vat", "cess", "tax", "taxes"}
DOC_WORDS = {"order", "invoice", "challan", "quotation", "quote", "bill", "voucher", "document",
             "receipt", "note", "dn", "so", "dc", "inv", "estimate", "proforma", "memo"}
# Aliases that are often about the company or another party rather than this document:
# suggest them, but let the user confirm.
AMBIGUOUS = {"email", "phone", "mobile", "contact", "contact person", "address", "gstin", "pan", "tax",
             "ph no", "phone no", "tel"}


def normalize(value: str) -> str:
    value = _UNIT.sub(" ", value or "")
    value = value.casefold().replace("&", " and ").replace("%", " percent ").replace("#", " # ")
    tokens = re.findall(r"#|[^\W_]+", value, re.UNICODE)
    return " ".join(tokens)


def looks_numeric(text: str) -> bool:
    return bool(_NUMERIC.match(text or "")) and any(c.isdigit() for c in text)


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ratio = SequenceMatcher(None, a, b).ratio()
    if ratio < 0.8:
        ratio *= 0.7 if len(a) <= 4 else 0.85  # near-misses ("state"/"status") are weak evidence
    ta, tb = set(a.split()), set(b.split())
    jaccard = len(ta & tb) / len(ta | tb)
    contained = 0.0
    if ta <= tb or tb <= ta:
        contained = 0.6 + 0.3 * min(len(ta), len(tb)) / max(len(ta), len(tb))
        if min(len(a), len(b)) <= 3:
            contained *= 0.7  # "No" is inside "Mobile No", but that means little
    return max(ratio, jaccard, contained)


DOC_SYNONYMS = {
    "delivery": {"challan", "dc", "dn", "delivery", "dispatch", "despatch"},
    "invoice": {"invoice", "bill", "inv"},
    "order": {"order", "so", "po"},
    "quotation": {"quotation", "quote", "estimate", "proforma", "offer"},
    "receipt": {"receipt", "grn", "mrn"},
    "request": {"request", "indent", "mr"},
    "entry": {"entry", "voucher", "jv"},
}
_doc_words: set[str] = set(DOC_WORDS)


def set_document_type(doctype: str | None) -> None:
    """Document-number/date hints only fire for words that belong to this DocType."""
    global _doc_words
    if not doctype:
        _doc_words = set(DOC_WORDS)
        return
    words = set(normalize(doctype).split()) | {"document", "voucher"}
    for word in list(words):
        words |= DOC_SYNONYMS.get(word, set())
    _doc_words = words


def _document_hints(query: str) -> dict[str, float]:
    """General rules for document number / date / amount-in-words labels."""
    tokens = query.split()
    hints: dict[str, float] = {}
    if not tokens:
        return hints
    doc_words = _doc_words & set(tokens)
    if doc_words and tokens[-1] in {"no", "number", "#", "id", "ref"}:
        hints["name"] = 0.92
    if doc_words and tokens[-1] == "date":
        hints["posting_date"] = 0.92
        hints["transaction_date"] = 0.91
    if "words" in tokens:
        hints["in_words"] = 0.95
    if query in {"prepared by", "created by", "made by", "entered by"}:
        hints["owner"] = 0.9
    return hints


def score_label(label: str, options: list[dict], aliases: dict) -> list[tuple[float, dict]]:
    """Return (score, option) pairs sorted best first."""
    query = normalize(label)
    if not query:
        return []
    q_tokens = set(query.split())
    alias_targets = aliases.get(query, [])
    alias_score = 0.82 if query in AMBIGUOUS else 0.97
    hints = _document_hints(query) if aliases is PARENT_ALIASES else {}
    scored = []
    for option in options:
        fieldname = option["value"].split(".")[-1]
        candidates = {normalize(option.get("label") or ""), normalize(fieldname.replace("_", " "))}
        score = max(_similarity(query, c) for c in candidates)
        if option["value"] == "name":
            score = 0.0  # "Name" on a print is a party name; the ID needs a "No."-style label
        c_tokens = set(" ".join(candidates).split())
        if "percent" in q_tokens and not ({"percent", "percentage"} & c_tokens):
            score -= 0.15
        if TAX_WORDS & q_tokens and not (TAX_WORDS & c_tokens):
            score -= 0.25
        if fieldname in alias_targets:
            # Earlier alias targets are preferred over later ones.
            score = max(score, alias_score - 0.02 * alias_targets.index(fieldname))
        if fieldname in hints:
            score = max(score, hints[fieldname])
        scored.append((round(max(score, 0.0), 3), option))
    scored.sort(key=lambda item: -item[0])
    return scored


def classify(scored: list[tuple[float, dict]]) -> tuple[str, float, str]:
    """Return (target, score, confidence) from scored options."""
    if not scored:
        return "", 0.0, UNMATCHED
    best, option = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    if best >= 0.85 and (best >= 0.97 or best - second >= 0.05):
        return option["value"], best, AUTO
    if best >= 0.65:
        return option["value"], best, REVIEW
    return "", best, UNMATCHED


def parse_hints(comments: str, catalog: list[dict]) -> dict:
    """Read lines like ``Order No = name`` or ``Rate -> items.rate`` from comments.

    The right-hand side may also be ``text`` (keep the original text) or ``blank``.
    """
    valid = {o["value"] for o in catalog}
    hints = {}
    for line in re.split(r"[\n\r]+|<br\s*/?>|</p>", comments or ""):
        line = re.sub(r"<[^>]+>", "", line)
        match = _HINT.match(line)
        if not match:
            continue
        label, target = normalize(match.group(1)), match.group(2).strip()
        if target.lower() in {"text", "keep", "static"}:
            hints[label] = (KEEP, "")
        elif target.lower() in {"blank", "hide", "ignore", "remove"}:
            hints[label] = (BLANK, "")
        elif target in valid:
            hints[label] = (MAP, target)
        else:
            for option in catalog:
                if normalize(option.get("label") or "") == normalize(target):
                    hints[label] = (MAP, option["value"])
                    break
    return hints


def _split_label(phrase: dict) -> tuple[str, dict | None] | None:
    """Split 'Order No: SO-001' into the label and an optional value box."""
    words = phrase["words"]
    for i, word in enumerate(words):
        if ":" not in word["text"]:
            continue
        before, _, after = word["text"].partition(":")
        label = " ".join([w["text"] for w in words[:i]] + [before]).strip()
        value_words = words[i + 1 :]
        if after.strip():
            ratio = (len(before) + 1) / max(len(word["text"]), 1)
            x = word["x0"] + (word["x1"] - word["x0"]) * ratio
            value_words = [{"text": after.strip(), "x0": x, "x1": word["x1"]}] + value_words
        value = None
        if value_words:
            value = {
                "text": " ".join(w["text"] for w in value_words),
                "x0": value_words[0]["x0"],
                "x1": value_words[-1]["x1"],
            }
        label_text = (label + ":") if label else ""
        return label_text, value
    return None


def _group_lines(texts: list[dict]) -> list[list[dict]]:
    lines: list[list[dict]] = []
    for text in sorted(texts, key=lambda t: (t["top"], t["x0"])):
        mid = (text["top"] + text["bottom"]) / 2
        for line in lines:
            ref = line[0]
            if abs((ref["top"] + ref["bottom"]) / 2 - mid) <= max(2.0, (ref["bottom"] - ref["top"]) * 0.5):
                line.append(text)
                break
        else:
            lines.append([text])
    for line in lines:
        line.sort(key=lambda t: t["x0"])
    return lines


def _child_options(catalog: list[dict]) -> dict[str, list[dict]]:
    tables: dict[str, list[dict]] = {}
    for option in catalog:
        if option.get("table"):
            tables.setdefault(option["table"], []).append(option)
    return tables


def smart_join(parts: list[str]) -> str:
    """Join text that was wrapped inside a cell: 'Amou' + 'nt (Rs)' -> 'Amount (Rs)'."""
    out = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if not out:
            out = part
            continue
        last = out.split()[-1]
        glue = ""
        if part[0] in ".,)%/:-" or out[-1] in "/-(":
            glue = ""
        elif part[0].islower() and last[-1].isalpha() and last[-1].islower():
            glue = ""  # a word broken across lines
        elif last.isupper() and last.replace("/", "").isalpha() and part.split()[0].isupper() and len(part.split()[0]) <= 2:
            glue = ""  # "UO" + "M", "HSN/SA" + "C"
        elif last[-1].isdigit() and part[0].isdigit():
            glue = ""  # "53240.0" + "0"
        else:
            glue = " "
        out = out + glue + part
    return out


# ---------- rules (horizontal) and dividers (vertical) ----------


def _hrules(layout) -> list[tuple[float, float, float]]:
    segs = []
    for ln in layout["lines"]:
        if ln["bottom"] - ln["top"] < 2 and ln["x1"] - ln["x0"] >= 3:
            segs.append(((ln["top"] + ln["bottom"]) / 2, ln["x0"], ln["x1"]))
    for r in layout["rects"]:
        h, w = r["bottom"] - r["top"], r["x1"] - r["x0"]
        if h < 2.5 and w >= 3:
            segs.append(((r["top"] + r["bottom"]) / 2, r["x0"], r["x1"]))
        elif r.get("stroke") and w >= 3:
            segs += [(r["top"], r["x0"], r["x1"]), (r["bottom"], r["x0"], r["x1"])]
    return segs


def _vrules(layout) -> list[tuple[float, float, float]]:
    out = []
    for ln in layout["lines"]:
        if ln["x1"] - ln["x0"] < 2 and ln["bottom"] - ln["top"] > 3:
            out.append(((ln["x0"] + ln["x1"]) / 2, ln["top"], ln["bottom"]))
    for r in layout["rects"]:
        h, w = r["bottom"] - r["top"], r["x1"] - r["x0"]
        if h <= 3:
            continue
        if w < 2.5:
            out.append(((r["x0"] + r["x1"]) / 2, r["top"], r["bottom"]))
        elif r.get("stroke"):
            out += [(r["x0"], r["top"], r["bottom"]), (r["x1"], r["top"], r["bottom"])]
    return out


def _coverage(segs, y, x0, x1, tol=1.2) -> float:
    spans = sorted(
        (max(a, x0), min(b, x1)) for yy, a, b in segs if abs(yy - y) <= tol and b > x0 and a < x1
    )
    covered, end = 0.0, x0
    for a, b in spans:
        a = max(a, end)
        if b > a:
            covered += b - a
            end = b
    return covered / max(x1 - x0, 1)


def _rule_ys(segs, x0, x1, min_cov=0.6) -> list[float]:
    out: list[float] = []
    for y in sorted({round(s[0], 1) for s in segs}):
        if out and y - out[-1] < 1.3:
            continue
        if _coverage(segs, y, x0, x1) >= min_cov:
            out.append(y)
    return out


def _verticals_at(vrules, y, x0, x1) -> list[float]:
    xs = sorted(x for x, top, bottom in vrules if top - 0.6 <= y <= bottom + 0.6 and x0 <= x <= x1)
    merged: list[float] = []
    for x in xs:
        if merged and x - merged[-1] < 2.5:
            continue
        merged.append(x)
    return merged


def _right_limit(layout, vrules, x0, top, bottom, line_texts=()) -> float:
    """How far a value may extend to the right before it hits a border or other text."""
    limit = layout["width"] - 12
    mid = (top + bottom) / 2
    for x, vt, vb in vrules:
        if x > x0 + 4 and vt - 1 <= mid <= vb + 1:
            limit = min(limit, x - 3)
    for t in line_texts:
        if t["x0"] > x0 + 4:
            limit = min(limit, t["x0"] - 4)
    return round(max(limit, x0 + 30), 2)


# ---------- table ----------


def _find_anchor(lines, catalog):
    best = None
    for line_index, line in enumerate(lines):
        if len(line) < 2:
            continue
        for table, options in _child_options(catalog).items():
            scores = [score_label(t["text"], options, CHILD_ALIASES)[:1] for t in line]
            hits = [s[0][0] for s in scores if s and s[0][0] >= 0.6]
            if len(hits) < 2 or len(hits) < len(line) * 0.4:
                continue
            key = (len(hits), sum(hits))
            if best is None or key > best[0]:
                best = (key, line_index, table)
    return best


def _find_table(lines, catalog, layout):
    found = _find_anchor(lines, catalog)
    if not found:
        return None
    _, line_index, table = found
    anchor = lines[line_index]
    ax0, ax1 = min(t["x0"] for t in anchor), max(t["x1"] for t in anchor)
    a_top, a_bottom = min(t["top"] for t in anchor), max(t["bottom"] for t in anchor)
    line_h = max(a_bottom - a_top, 6)
    segs, vrules = _hrules(layout), _vrules(layout)
    rules = _rule_ys(segs, ax0, ax1, 0.6)

    # 1. header band: between the ruled lines around the anchor, or the text lines next to it
    above = [y for y in rules if a_top - 45 <= y <= a_top + 1]
    below = [y for y in rules if a_bottom - 1 <= y <= a_bottom + 45]
    if above and below:
        band_top, band_bottom = max(above), min(below)
    else:
        band_top, band_bottom = a_top - 0.5, a_bottom + 0.5
        for direction in (-1, 1):
            index, count = line_index, 0
            while count < 2:
                index += direction
                if not 0 <= index < len(lines):
                    break
                line = lines[index]
                top, bottom = min(t["top"] for t in line), max(t["bottom"] for t in line)
                gap = (band_top - bottom) if direction < 0 else (top - band_bottom)
                if gap > line_h * 0.9 or any(t["x0"] < ax0 - 25 or t["x1"] > ax1 + 25 for t in line):
                    break
                if direction > 0 and any(looks_numeric(t["text"]) for t in line):
                    break  # first body row
                if direction < 0:
                    band_top = top - 0.5
                else:
                    band_bottom = bottom + 0.5
                count += 1
    if above and below:
        # the ruled lines tell us how wide the table really is
        for y in (band_top, band_bottom):
            spans = sorted((a, b) for yy, a, b in segs if abs(yy - y) <= 1.2)
            lo, hi = ax0, ax1
            changed = True
            while changed:
                changed = False
                for a, b in spans:
                    if a <= hi + 2 and b >= lo - 2 and (a < lo - 0.5 or b > hi + 0.5):
                        lo, hi = min(lo, a), max(hi, b)
                        changed = True
            ax0, ax1 = min(ax0, lo), max(ax1, hi)
    else:
        for t in layout["texts"]:
            mid = (t["top"] + t["bottom"]) / 2
            if band_top <= mid <= band_bottom:
                ax0, ax1 = min(ax0, t["x0"]), max(ax1, t["x1"])
    band = [
        t
        for t in layout["texts"]
        if band_top <= (t["top"] + t["bottom"]) / 2 <= band_bottom and ax0 - 30 <= t["x0"] and t["x1"] <= ax1 + 30
    ]

    # 2. columns: from the vertical borders below the header, else from the heading positions
    body_probe = next(
        ((min(t["top"] for t in ln) + max(t["bottom"] for t in ln)) / 2
         for ln in lines if min(t["top"] for t in ln) > band_bottom),
        band_bottom + 6,
    )
    edges = _verticals_at(vrules, body_probe, ax0 - 30, ax1 + 30)
    if len(edges) < 3:
        edges = _verticals_at(vrules, (band_top + band_bottom) / 2, ax0 - 30, ax1 + 30)
    bordered = len(edges) >= 3
    groups: list[dict] = []
    if bordered:
        edges = [e for i, e in enumerate(edges) if i == 0 or e - edges[i - 1] >= 3]
        col_texts: list[list[dict]] = [[] for _ in edges[:-1]]
        for t in band:
            mid_y = (t["top"] + t["bottom"]) / 2
            cell = _verticals_at(vrules, mid_y, ax0 - 30, ax1 + 30)
            left = max([x for x in cell if x <= t["x0"] + 1.5] or [edges[0]])
            right = min([x for x in cell if x >= t["x1"] - 1.5] or [edges[-1]])
            cols = [i for i in range(len(edges) - 1) if edges[i] >= left - 1 and edges[i + 1] <= right + 1]
            if not cols:
                center = (t["x0"] + t["x1"]) / 2
                cols = [i for i in range(len(edges) - 1) if edges[i] <= center < edges[i + 1]]
            if len(cols) > 1:
                group = next((g for g in groups if g["cols"] == cols), None)
                if not group:
                    group = {"cols": cols, "texts": []}
                    groups.append(group)
                group["texts"].append(t)
            elif cols:
                col_texts[cols[0]].append(t)
    else:
        clusters = [{"x0": t["x0"], "x1": t["x1"], "texts": [t]} for t in anchor]
        for t in band:
            if t in anchor:
                continue
            overlaps = [c for c in clusters if min(c["x1"], t["x1"]) - max(c["x0"], t["x0"]) > 1]
            if len(overlaps) > 1:
                cols = [clusters.index(c) for c in overlaps]
                group = next((g for g in groups if g["cols"] == cols), None)
                if not group:
                    group = {"cols": cols, "texts": []}
                    groups.append(group)
                group["texts"].append(t)
            elif overlaps:
                overlaps[0]["texts"].append(t)
                overlaps[0]["x0"], overlaps[0]["x1"] = min(overlaps[0]["x0"], t["x0"]), max(overlaps[0]["x1"], t["x1"])
            else:
                center = (t["x0"] + t["x1"]) / 2
                nearest = min(clusters, key=lambda c: abs((c["x0"] + c["x1"]) / 2 - center))
                nearest["texts"].append(t)
        clusters.sort(key=lambda c: c["x0"])
        edges = [clusters[0]["x0"] - 3]
        for prev, cur in zip(clusters, clusters[1:]):
            edges.append((prev["x1"] + cur["x0"]) / 2)
        edges.append(clusters[-1]["x1"] + 3)
        col_texts = [c["texts"] for c in clusters]

    # drop empty columns at the edges only when they have no heading at all
    # 3. body rows
    table_x0, table_x1 = edges[0], edges[-1]
    table_rules = _rule_ys(segs, table_x0, table_x1, 0.5)
    parent_options = [o for o in catalog if not o.get("table")]
    band_ids = {t["id"] for t in band}
    body, prev_bottom = [], band_bottom
    later = [
        [t for t in ln if t["id"] not in band_ids]
        for ln in lines
        if min(t["top"] for t in ln) >= band_top
    ]
    later = [ln for ln in later if ln and min(t["top"] for t in ln) > band_bottom - 1]
    pitch = line_h * 2.6
    stop_index = len(later)
    for index, line in enumerate(later):
        top = min(t["top"] for t in line)
        if top - prev_bottom > pitch * (2 if body else 3):
            stop_index = index
            break
        if len(body) >= 2:
            tops = [min(t["top"] for t in row) for row in body]
            step = statistics.median(b - a for a, b in zip(tops, tops[1:]))
            if step > line_h * 0.5 and top - tops[-1] > max(step * 1.6, line_h * 2.2):
                stop_index = index
                break
        slack_left, slack_right = (8, 8) if bordered else (60, 80)
        if any(t["x0"] < table_x0 - slack_left or t["x1"] > table_x1 + slack_right for t in line):
            stop_index = index
            break
        if any(":" in t["text"] for t in line if not looks_numeric(t["text"])):
            stop_index = index
            break
        first = line[0]["text"]
        label_scores = score_label(first, parent_options, PARENT_ALIASES)
        if not looks_numeric(first) and label_scores and label_scores[0][0] >= 0.85 and len(line) <= 3:
            stop_index = index
            break
        if body:
            ruled = any(prev_bottom - 0.5 <= y <= top + 0.5 for y in table_rules)
            in_first = any(edges[0] <= (t["x0"] + t["x1"]) / 2 < edges[1] for t in line)
            if ruled and not in_first:
                stop_index = index  # a new ruled row with nothing in the first column: totals
                break
            body_bold = all(t["bold"] for row in body for t in row)
            if not in_first and all(t["bold"] for t in line) and not body_bold:
                stop_index = index
                break
        body.append(line)
        prev_bottom = max(t["bottom"] for t in line)

    if not bordered and body:
        # borderless: right-aligned numbers often stick out past the last heading
        body_texts = [t for line in body for t in line]
        edges[0] = min(edges[0], min(t["x0"] for t in body_texts) - 3)
        edges[-1] = max(edges[-1], max(t["x1"] for t in body_texts) + 3)
        table_x0, table_x1 = edges[0], edges[-1]
    body_bottom = prev_bottom
    closing = [y for y in table_rules if prev_bottom - 0.5 <= y <= prev_bottom + 12]
    if closing:
        body_bottom = min(closing)

    # 4. a totals row right under the body (numbers in the table's columns)
    totals = []
    for line in later[stop_index : stop_index + 4]:
        inside = [t for t in line if table_x0 - 2 <= t["x0"] and t["x1"] <= table_x1 + 2]
        if not inside or len(inside) < len(line) or any(":" in t["text"] for t in line):
            break
        if not all(looks_numeric(t["text"]) for t in inside):
            break  # a totals row is only numbers; "Freight 500.00" is a label/value pair
        totals.extend(inside)

    return {
        "table": table,
        "edges": [round(e, 2) for e in edges],
        "col_texts": col_texts,
        "groups": groups,
        "band": band,
        "band_top": band_top,
        "band_bottom": band_bottom,
        "body": body,
        "body_bottom": body_bottom,
        "bordered": bordered,
        "totals": totals,
        "line_h": line_h,
    }


def _first_row(found) -> list[dict]:
    """Texts of the first item row (a row can wrap over several lines)."""
    edges, body = found["edges"], found["body"]
    out = []
    for index, line in enumerate(body):
        starts_row = any(edges[0] <= (t["x0"] + t["x1"]) / 2 < edges[1] for t in line)
        if index and starts_row:
            break
        out.extend(line)
    return out


def _columns(found):
    edges = found["edges"]
    body_texts = [t for line in found["body"] for t in line]
    first_row = _first_row(found)
    columns = []
    for i, texts in enumerate(found["col_texts"]):
        x0, x1 = edges[i], edges[i + 1]
        texts = sorted(texts, key=lambda t: (round(t["top"]), t["x0"]))
        own = smart_join([t["text"] for t in texts])
        group = next((g for g in found["groups"] if i in g["cols"]), None)
        group_text = smart_join([t["text"] for t in sorted(group["texts"], key=lambda t: (t["top"], t["x0"]))]) if group else ""
        cells = [t for t in body_texts if x0 <= (t["x0"] + t["x1"]) / 2 < x1]
        align = "left"
        if cells:
            spread_right = statistics.pstdev([c["x1"] for c in cells]) if len(cells) > 1 else 0
            spread_left = statistics.pstdev([c["x0"] for c in cells]) if len(cells) > 1 else 0
            gap_left = statistics.mean(c["x0"] for c in cells) - x0
            gap_right = x1 - statistics.mean(c["x1"] for c in cells)
            if spread_right + 0.5 < spread_left:
                align = "right"
            elif spread_left + 0.5 < spread_right:
                align = "left"
            elif abs(gap_left - gap_right) < 3:
                numeric = sum(looks_numeric(c["text"]) for c in cells) > len(cells) / 2
                align = "right" if numeric else "center"
            elif gap_right < gap_left:
                align = "right"
        head_box = {
            "x0": min([t["x0"] for t in texts] or [x0 + 3]),
            "x1": max([t["x1"] for t in texts] or [x1 - 3]),
        }
        head_align = _head_align(head_box, x0, x1) if texts else "center"
        sample_parts = sorted(
            [t for t in first_row if x0 <= (t["x0"] + t["x1"]) / 2 < x1], key=lambda t: (t["top"], t["x0"])
        )
        columns.append(
            {
                "id": texts[0]["id"] if texts else f"col{i}",
                "x0": round(x0, 2),
                "x1": round(x1, 2),
                "align": align,
                "pad": _pad(align, cells, x0, x1),
                "head_align": head_align,
                "head_pad": _pad(head_align, [head_box], x0, x1),
                "text": own,
                "label": (group_text + " " + own).strip() if group_text else own,
                "style_id": texts[0]["id"] if texts else (group["texts"][0]["id"] if group else None),
                "sample": smart_join([c["text"] for c in sample_parts])[:60],
            }
        )
    return columns


def _header_rows(found, columns):
    groups = found["groups"]
    if not groups:
        return [[{"col": i, "text": c["text"], "colspan": 1, "rowspan": 1} for i, c in enumerate(columns)]]
    row1, row2 = [], []
    in_group = {i: g for g in groups for i in g["cols"]}
    for i, column in enumerate(columns):
        group = in_group.get(i)
        if group is None:
            row1.append({"col": i, "text": column["text"], "colspan": 1, "rowspan": 2})
        else:
            if i == group["cols"][0]:
                text = smart_join([t["text"] for t in sorted(group["texts"], key=lambda t: (t["top"], t["x0"]))])
                row1.append(
                    {"col": i, "text": text, "colspan": len(group["cols"]), "rowspan": 1,
                     "style_id": group["texts"][0]["id"], "align": "center"}
                )
            row2.append({"col": i, "text": column["text"], "colspan": 1, "rowspan": 1})
    return [row1, row2]


# ---------- totals helper ----------

TOTAL_FOR = {
    "amount": "total",
    "net_amount": "net_total",
    "base_amount": "base_total",
    "base_net_amount": "base_net_total",
    "qty": "total_qty",
    "stock_qty": "total_qty",
    "total_weight": "total_net_weight",
    "tax_amount": "total_taxes_and_charges",
}


def looks_like_data(text: str) -> bool:
    """Numbers and dates from the sample document should never be printed as-is."""
    text = (text or "").strip()
    return looks_numeric(text) or bool(re.match(r"^\d{1,4}[./-]\d{1,2}[./-]\d{1,4}$", text))


def analyse(
    layout: dict, catalog: list[dict], hints: dict | None = None, doctype: str | None = None
) -> tuple[dict, list[dict]]:
    """Annotate ``layout`` with fields/table and return (layout, mapping rows)."""
    hints = hints or {}
    set_document_type(doctype)
    texts = layout["texts"]
    by_id = {t["id"]: t for t in texts}
    lines = _group_lines(texts)
    parent_options = [o for o in catalog if not o.get("table")]
    rows: list[dict] = []
    vrules = _vrules(layout)

    def make_row(element, kind, label, sample, options, aliases, suggestion=None):
        hint = hints.get(normalize(label.rstrip(":")))
        if hint:
            action, target = hint
            score, confidence = 1.0, AUTO
        elif suggestion:
            target, score, confidence = suggestion, 0.8, REVIEW
            action = MAP
        else:
            target, score, confidence = classify(score_label(label.rstrip(":"), options, aliases))
            if target:
                action = MAP
            else:
                action = BLANK if looks_like_data(sample) else KEEP
        rows.append(
            {
                "element_id": element,
                "kind": kind,
                "detected_label": label.rstrip(":").strip()[:140],
                "sample_value": (sample or "")[:140],
                "target_field": target,
                "match_score": round(score * 100, 1),
                "confidence": confidence,
                "action": action,
            }
        )
        return rows[-1]

    used: set[str] = set()
    layout["values"] = {}

    # ----- table -----
    found = _find_table(lines, catalog, layout)
    layout["table"] = None
    if found:
        columns = _columns(found)
        child = _child_options(catalog)[found["table"]]
        column_targets = {}
        for column in columns:
            row = make_row(column["id"], "Column", column["label"], column["sample"], child, CHILD_ALIASES)
            column_targets[column["id"]] = row["target_field"]
        body_ids = [t["id"] for line in found["body"] for t in line]
        used |= {t["id"] for t in found["band"]} | set(body_ids)
        body_texts = [t for line in found["body"] for t in line]
        header_fill = None
        for rect in layout["rects"]:
            if (
                rect["fill"]
                and rect["x1"] - rect["x0"] > 6
                and rect["bottom"] - rect["top"] > 4
                and _luminance(rect["fill"]) > 0.35
                and rect["fill"] != "#ffffff"
                and rect["top"] <= found["band_top"] + 4
                and rect["bottom"] >= found["band_bottom"] - 4
                and rect["bottom"] - rect["top"] < (found["band_bottom"] - found["band_top"]) * 2
            ):
                header_fill = rect["fill"]
        band = found["band"]
        layout["table"] = {
            "field": found["table"],
            "top": round(found["band_top"] - (0 if found["bordered"] else 1.5), 2),
            "bottom": round(found["body_bottom"] + (0 if found["bordered"] else 1.5), 2),
            "columns": columns,
            "header_rows": _header_rows(found, columns),
            "header_ids": [t["id"] for t in band],
            "body_ids": body_ids,
            "body_size": statistics.median([t["size"] for t in body_texts]) if body_texts else band[0]["size"],
            "head_size": statistics.median([t["size"] for t in band]),
            "row_pitch": _row_pitch(found),
            "body_family": (body_texts or band)[0].get("family"),
            "bordered": found["bordered"],
            "header_fill": header_fill,
        }
        # totals row: group the numbers by column, join wrapped fragments
        edges = found["edges"]
        by_col: dict[int, list[dict]] = {}
        for t in found["totals"]:
            center = (t["x0"] + t["x1"]) / 2
            for i in range(len(edges) - 1):
                if edges[i] <= center < edges[i + 1]:
                    by_col.setdefault(i, []).append(t)
        for i, parts in sorted(by_col.items()):
            parts.sort(key=lambda t: t["top"])
            head, column = parts[0], columns[i]
            used |= {p["id"] for p in parts}
            target = column_targets.get(column["id"]) or ""
            total_field = TOTAL_FOR.get(target.split(".")[-1]) if target else None
            if total_field and not any(o["value"] == total_field for o in parent_options):
                total_field = None
            layout["values"][head["id"]] = {
                "consumed": [p["id"] for p in parts[1:]],
                "x0": column["x0"] + 2,
                "x1": column["x1"] - column["pad"],
                "top": head["top"],
                "align": "right",
                "limit_x1": column["x1"] - 2,
            }
            make_row(
                head["id"], "Text", f"Total under '{column['label']}'",
                smart_join([p["text"] for p in parts]), parent_options, PARENT_ALIASES,
                suggestion=total_field,
            )

    # ----- label / value pairs -----
    fields = {}
    line_of = {}
    for index, line in enumerate(lines):
        for t in line:
            line_of[t["id"]] = index

    def is_label(p, following=None) -> bool:
        if p is None:
            return False
        if p["text"].lstrip().startswith(":"):
            return False
        if _split_label(p):
            return True
        if following is not None and following["text"].lstrip().startswith(":"):
            return True  # "Country" followed by ":" is the next label
        if p["bold"] and not looks_like_data(p["text"]) and text_is_bold_label:
            return True
        if looks_like_data(p["text"]):
            return False
        scored = score_label(p["text"], parent_options, PARENT_ALIASES)
        return bool(scored) and scored[0][0] >= 0.9

    colon_labels = [
        t for t in texts
        if t["text"].strip(" :")
        and (t["text"].rstrip().endswith(":") or (_split_label(t) or ("",))[0])
    ]
    text_is_bold_label = bool(colon_labels) and sum(t["bold"] for t in colon_labels) >= 0.7 * len(colon_labels) and any(
        not t["bold"] for t in texts
    )

    def context_words(label_phrase) -> set[str]:
        """Words of the nearest heading above a label, e.g. 'Ship To' or 'Bill To'."""
        best = None
        for t in texts:
            if t["bottom"] > label_phrase["top"] or label_phrase["top"] - t["bottom"] > 140:
                continue
            if t["x1"] < label_phrase["x0"] - 5 or t["x0"] > label_phrase["x0"] + 220:
                continue
            words = set(normalize(t["text"]).split())
            if words & {"ship", "shipping", "consignee", "deliver", "delivery", "bill", "billing", "buyer", "sold", "customer", "supplier", "vendor"} and len(t["text"]) <= 30:
                if best is None or t["bottom"] > best["bottom"]:
                    best = t
        return set(normalize(best["text"]).split()) if best else set()

    def score_field(label_phrase, label):
        context = context_words(label_phrase)
        query = normalize(label.rstrip(":"))
        shipping = bool(context & {"ship", "shipping", "consignee", "deliver", "delivery"})
        if shipping and query in {"address", "shipping address", "delivery address"}:
            if any(o["value"] == "shipping_address" for o in parent_options):
                return "shipping_address"
        return None

    def continuation(value, label_x0, start_line):
        """Extra lines of a value (e.g. an address) aligned under its first line."""
        extra, bottom = [], value["bottom"]
        for line in lines[start_line + 1 : start_line + 8]:
            candidates = [t for t in line if t["id"] not in used and abs(t["x0"] - value["x0"]) <= 2.5]
            if not candidates:
                if min(t["top"] for t in line) - bottom > value["size"] * 0.8:
                    break
                continue
            t = candidates[0]
            if t["top"] - bottom > t["size"] * 0.9:
                break
            if any(label_x0 - 1 <= o["x0"] < t["x0"] - 1 for o in line if o is not t):
                break
            if t["bold"] != value.get("bold", False):
                break
            extra.append(t)
            bottom = t["bottom"]
        return extra

    for line_index, line in enumerate(lines):
        items = [t for t in line if t["id"] not in used]
        i = 0
        while i < len(items):
            text = items[i]
            if text["id"] in used:
                i += 1
                continue
            nxt = items[i + 1] if i + 1 < len(items) else None
            label, value, prefix, colon_x1, consumed = None, None, None, None, []
            split = _split_label(text)
            if split and split[0] and len(split[0]) > 45:
                split = None
            if split and split[0]:
                label, inline = split
                if inline and inline["text"].strip():
                    value = {"text": inline["text"], "x0": inline["x0"], "x1": inline["x1"]}
                else:
                    colon_x1 = text["x1"]
                    following = items[i + 2] if i + 2 < len(items) else None
                    if nxt and not is_label(nxt, following) and nxt["id"] not in used:
                        value = {"text": nxt["text"], "x0": nxt["x0"], "x1": nxt["x1"]}
                        consumed.append(nxt)
            elif nxt and nxt["text"].lstrip().startswith(":") and not looks_like_data(text["text"]) and len(text["text"]) <= 40:
                label = text["text"]
                colon = nxt
                consumed.append(colon)
                rest = colon["text"].lstrip()[1:].strip()
                prefix = {"text": ":", "x0": colon["x0"], "top": colon["top"], "id": colon["id"]}
                colon_x1 = colon["x0"] + colon["size"] * 0.35
                if rest:
                    words = colon["words"]
                    start = words[1]["x0"] if words[0]["text"] == ":" and len(words) > 1 else colon_x1 + 2
                    value = {"text": rest, "x0": start, "x1": colon["x1"]}
                else:
                    after = items[i + 2] if i + 2 < len(items) else None
                    following = items[i + 3] if i + 3 < len(items) else None
                    if after and not is_label(after, following) and after["id"] not in used:
                        value = {"text": after["text"], "x0": after["x0"], "x1": after["x1"]}
                        consumed.append(after)
            elif nxt and not looks_like_data(text["text"]) and len(text["text"]) <= 40:
                scored = score_label(text["text"], parent_options, PARENT_ALIASES)
                if (
                    scored
                    and scored[0][0] >= 0.75
                    and not is_label(nxt, items[i + 2] if i + 2 < len(items) else None)
                    and not nxt["text"].lstrip().startswith(":")
                    and nxt["x0"] - text["x1"] < layout["width"] * 0.35
                ):
                    label = text["text"]
                    value = {"text": nxt["text"], "x0": nxt["x0"], "x1": nxt["x1"]}
                    consumed.append(nxt)
            if not label:
                i += 1
                continue

            used.add(text["id"])
            used |= {c["id"] for c in consumed}
            label_x1 = text["x1"]
            if value and not consumed and split:
                label_x1 = max(text["x0"] + 1, value["x0"] - 2)
            source = consumed[-1] if consumed and consumed[-1] is not prefix else text
            if value is None:
                x0 = (colon_x1 or label_x1) + 5
                value = {"text": "", "x0": x0, "x1": x0 + 60}
            value.update(
                {
                    "top": source["top"] if consumed else text["top"],
                    "bottom": source["bottom"] if consumed else text["bottom"],
                    "size": source["size"],
                    "bold": source["bold"] if consumed else False,
                    "style_id": source["id"] if consumed and source is not text else None,
                }
            )
            if value["text"]:
                extra = continuation(value, text["x0"], line_index)
                if extra:
                    used |= {e["id"] for e in extra}
                    consumed += extra
                    value["text"] = " ".join([value["text"]] + [e["text"] for e in extra])
                    value["bottom"] = extra[-1]["bottom"]
                    value["multiline"] = True
            if value["x0"] < label_x1 - 1 and not split:
                value["below"] = True  # the original prints value and label on top of each other
            elif value["x0"] < label_x1 - 1 and split and consumed:
                value["below"] = True
            value["limit_x1"] = _right_limit(
                layout, vrules, value["x0"], value["top"], value["bottom"],
                [t for t in line if t["id"] not in {c["id"] for c in consumed} and t is not text],
            )
            value["consumed"] = [c["id"] for c in consumed]
            value["prefix"] = prefix
            value["numeric"] = looks_numeric(value["text"])
            fields[text["id"]] = {"label": label, "label_x1": label_x1, "value": value}
            make_row(
                text["id"], "Field", label, value["text"], parent_options, PARENT_ALIASES,
                suggestion=score_field(text, label),
            )
            i += 1

    # ----- everything else can be mapped too -----
    for t in sorted(texts, key=lambda t: (t["top"], t["x0"])):
        if t["id"] in used or t["id"] in layout["values"]:
            continue
        if not re.sub(r"[\s:.\-#|_*]+", "", t["text"]):
            continue
        line = next((ln for ln in lines if t in ln), [t])
        layout["values"][t["id"]] = {
            "consumed": [],
            "x0": t["x0"],
            "x1": t["x1"],
            "top": t["top"],
            "align": "right" if looks_numeric(t["text"]) else "left",
            "limit_x1": _right_limit(layout, vrules, t["x0"], t["top"], t["bottom"], [o for o in line if o is not t]),
        }
        data = looks_like_data(t["text"])
        neighbour = next(
            (o for o in sorted(line, key=lambda o: -o["x1"]) if o["x1"] <= t["x0"] and not looks_like_data(o["text"])),
            None,
        )
        rows.append(
            {
                "element_id": t["id"],
                "kind": "Text",
                # a number or date on its own is data from the sample: blank it and ask
                "detected_label": (f"Value next to '{neighbour['text'][:60]}'" if data and neighbour else t["text"])[:140],
                "sample_value": t["text"][:140] if data else "",
                "target_field": "",
                "match_score": 0,
                "confidence": REVIEW if data else AUTO,
                "action": BLANK if data else KEEP,
            }
        )
    layout["fields"] = fields
    return layout, rows


def _luminance(color: str) -> float:
    try:
        r, g, b = (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    except (ValueError, TypeError, IndexError):
        return 0.0
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _pad(align, cells, x0, x1):
    """Distance between the column edge and the text, so text sits where it did."""
    if not cells or align == "center":
        return 3.0
    if align == "right":
        gap = x1 - statistics.mean(c["x1"] for c in cells)
    else:
        gap = statistics.mean(c["x0"] for c in cells) - x0
    return round(max(1.0, min(gap, (x1 - x0) * 0.4)), 2)


def _head_align(head, x0, x1):
    gap_left, gap_right = head["x0"] - x0, x1 - head["x1"]
    if abs(gap_left - gap_right) < 3:
        return "center"
    return "right" if gap_right < gap_left else "left"


def _row_pitch(found) -> float:
    tops = [min(t["top"] for t in line) for line in found["body"]]
    if len(tops) >= 2:
        return round(statistics.median(b - a for a, b in zip(tops, tops[1:])), 2)
    if tops:
        return round(max(found["body_bottom"] - found["band_bottom"], found["line_h"] * 1.6), 2)
    return round(found["line_h"] * 1.8, 2)


def is_valid_target(target: str) -> bool:
    return bool(_FIELDNAME.match(target or ""))
