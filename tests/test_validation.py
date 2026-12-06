import unittest

from print_studio.validation import validate_layout


class LayoutValidationTests(unittest.TestCase):
    def setUp(self):
        self.fields = {"customer": {"label": "Customer"}}

    def test_data_like_static_text_is_flagged_for_review(self):
        warnings = validate_layout(
            {"blocks": [{"type": "label", "text": "Invoice 2026-12-06"}]}, self.fields
        )
        self.assertTrue(warnings[0]["possible_data"])

    def test_unknown_structure_is_rejected(self):
        for layout in (
            {"blocks": [], "html": "<script>"},
            {"blocks": [{"type": "field", "field": "customer", "html": "evil"}]},
        ):
            with self.assertRaises(ValueError):
                validate_layout(layout, self.fields)

    def test_invalid_field_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_layout({"blocks": [{"type": "field", "field": "not_real"}]}, self.fields)


if __name__ == "__main__":
    unittest.main()
