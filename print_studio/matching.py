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
    "party": ["customer_name", "supplier_name"],
    "party name": ["customer_name", "supplier_name"],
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
    "serial no": ["idx"],
    "no": ["idx"],
    "#": ["idx"],
    "item": ["item_code", "item_name"],
    "item code": ["item_code"],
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


def normalize(value: str) -> str:
    value = value.casefold().replace("&", " and ").replace("#", " # ")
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
    ta, tb = set(a.split()), set(b.split())
    jaccard = len(ta & tb) / len(ta | tb)
    contained = 0.0
    if ta <= tb or tb <= ta:
        contained = 0.6 + 0.3 * min(len(ta), len(tb)) / max(len(ta), len(tb))
    return max(ratio, jaccard, contained)


def score_label(label: str, options: list[dict], aliases: dict) -> list[tuple[float, dict]]:
    """Return (score, option) pairs sorted best first."""
    query = normalize(label)
    if not query:
        return []
    alias_targets = aliases.get(query, [])
    scored = []
    for option in options:
        fieldname = option["value"].split(".")[-1]
        candidates = {normalize(option.get("label") or ""), normalize(fieldname.replace("_", " "))}
        score = max(_similarity(query, c) for c in candidates)
        if fieldname in alias_targets:
            # Earlier alias targets are preferred over later ones.
            score = max(score, 0.97 - 0.02 * alias_targets.index(fieldname))
        scored.append((round(score, 3), option))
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
    if best >= 0.6:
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


def _find_table(lines, catalog):
    best = None
    for line_index, line in enumerate(lines):
        if len(line) < 2:
            continue
        for table, options in _child_options(catalog).items():
            scores = [score_label(t["text"], options, CHILD_ALIASES)[:1] for t in line]
            hits = [s[0][0] for s in scores if s and s[0][0] >= 0.6]
            if len(hits) < 2 or len(hits) < len(line) * 0.5:
                continue
            key = (len(hits), sum(hits))
            if best is None or key > best[0]:
                best = (key, line_index, table)
    if not best:
        return None
    _, line_index, table = best
    header = lines[line_index]
    header_top = min(t["top"] for t in header)
    header_bottom = max(t["bottom"] for t in header)
    left_limit = min(t["x0"] for t in header) - 60
    right_limit = max(t["x1"] for t in header) + 80

    body, previous_bottom = [], header_bottom
    pitch = max(header_bottom - header_top, 8) * 2.6
    parent_options = [o for o in catalog if not o.get("table")]
    for line in lines[line_index + 1 :]:
        top = min(t["top"] for t in line)
        if top - previous_bottom > pitch * (2 if body else 3):
            break
        if len(body) >= 2:
            tops = [min(t["top"] for t in row) for row in body]
            step = statistics.median(b - a for a, b in zip(tops, tops[1:]))
            if top - tops[-1] > step * 1.6:
                break
        center = (left_limit + right_limit) / 2
        if body and line[0]["x0"] > center and not looks_numeric(line[0]["text"]):
            break  # e.g. "Freight Charges   500.00" under the right-hand columns
        if any(t["x0"] < left_limit or t["x1"] > right_limit for t in line):
            break
        first = line[0]["text"]
        if ":" in first or any(":" in t["text"] for t in line if not looks_numeric(t["text"])):
            break
        label_scores = score_label(first, parent_options, PARENT_ALIASES)
        if not looks_numeric(first) and label_scores and label_scores[0][0] >= 0.85:
            break  # e.g. "Total", "Grand Total"
        body.append(line)
        previous_bottom = max(t["bottom"] for t in line)

    return {
        "table": table,
        "line_index": line_index,
        "header": header,
        "body": body,
        "top": header_top,
        "bottom": previous_bottom,
    }


def _columns(table, layout):
    header = table["header"]
    body_texts = [t for line in table["body"] for t in line]
    verticals = [
        (ln["x0"] + ln["x1"]) / 2
        for ln in layout["lines"]
        if ln["x1"] - ln["x0"] < 2 and ln["top"] <= table["top"] + 2 and ln["bottom"] >= table["top"] + 4
    ] + [
        x
        for r in layout["rects"]
        if r["top"] <= table["top"] + 2 and r["bottom"] >= table["top"] + 4 and r["stroke"]
        for x in (r["x0"], r["x1"])
    ]
    left = min([t["x0"] for t in header] + [t["x0"] for t in body_texts]) - 3
    right = max([t["x1"] for t in header] + [t["x1"] for t in body_texts]) + 3
    outer = [x for x in verticals if left - 25 <= x <= left + 3]
    if outer:
        left = min(outer)
    outer = [x for x in verticals if right - 3 <= x <= right + 25]
    if outer:
        right = max(outer)

    edges = [left]
    for prev, cur in zip(header, header[1:]):
        between = [x for x in verticals if prev["x1"] - 1 <= x <= cur["x0"] + 1]
        edges.append(min(between, key=lambda x: abs(x - (prev["x1"] + cur["x0"]) / 2)) if between else (prev["x1"] + cur["x0"]) / 2)
    edges.append(right)

    columns = []
    for i, head in enumerate(header):
        x0, x1 = edges[i], edges[i + 1]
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
                align = "center"
            elif gap_right < gap_left:
                align = "right"
        columns.append(
            {
                "id": head["id"],
                "x0": round(x0, 2),
                "x1": round(x1, 2),
                "align": align,
                "pad": _pad(align, cells, x0, x1),
                "head_align": _head_align(head, x0, x1),
                "head_pad": _pad(_head_align(head, x0, x1), [head], x0, x1),
                "sample": cells[0]["text"] if cells else "",
            }
        )
    return columns


def analyse(layout: dict, catalog: list[dict], hints: dict | None = None) -> tuple[dict, list[dict]]:
    """Annotate ``layout`` with fields/table and return (layout, mapping rows)."""
    hints = hints or {}
    texts = layout["texts"]
    lines = _group_lines(texts)
    parent_options = [o for o in catalog if not o.get("table")]
    rows: list[dict] = []

    def make_row(element, kind, label, sample, options, aliases):
        hint = hints.get(normalize(label.rstrip(":")))
        if hint:
            action, target = hint
            score, confidence = 1.0, AUTO
        else:
            target, score, confidence = classify(score_label(label.rstrip(":"), options, aliases))
            action = MAP if target else KEEP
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

    table = _find_table(lines, catalog)
    if table:
        table_ids = {t["id"] for t in table["header"]} | {t["id"] for line in table["body"] for t in line}
        child = _child_options(catalog)[table["table"]]
        columns = _columns(table, layout)
        for head, column in zip(table["header"], columns):
            make_row(head["id"], "Column", head["text"], column["sample"], child, CHILD_ALIASES)
        top, bottom = _snap_edges(layout, table["top"], table["bottom"])
        layout["table"] = {
            "field": table["table"],
            "top": top,
            "bottom": bottom,
            "columns": columns,
            "header_ids": [t["id"] for t in table["header"]],
            "body_ids": [t["id"] for line in table["body"] for t in line],
            "body_size": statistics.median([t["size"] for line in table["body"] for t in line])
            if table["body"]
            else table["header"][0]["size"],
            "row_pitch": _row_pitch(table),
            "body_family": ([t.get("family") for line in table["body"] for t in line] or [table["header"][0].get("family")])[0],
        }
    else:
        table_ids = set()
        layout["table"] = None

    fields = {}
    for line in lines:
        line = [t for t in line if t["id"] not in table_ids]
        i = 0
        while i < len(line):
            text = line[i]
            split = _split_label(text)
            value = None
            if split:
                label, value = split
                if not label:
                    i += 1
                    continue
                nxt = line[i + 1] if i + 1 < len(line) else None
                nxt_is_label = bool(nxt) and (
                    bool(_split_label(nxt))
                    or (
                        not looks_numeric(nxt["text"])
                        and (score_label(nxt["text"], parent_options, PARENT_ALIASES) or [(0,)])[0][0] >= 0.9
                    )
                )
                if value is None and nxt and not nxt_is_label:
                    value = {"text": nxt["text"], "x0": nxt["x0"], "x1": nxt["x1"], "consumed": nxt["id"]}
            elif i + 1 < len(line) and not looks_numeric(text["text"]) and len(text["text"]) <= 40:
                nxt = line[i + 1]
                scored = score_label(text["text"], parent_options, PARENT_ALIASES)
                next_scored = score_label(nxt["text"], parent_options, PARENT_ALIASES)
                if (
                    scored
                    and scored[0][0] >= 0.75
                    and not _split_label(nxt)
                    and not (next_scored and next_scored[0][0] >= 0.75 and not looks_numeric(nxt["text"]))
                    and nxt["x0"] - text["x1"] < layout["width"] * 0.45
                ):
                    label = text["text"]
                    value = {"text": nxt["text"], "x0": nxt["x0"], "x1": nxt["x1"], "consumed": nxt["id"]}
                else:
                    i += 1
                    continue
            else:
                i += 1
                continue

            label_width = text["x1"] - text["x0"]
            if value and value.get("consumed") is None and split:
                # label and value share a phrase: shrink the label box
                label_width = max(1, value["x0"] - text["x0"])
            fields[text["id"]] = {
                "label": label,
                "label_x1": text["x0"] + label_width,
                "value": value,
            }
            make_row(text["id"], "Field", label, value["text"] if value else "", parent_options, PARENT_ALIASES)
            i += 2 if value and value.get("consumed") else 1
    layout["fields"] = fields
    return layout, rows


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


def _snap_edges(layout, top, bottom):
    """Grow the table box to swallow its own horizontal border lines."""
    ys = [ln["top"] for ln in layout["lines"] if ln["bottom"] - ln["top"] < 2] + [
        y
        for r in layout["rects"]
        for y in ((r["top"], r["bottom"]) if r["stroke"] or r["fill"] else ())
    ]
    above = [y for y in ys if top - 10 <= y <= top]
    below = [y for y in ys if bottom <= y <= bottom + 10]
    new_top = (min(above) if above else top) - 1.5
    new_bottom = (max(below) if below else bottom) + 1.5
    return round(new_top, 2), round(new_bottom, 2)


def _row_pitch(table) -> float:
    tops = [min(t["top"] for t in line) for line in table["body"]]
    if len(tops) >= 2:
        return round(statistics.median(b - a for a, b in zip(tops, tops[1:])), 2)
    header = table["header"]
    return round((max(t["bottom"] for t in header) - min(t["top"] for t in header)) * 1.8, 2)


def is_valid_target(target: str) -> bool:
    return bool(_FIELDNAME.match(target or ""))
