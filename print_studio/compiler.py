"""Compile a deliberately small, data-only layout representation to Jinja.

The compiler accepts only field names found in the supplied metadata. Model
output is never treated as HTML, CSS, Jinja, or a Python expression.
"""

from __future__ import annotations

import html
import json
import re

IDENTIFIER = re.compile(r"^[a-z][a-z0-9_]*$")


def escape_text(value: str) -> str:
    return html.escape(value).replace("{", "&#123;").replace("}", "&#125;")


def compile_layout(layout: dict, fields: dict) -> tuple[str, str]:
    if not isinstance(layout, dict) or not isinstance(layout.get("blocks"), list):
        raise ValueError("Invalid layout")
    blocks = layout["blocks"]
    if not 1 <= len(blocks) <= 100:
        raise ValueError("Invalid number of blocks")
    copies = layout.get("copies", [])
    if (
        not isinstance(copies, list)
        or len(copies) > 10
        or any(
            not isinstance(label, str) or not label.strip() or len(label) > 100 for label in copies
        )
    ):
        raise ValueError("Invalid copy labels")
    result = ["<!-- Print Studio layout -->"]
    if copies:
        # Escaping prevents a label from introducing Jinja delimiters or markup.
        labels = [escape_text(label) for label in copies]
        result.extend(
            [
                "{% set copies = " + json.dumps(labels, ensure_ascii=True) + " %}",
                "{% for copy in copies %}",
                '<div class="ps-copy-label">{{ copy }}</div>',
            ]
        )
    for block in blocks:
        if not isinstance(block, dict):
            raise ValueError("Invalid block")
        kind = block.get("type")
        if kind == "label":
            label = block.get("text", "")
            if not isinstance(label, str) or len(label) > 200:
                raise ValueError("Invalid label")
            result.append('<p class="ps-label">' + escape_text(label) + "</p>")
        elif kind == "field":
            name = block.get("field")
            if not isinstance(name, str) or not IDENTIFIER.fullmatch(name) or name not in fields:
                raise ValueError("Unknown field")
            label = escape_text(str(fields[name].get("label") or name))
            result.append(
                f'{{% if doc.get("{name}") %}}<p data-ps-binding="{name}"><b>{label}:</b> '
                f'{{{{ doc.get_formatted("{name}") }}}}</p>{{% endif %}}'
            )
        elif kind == "table":
            name = block.get("field")
            columns = block.get("columns")
            if (
                not isinstance(name, str)
                or not IDENTIFIER.fullmatch(name)
                or name not in fields
                or fields[name].get("fieldtype") != "Table"
            ):
                raise ValueError("Unknown table")
            child = fields[name].get("children", {})
            if not isinstance(columns, list) or not columns or len(columns) > 20:
                raise ValueError("Invalid table columns")
            if not all(
                isinstance(c, str) and IDENTIFIER.fullmatch(c) and c in child for c in columns
            ):
                raise ValueError("Unknown child field")
            result.append(f'<!-- Items table --><table data-ps-block="{name}"><thead><tr>')
            result.extend(
                "<th>" + escape_text(str(child[c].get("label") or c)) + "</th>" for c in columns
            )
            result.append(f'</tr></thead><tbody>{{% for row in doc.get("{name}") or [] %}}<tr>')
            result.extend(
                f'<td data-ps-binding="{name}.{c}">{{{{ row.get_formatted("{c}") }}}}</td>'
                for c in columns
            )
            result.append("</tr>{% endfor %}</tbody></table>")
        else:
            raise ValueError("Unknown block type")
    if copies:
        result.append('{% if not loop.last %}<div class="ps-page-break"></div>{% endif %}')
        result.append("{% endfor %}")
    css = (
        "table { width: 100%; border-collapse: collapse; } "
        "th, td { border: 1px solid #333; padding: 4px; } "
        "thead { display: table-header-group; } tr { page-break-inside: avoid; } "
        ".ps-page-break { page-break-after: always; }"
    )
    return "\n".join(result), css
