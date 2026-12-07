"""Conservative label matching for selectable-text PDF references."""

import re
from difflib import SequenceMatcher

ALIASES = {
    "invoice date": "posting date",
    "invoice number": "name",
    "invoice no": "name",
    "customer name": "customer name",
    "hsn sac": "gst hsn code",
}


def normalize(value):
    return " ".join(re.findall(r"[^\W_]+", value.casefold(), re.UNICODE))


def match_label(label, fields):
    query = normalize(label)
    query = ALIASES.get(query, query)
    if not query or len(query) < 3:
        return None, "Low"
    scores = []
    for name, info in fields.items():
        if info.get("fieldtype") == "Table":
            for child_name, child in info.get("children", {}).items():
                candidates = [
                    normalize(child_name.replace("_", " ")),
                    normalize(child.get("label") or child_name),
                ]
                score = max(
                    SequenceMatcher(None, query, candidate).ratio() for candidate in candidates
                )
                scores.append((score, f"{name}.{child_name}"))
            continue
        if info.get("fieldtype") == "Table MultiSelect":
            continue
        candidates = [normalize(name.replace("_", " ")), normalize(info.get("label") or name)]
        score = max(SequenceMatcher(None, query, candidate).ratio() for candidate in candidates)
        scores.append((score, name))
    scores.sort(reverse=True)
    if not scores or scores[0][0] < 0.72:
        return None, "Low"
    score, name = scores[0]
    ambiguous = len(scores) > 1 and scores[1][0] >= score - 0.04
    return name, "High" if score >= 0.95 and not ambiguous else "Medium" if not ambiguous else "Low"


def suggest_layout(pages, fields):
    text = "\n".join(page.text for page in pages)
    if not text.strip():
        raise ValueError(
            "No selectable text found. Scanned PDFs and images need OCR, which is not available."
        )
    blocks, decisions, seen, tables = [], [], set(), {}
    for line in text.splitlines():
        # Only consider a bounded label before a colon, or a short text-only line.
        label = line.split(":", 1)[0].strip()
        if not label or len(label) > 60 or len(label.split()) > 6 or re.search(r"\d", label):
            continue
        field, confidence = match_label(label, fields)
        if field and field not in seen:
            seen.add(field)
            if "." in field:
                table, column = field.split(".", 1)
                if table not in tables:
                    tables[table] = {"type": "table", "field": table, "columns": []}
                    blocks.append(tables[table])
                tables[table]["columns"].append(column)
            else:
                blocks.append({"type": "field", "field": field})
            decisions.append(
                {
                    "detected_value": label,
                    "expression": field,
                    "confidence": confidence,
                    "decision": "Map",
                }
            )
        if len(blocks) >= 100:
            break
    if not blocks:
        raise ValueError("No matching field labels found in the reference PDF.")
    return {"blocks": blocks}, decisions
