"""Turn an analysed layout plus confirmed mappings into Jinja HTML + CSS.

The page is rebuilt with the same positions as the reference: static text,
lines, boxes and logos are placed absolutely. The items table is the only part
that flows, so the content below it moves down when there are more rows.

Static text is escaped (including ``{`` and ``}``) so nothing from the
reference file can become template code; field names are validated.
"""

from __future__ import annotations

import html

from print_studio.matching import BLANK, KEEP, MAP, is_valid_target, looks_numeric

MULTILINE_TYPES = {"Small Text", "Text", "Long Text", "Text Editor", "Code", "HTML Editor"}
PT_TO_MM = 25.4 / 72


def esc(value: str) -> str:
    return html.escape(value or "").replace("{", "&#123;").replace("}", "&#125;")


def _n(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _font_style(text: dict) -> str:
    style = f"font-size:{_n(text['size'] * 0.95)}pt;"
    if text.get("family"):
        style += f"font-family:{text['family']};"
    if text.get("bold"):
        style += "font-weight:bold;"
    if text.get("italic"):
        style += "font-style:italic;"
    if text.get("color") and text["color"] != "#000000":
        style += f"color:{text['color']};"
    return style


def _expr(target: str, row_var: str | None = None) -> str:
    if not is_valid_target(target):
        raise ValueError(f"Invalid field: {target}")
    field = target.split(".")[-1]
    if row_var:
        if field == "idx":
            return f"{{{{ {row_var}.idx }}}}"
        return f'{{{{ {row_var}.get_formatted("{field}", doc) or "" }}}}'
    if field == "name":
        return "{{ doc.name }}"
    return f'{{{{ doc.get_formatted("{field}") or "" }}}}'


def _box(x0, top, width, height, style) -> str:
    return (
        f'<div class="pfb-box" style="left:{_n(x0)}pt;top:{_n(top)}pt;'
        f'width:{_n(max(width, 0.1))}pt;height:{_n(max(height, 0.1))}pt;{style}"></div>'
    )


def _shapes(layout, section_top, section_bottom, table) -> list[str]:
    """Rects, lines and images that fall in one section, clipped to it."""
    out = []
    items = [("rect", r) for r in layout["rects"]] + [("line", ln) for ln in layout["lines"]]
    for kind, shape in items:
        top, bottom = shape["top"], shape["bottom"]
        if bottom < section_top or top > section_bottom:
            continue
        # Inside the table body the HTML table draws its own borders.
        if table and top >= table["top"] - 1 and bottom <= table["bottom"] + 1:
            continue
        ctop, cbottom = max(top, section_top), min(bottom, section_bottom)
        x0, width = shape["x0"], shape["x1"] - shape["x0"]
        rel_top = ctop - section_top
        if kind == "line":
            thick = shape["width"]
            if width < 2:  # vertical
                style = f"border-left:{_n(thick)}pt solid {shape['color']};"
                out.append(_box(x0 - thick / 2, rel_top, 0, cbottom - ctop, style))
            else:
                style = f"border-top:{_n(thick)}pt solid {shape['color']};"
                out.append(_box(x0, rel_top - thick / 2, width, 0, style))
            continue
        style = ""
        thin = width < 2.5 or (bottom - top) < 2.5
        if shape["fill"] and (thin or not shape["stroke"]):
            style += f"background:{shape['fill']};"
        elif shape["fill"]:
            style += f"background:{shape['fill']};"
        if shape["stroke"] and not thin:
            border = f"{_n(shape['width'])}pt solid {shape['stroke']}"
            style += f"border-left:{border};border-right:{border};"
            if top >= section_top:
                style += f"border-top:{border};"
            if bottom <= section_bottom:
                style += f"border-bottom:{border};"
        if style:
            out.append(_box(x0, rel_top, width, cbottom - ctop, style + "box-sizing:border-box;"))
    for image in layout["images"]:
        if image["top"] < section_top - 1 or image["top"] >= section_bottom:
            continue
        out.append(
            f'<img class="pfb-box" src="{image["src"]}" style="left:{_n(image["x0"])}pt;'
            f'top:{_n(image["top"] - section_top)}pt;width:{_n(image["x1"] - image["x0"])}pt;'
            f'height:{_n(image["bottom"] - image["top"])}pt;">'
        )
    return out


def _texts(layout, section_top, section_bottom, skip_ids, mappings, catalog) -> list[str]:
    out = []
    width = layout["width"]
    fields = layout.get("fields") or {}
    consumed = {f["value"].get("consumed") for f in fields.values() if f.get("value")}
    for text in layout["texts"]:
        if text["id"] in skip_ids or text["id"] in consumed:
            continue
        if not (section_top <= text["top"] < section_bottom):
            continue
        top = text["top"] - section_top
        font = _font_style(text)
        field = fields.get(text["id"])
        mapping = mappings.get(text["id"])
        if not field or not mapping or mapping["action"] == KEEP:
            # plain static text (including unmapped label/value pairs)
            out.append(
                f'<div class="pfb-text" style="left:{_n(text["x0"])}pt;top:{_n(top)}pt;{font}">'
                f'{esc(text["text"])}</div>'
            )
            if field and field.get("value") and field["value"].get("consumed"):
                value = field["value"]
                out.append(
                    f'<div class="pfb-text" style="left:{_n(value["x0"])}pt;top:{_n(top)}pt;{font}">'
                    f'{esc(value["text"])}</div>'
                )
            continue

        label = field["label"]
        out.append(
            f'<div class="pfb-text" style="left:{_n(text["x0"])}pt;top:{_n(top)}pt;{font}">'
            f"{esc(label)}</div>"
        )
        if mapping["action"] == BLANK:
            continue
        value = field.get("value") or {
            "text": "",
            "x0": field["label_x1"] + 4,
            "x1": field["label_x1"] + 120,
        }
        value_font = font.replace("font-weight:bold;", "") if field.get("value") else font
        if field.get("value") and field["value"].get("consumed"):
            source = next((t for t in layout["texts"] if t["id"] == field["value"]["consumed"]), None)
            if source:
                value_font = _font_style(source)
        target = mapping["target"]
        fieldtype = catalog.get(target, {}).get("fieldtype", "Data")
        expr = _expr(target)
        if fieldtype in MULTILINE_TYPES:
            available = max(80, width - value["x0"] - 20)
            out.append(
                f'<div class="pfb-text pfb-wrap" style="left:{_n(value["x0"])}pt;top:{_n(top)}pt;'
                f'width:{_n(available)}pt;{value_font}">{expr}</div>'
            )
        elif looks_numeric(value["text"]):
            out.append(
                f'<div class="pfb-text" style="right:{_n(width - value["x1"])}pt;top:{_n(top)}pt;'
                f'text-align:right;{value_font}">{expr}</div>'
            )
        else:
            out.append(
                f'<div class="pfb-text" style="left:{_n(value["x0"])}pt;top:{_n(top)}pt;{value_font}">'
                f"{expr}</div>"
            )
    return out


def _side_pad(align, pad) -> str:
    if pad is None or align == "center":
        return ""
    side = "right" if align == "right" else "left"
    return f"padding-{side}:{_n(pad)}pt;"


def _table_html(layout, mappings, texts_by_id) -> str:
    table = layout["table"]
    columns = table["columns"]
    left = columns[0]["x0"]
    total = columns[-1]["x1"] - left
    header_fill = None
    header_bottom = max(texts_by_id[i]["bottom"] for i in table["header_ids"])
    for rect in layout["rects"]:
        if (
            rect["fill"]
            and rect["fill"] != "#ffffff"
            and rect["top"] <= table["top"] + 4
            and rect["bottom"] >= header_bottom - 2
            and rect["bottom"] - rect["top"] < (header_bottom - table["top"]) * 3
        ):
            header_fill = rect["fill"]
    has_borders = any(
        table["top"] - 1 <= s["top"] and s["bottom"] <= table["bottom"] + 1
        for s in layout["lines"] + [r for r in layout["rects"] if r["stroke"] or r["fill"]]
    )
    pad = max(1.0, min(6.0, (table["row_pitch"] - table["body_size"] * 1.2) / 2))
    classes = "pfb-table" + (" pfb-bordered" if has_borders else "")
    parts = [
        f'<table class="{classes}" style="margin-left:{_n(left)}pt;width:{_n(total)}pt;'
        f'font-size:{_n(table["body_size"] * 0.95)}pt;'
        + (f'font-family:{table["body_family"]};' if table.get("body_family") else "")
        + '">',
        "<colgroup>",
    ]
    parts += [f'<col style="width:{_n(c["x1"] - c["x0"])}pt">' for c in columns]
    parts.append("</colgroup><thead><tr>")
    for column in columns:
        head = texts_by_id[column["id"]]
        align = column.get("head_align", column["align"])
        style = _font_style(head) + f"text-align:{align};" + _side_pad(align, column.get("head_pad"))
        if header_fill:
            style += f"background:{header_fill};"
        parts.append(f'<th style="{style}">{esc(head["text"])}</th>')
    parts.append(f'</tr></thead><tbody>{{% for row in doc.get("{table["field"]}") or [] %}}<tr>')
    for column in columns:
        mapping = mappings.get(column["id"]) or {"action": BLANK}
        content = ""
        if mapping["action"] == MAP and mapping.get("target"):
            content = _expr(mapping["target"], "row")
        parts.append(
            f'<td style="text-align:{column["align"]};padding-top:{_n(pad)}pt;'
            f'padding-bottom:{_n(pad)}pt;{_side_pad(column["align"], column.get("pad"))}">{content}</td>'
        )
    parts.append("</tr>{% endfor %}</tbody></table>")
    return "".join(parts)


def build(layout: dict, mapping_rows: list[dict], catalog: list[dict]) -> tuple[str, str]:
    """Return (html, css) for a Jinja print format."""
    mappings = {}
    for row in mapping_rows:
        action = row.get("action")
        target = row.get("target_field") or ""
        if action == MAP and not target:
            action = KEEP
        if action == MAP and not is_valid_target(target):
            raise ValueError(f"Invalid field: {target}")
        mappings[row["element_id"]] = {"action": action, "target": target}
    catalog_map = {o["value"]: o for o in catalog}
    for value in mappings.values():
        if value["action"] == MAP and value["target"] not in catalog_map:
            raise ValueError(f"Unknown field: {value['target']}")

    texts_by_id = {t["id"]: t for t in layout["texts"]}
    width, height = layout["width"], layout["height"]
    table = layout.get("table")
    skip = set()
    if table:
        skip = set(table["header_ids"]) | set(table["body_ids"])
        sections = [(0.0, table["top"]), "table", (table["bottom"], height)]
    else:
        sections = [(0.0, height)]

    parts = ['<div class="pfb-page">']
    for section in sections:
        if section == "table":
            parts.append('<div class="pfb-flow">')
            # vertical frame lines that run through the table keep going with it
            for shape in layout["lines"] + layout["rects"]:
                if shape["top"] < table["top"] - 1 and shape["bottom"] > table["bottom"] + 1:
                    color = shape.get("color") or shape.get("stroke") or shape.get("fill")
                    if not color:
                        continue
                    thick = shape["width"] if shape.get("width") else 0.5
                    xs = [shape["x0"]] if shape["x1"] - shape["x0"] < 2.5 else [shape["x0"], shape["x1"] - thick]
                    for x in xs:
                        parts.append(
                            f'<div class="pfb-vline" style="left:{_n(x)}pt;border-left:{_n(thick)}pt solid {color};"></div>'
                        )
            parts.append(_table_html(layout, mappings, texts_by_id))
            parts.append("</div>")
            continue
        top, bottom = section
        if bottom - top < 0.5:
            continue
        parts.append(f'<div class="pfb-section" style="height:{_n(bottom - top)}pt;">')
        parts += _shapes(layout, top, bottom, table)
        parts += _texts(layout, top, bottom, skip, mappings, catalog_map)
        parts.append("</div>")
    parts.append("</div>")

    css = f"""
.print-format {{
  margin-top: 0mm; margin-bottom: 0mm; margin-left: 0mm; margin-right: 0mm;
  page-width: {_n(width * PT_TO_MM)}mm; page-height: {_n(height * PT_TO_MM)}mm;
  padding: 0 !important; width: {_n(width)}pt !important; max-width: none !important;
  font-family: Helvetica, Arial, sans-serif; color: #000;
}}
.pfb-page {{ width: {_n(width)}pt; position: relative; }}
.pfb-section, .pfb-flow {{ position: relative; width: {_n(width)}pt; overflow: hidden; }}
.pfb-box {{ position: absolute; }}
.pfb-text {{ position: absolute; white-space: nowrap; line-height: 1.15; }}
.pfb-wrap {{ white-space: normal; }}
.pfb-vline {{ position: absolute; top: 0; bottom: 0; }}
.pfb-table {{ border-collapse: collapse; table-layout: fixed; line-height: 1.2; }}
.pfb-table th, .pfb-table td {{ padding: 2pt 3pt; vertical-align: top; overflow-wrap: anywhere; }}
.pfb-bordered th, .pfb-bordered td {{ border: 0.5pt solid #000; }}
.pfb-table thead {{ display: table-header-group; }}
.pfb-table tr {{ page-break-inside: avoid; }}
""".strip()
    return "\n".join(parts), css
