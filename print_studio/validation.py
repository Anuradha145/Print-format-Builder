"""Validate model output as data before a user can review or save it."""

from __future__ import annotations

import re

from print_studio.compiler import compile_layout

_DATA_PATTERN = re.compile(
    r"(?:\b\d{2,}\b|\b[A-Z]{5}\d{4}[A-Z]\b|\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]\b|"
    r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|[@]|https?://)",
    re.IGNORECASE,
)


def validate_layout(layout: object, fields: dict, source_text: str = "") -> list[dict]:
    """Reject unknown structures and return review warnings; never trust a model's confidence."""
    if not isinstance(layout, dict) or not {"blocks"} <= set(layout) <= {"blocks", "copies"}:
        raise ValueError("Invalid layout structure")
    blocks = layout.get("blocks")
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= 100:
        raise ValueError("Invalid number of blocks")
    allowed = {
        "label": {"type", "text"},
        "field": {"type", "field"},
        "table": {"type", "field", "columns"},
    }
    warnings = []
    source_lower = source_text.casefold()
    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or block.get("type") not in allowed:
            raise ValueError("Invalid block")
        if set(block) != allowed[block["type"]]:
            raise ValueError("Unexpected block properties")
        if block["type"] == "label":
            value = block["text"]
            if not isinstance(value, str) or not value.strip() or len(value) > 200:
                raise ValueError("Invalid static text")
            possible_data = bool(_DATA_PATTERN.search(value)) or len(value.split()) > 8
            warnings.append(
                {
                    "index": index,
                    "kind": "static",
                    "possible_data": possible_data,
                    "in_source": bool(value.casefold() in source_lower),
                }
            )
        else:
            warnings.append({"index": index, "kind": "binding", "confidence": "review"})
    compile_layout(layout, fields)
    return warnings
