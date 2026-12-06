import unittest

from print_studio.compiler import compile_layout


class CompilerTest(unittest.TestCase):
    def setUp(self):
        self.fields = {
            "customer": {"label": "Customer"},
            "items": {"fieldtype": "Table", "children": {"item_name": {"label": "Item"}}},
        }

    def test_fields_and_table_are_compiled(self):
        output, css = compile_layout(
            {
                "blocks": [
                    {"type": "field", "field": "customer"},
                    {"type": "table", "field": "items", "columns": ["item_name"]},
                ]
            },
            self.fields,
        )
        self.assertIn('doc.get_formatted("customer")', output)
        self.assertIn('row.get_formatted("item_name")', output)
        self.assertIn("table-header-group", css)

    def test_invented_or_injected_fields_are_rejected(self):
        for name in ("missing", "__class__", 'customer") }}'):
            with self.assertRaises(ValueError):
                compile_layout({"blocks": [{"type": "field", "field": name}]}, self.fields)

    def test_static_markup_is_escaped(self):
        output, _ = compile_layout(
            {"blocks": [{"type": "label", "text": "<script>alert(1)</script>"}]}, self.fields
        )
        self.assertNotIn("<script>", output)

    def test_copies_have_no_trailing_page_break(self):
        output, css = compile_layout(
            {
                "blocks": [{"type": "field", "field": "customer"}],
                "copies": ["Original", "Duplicate"],
            },
            self.fields,
        )
        self.assertIn('{% if not loop.last %}<div class="ps-page-break"></div>{% endif %}', output)
        self.assertIn("page-break-after: always", css)
        with self.assertRaises(ValueError):
            compile_layout(
                {"blocks": [{"type": "field", "field": "customer"}], "copies": ["x"] * 11},
                self.fields,
            )

    def test_non_string_table_field_is_rejected(self):
        with self.assertRaises(ValueError):
            compile_layout(
                {"blocks": [{"type": "table", "field": [], "columns": ["item_name"]}]}, self.fields
            )


if __name__ == "__main__":
    unittest.main()
