"""Turn explicitly reviewed fields into a validated layout."""

from print_studio.compiler import compile_layout


def layout_from_decisions(decisions, fields, copies=None):
    blocks, tables = [], {}
    for decision in decisions:
        action, field = decision.get("decision"), decision.get("expression")
        if action == "Hide":
            continue
        if action != "Map" or not isinstance(field, str):
            raise ValueError("Choose a field or hide every detected element")
        if "." in field:
            parts = field.split(".")
            if len(parts) != 2:
                raise ValueError("Invalid child field")
            table, column = parts
            info = fields.get(table, {})
            if info.get("fieldtype") != "Table" or column not in info.get("children", {}):
                raise ValueError("Unknown child field")
            if table not in tables:
                tables[table] = {"type": "table", "field": table, "columns": []}
                blocks.append(tables[table])
            if column not in tables[table]["columns"]:
                tables[table]["columns"].append(column)
        else:
            if field not in fields or fields[field].get("fieldtype") in {
                "Table",
                "Table MultiSelect",
            }:
                raise ValueError("Unknown parent field")
            blocks.append({"type": "field", "field": field})
    layout = {"blocks": blocks}
    if copies:
        layout["copies"] = copies
    compile_layout(layout, fields)
    return layout
