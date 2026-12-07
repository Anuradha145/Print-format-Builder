import unittest

from print_studio.compiler import compile_layout
from print_studio.mapping_review import layout_from_decisions
from print_studio.matching import match_label


class MappingReviewTests(unittest.TestCase):
    def setUp(self):
        self.fields = {
            "posting_date": {"label": "Posting Date", "fieldtype": "Date"},
            "items": {
                "label": "Items",
                "fieldtype": "Table",
                "children": {
                    "rate": {"label": "Rate", "fieldtype": "Currency"},
                    "qty": {"label": "Quantity", "fieldtype": "Float"},
                },
            },
        }

    def test_rate_matches_item_field(self):
        self.assertEqual(match_label("Rate", self.fields)[0], "items.rate")

    def test_child_fields_compile_into_one_repeating_table(self):
        layout = layout_from_decisions(
            [
                {"decision": "Map", "expression": "items.rate"},
                {"decision": "Map", "expression": "items.qty"},
                {"decision": "Hide", "expression": ""},
            ],
            self.fields,
        )
        html, _ = compile_layout(layout, self.fields)
        self.assertIn('for row in doc.get("items")', html)
        self.assertIn('row.get_formatted("rate")', html)
        self.assertNotIn('doc.get_formatted("rate")', html)
        self.assertEqual(layout["blocks"][0]["columns"], ["rate", "qty"])

    def test_reject_unreviewed_and_unknown_fields(self):
        for expression in ("items.fake", "missing", "items.rate.other", ""):
            with self.assertRaises(ValueError):
                layout_from_decisions([{"decision": "Map", "expression": expression}], self.fields)
