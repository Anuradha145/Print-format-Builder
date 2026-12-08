"""Turn an analysed layout plus confirmed mappings into Jinja HTML + CSS.

The page is rebuilt with the same positions as the reference: static text,
lines, boxes and logos are placed absolutely. The items table is the only part
that flows, so the content below it moves down when there are more rows.

Static text is escaped (including ``{`` and ``}``) so nothing from the
reference file can become template code; field names are validated.
"""

from __future__ import annotations

import html

from print_studio.matching import BLANK, KEEP, MAP, is_valid_target

MULTILINE_TYPES = {"Small Text", "Text", "Long Text", "Text Editor", "Code", "HTML Editor"}
PT_TO_MM = 25.4 / 72


def esc(value: str) -> str:
    return html.escape(value or "").replace("{", "&#123;").replace("}", "&#125;")


def _n(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _font_style(text: dict | None, bold: bool | None = None) -> str:
    if not text:
        return ""
    style = f"font-size:{_n(text['size'] * 0.95)}pt;"
    if text.get("family"):
        style += f"font-family:{text['family']};"
    if text.get("bold") if bold is None else bold:
        style += "font-weight:bold;"
    if text.get("italic"):
        style += "font-style:italic;"
    if text.get("color") and text["color"] != "#000000":
        style += f"color:{text['color']};"
    return style


def _expr(target: str, row_var: str | None = None) -> str:
    """Jinja for a field. Table fields outside the table print the first row."""
    if not is_valid_target(target):
        raise ValueError(f"Invalid field: {target}")
    parts = target.split(".")
    field = parts[-1]
    if row_var:
        if field == "idx":
            return f"{{{{ {row_var}.idx }}}}"
        return f'{{{{ {row_var}.get_formatted("{field}", doc) or "" }}}}'
    if len(parts) == 2:
        table = parts[0]
        inner = "_r.idx" if field == "idx" else f'_r.get_formatted("{field}", doc) or ""'
        return (
            f'{{% if doc.get("{table}") %}}{{% set _r = doc.get("{table}")[0] %}}'
            f"{{{{ {inner} }}}}{{% endif %}}"
        )
    if field == "name":
        return "{{ doc.name }}"
    return f'{{{{ doc.get_formatted("{field}") or "" }}}}'


def _div(x0, top, style, content) -> str:
    return f'<div class="pfb-text" style="left:{_n(x0)}pt;top:{_n(top)}pt;{style}">{content}</div>'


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
        # Inside the table the HTML table draws its own borders.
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
        if shape["fill"]:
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


class _Page:
    def __init__(self, layout, mappings, catalog):
        self.layout = layout
        self.mappings = mappings
        self.catalog = catalog
        self.by_id = {t["id"]: t for t in layout["texts"]}
        self.fields = layout.get("fields") or {}
        self.values = layout.get("values") or {}
        self.owned = set()
        for item in list(self.fields.values()):
            self.owned |= set(item["value"].get("consumed") or [])
        for item in self.values.values():
            self.owned |= set(item.get("consumed") or [])

    def static(self, text, top_offset):
        return _div(text["x0"], text["top"] - top_offset, _font_style(text), esc(text["text"]))

    def value_html(self, target, box, top, font, multiline=False):
        fieldtype = self.catalog.get(target, {}).get("fieldtype", "Data")
        expr = _expr(target)
        x0, limit = box["x0"], box.get("limit_x1") or (self.layout["width"] - 12)
        width = max(limit - x0, 30)
        if multiline or fieldtype in MULTILINE_TYPES:
            return _div(x0, top, f"width:{_n(width)}pt;white-space:normal;{font}", expr)
        if box.get("align") == "right" or box.get("numeric"):
            right = self.layout["width"] - box["x1"]
            return (
                f'<div class="pfb-text" style="right:{_n(right)}pt;top:{_n(top)}pt;'
                f'text-align:right;{font}">{expr}</div>'
            )
        return _div(x0, top, f"max-width:{_n(width)}pt;white-space:normal;{font}", expr)

    def field(self, text, item, mapping, top_offset):
        value = item["value"]
        action = mapping["action"] if mapping else KEEP
        out = []
        consumed = [self.by_id[c] for c in value.get("consumed") or [] if c in self.by_id]
        inline = not consumed and value.get("text") and item["label"] != text["text"]
        if action == KEEP:
            out.append(self.static(text, top_offset))
            out += [self.static(c, top_offset) for c in consumed]
            return out
        if inline:
            out.append(_div(text["x0"], text["top"] - top_offset, _font_style(text), esc(item["label"])))
        else:
            out.append(self.static(text, top_offset))
        prefix = value.get("prefix")
        if prefix:
            source = self.by_id.get(prefix["id"], text)
            out.append(_div(prefix["x0"], prefix["top"] - top_offset, _font_style(source), ":"))
        if action == BLANK:
            return out
        source = self.by_id.get(value.get("style_id")) if value.get("style_id") else None
        font = _font_style(source) if source else _font_style(text, bold=False)
        top = value["top"] - top_offset
        if value.get("below"):
            # label and value overlap in the original: put the value under the label
            top = text["bottom"] - top_offset + 1
            value = dict(value, x0=text["x0"], align="left", numeric=False)
        out.append(self.value_html(mapping["target"], value, top, font, multiline=value.get("multiline")))
        return out

    def value(self, text, box, mapping, top_offset):
        action = mapping["action"] if mapping else KEEP
        if action == KEEP:
            consumed = [self.by_id[c] for c in box.get("consumed") or [] if c in self.by_id]
            return [self.static(text, top_offset)] + [self.static(c, top_offset) for c in consumed]
        if action == BLANK:
            return []
        return [self.value_html(mapping["target"], box, text["top"] - top_offset, _font_style(text))]

    def texts(self, section_top, section_bottom, skip):
        out = []
        for text in self.layout["texts"]:
            if text["id"] in skip or text["id"] in self.owned:
                continue
            if not (section_top <= text["top"] < section_bottom):
                continue
            mapping = self.mappings.get(text["id"])
            if text["id"] in self.fields:
                out += self.field(text, self.fields[text["id"]], mapping, section_top)
            elif text["id"] in self.values:
                out += self.value(text, self.values[text["id"]], mapping, section_top)
            else:
                out.append(self.static(text, section_top))
        return out

    def table(self):
        table = self.layout["table"]
        columns = table["columns"]
        left = columns[0]["x0"]
        total = columns[-1]["x1"] - left
        pad = max(1.0, min(6.0, (table["row_pitch"] - table["body_size"] * 1.2) / 2))
        classes = "pfb-table" + (" pfb-bordered" if table.get("bordered") else "")
        family = f'font-family:{table["body_family"]};' if table.get("body_family") else ""
        parts = [
            f'<table class="{classes}" style="margin-left:{_n(left)}pt;width:{_n(total)}pt;'
            f'font-size:{_n(table["body_size"] * 0.95)}pt;{family}">',
            "<colgroup>",
        ]
        parts += [f'<col style="width:{_n(c["x1"] - c["x0"])}pt">' for c in columns]
        parts.append("</colgroup><thead>")
        head_size = table.get("head_size") or table["body_size"]
        for header_row in table.get("header_rows") or []:
            parts.append("<tr>")
            for cell in header_row:
                column = columns[cell["col"]]
                ref = self.by_id.get(cell.get("style_id") or column.get("style_id"))
                style = _font_style(ref) if ref else f"font-size:{_n(head_size * 0.95)}pt;font-weight:bold;"
                align = cell.get("align") or column.get("head_align", column["align"])
                style += f"text-align:{align};"
                if align != "center" and cell.get("colspan", 1) == 1:
                    side = "right" if align == "right" else "left"
                    style += f"padding-{side}:{_n(column.get('head_pad', 3))}pt;"
                if table.get("header_fill"):
                    style += f"background:{table['header_fill']};"
                span = ""
                if cell.get("colspan", 1) > 1:
                    span += f' colspan="{cell["colspan"]}"'
                if cell.get("rowspan", 1) > 1:
                    span += f' rowspan="{cell["rowspan"]}"'
                parts.append(f'<th{span} style="{style}">{esc(cell["text"])}</th>')
            parts.append("</tr>")
        parts.append(f'</thead><tbody>{{% for row in doc.get("{table["field"]}") or [] %}}<tr>')
        for column in columns:
            mapping = self.mappings.get(column["id"]) or {"action": BLANK}
            content = ""
            if mapping["action"] == MAP and mapping.get("target"):
                content = _expr(mapping["target"], "row")
            side = ""
            if column["align"] != "center":
                side = f'padding-{"right" if column["align"] == "right" else "left"}:{_n(column.get("pad", 3))}pt;'
            parts.append(
                f'<td style="text-align:{column["align"]};padding-top:{_n(pad)}pt;'
                f'padding-bottom:{_n(pad)}pt;{side}">{content}</td>'
            )
        parts.append("</tr>{% endfor %}</tbody></table>")
        return "".join(parts)


def build(layout: dict, mapping_rows: list[dict], catalog: list[dict]) -> tuple[str, str]:
    """Return (html, css) for a Jinja print format."""
    catalog_map = {o["value"]: o for o in catalog}
    mappings = {}
    for row in mapping_rows:
        action = row.get("action")
        target = row.get("target_field") or ""
        if action == MAP and not target:
            action = KEEP
        if action == MAP:
            if not is_valid_target(target):
                raise ValueError(f"Invalid field: {target}")
            if target not in catalog_map:
                raise ValueError(f"Unknown field: {target}")
        mappings[row["element_id"]] = {"action": action, "target": target}

    page = _Page(layout, mappings, catalog_map)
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
                    thick = min(shape.get("width") or 0.5, 2)
                    if shape["x1"] - shape["x0"] < 2.5:
                        xs = [shape["x0"]]
                        thick = max(shape["x1"] - shape["x0"], 0.5)
                    elif shape.get("stroke"):
                        xs = [shape["x0"], shape["x1"] - thick]
                    else:
                        continue
                    for x in xs:
                        parts.append(
                            f'<div class="pfb-vline" style="left:{_n(x)}pt;border-left:{_n(thick)}pt solid {color};"></div>'
                        )
            parts.append(page.table())
            parts.append("</div>")
            continue
        top, bottom = section
        if bottom - top < 0.5:
            continue
        parts.append(f'<div class="pfb-section" style="height:{_n(bottom - top)}pt;">')
        parts += _shapes(layout, top, bottom, table)
        parts += page.texts(top, bottom, skip)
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
.pfb-vline {{ position: absolute; top: 0; bottom: 0; }}
.pfb-table {{ border-collapse: collapse; table-layout: fixed; line-height: 1.2; }}
.pfb-table th, .pfb-table td {{ padding: 2pt 3pt; vertical-align: top; overflow-wrap: anywhere; }}
.pfb-table th {{ vertical-align: middle; }}
.pfb-bordered th, .pfb-bordered td {{ border: 0.75pt solid #000; }}
.pfb-table thead {{ display: table-header-group; }}
.pfb-table tr {{ page-break-inside: avoid; }}
""".strip()
    return "\n".join(parts), css
