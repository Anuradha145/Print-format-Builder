import unittest
from types import SimpleNamespace

from print_studio.matching import match_label, suggest_layout


class MatchingTests(unittest.TestCase):
    def setUp(self):
        self.fields = {
            "customer_name": {"label": "Customer Name", "fieldtype": "Data"},
            "posting_date": {"label": "Posting Date", "fieldtype": "Date"},
            "items": {"label": "Items", "fieldtype": "Table"},
        }

    def test_alias_and_fuzzy_match(self):
        self.assertEqual(match_label("Invoice Date", self.fields), ("posting_date", "High"))
        self.assertEqual(match_label("Customer Nme", self.fields)[0], "customer_name")
        self.assertIsNone(match_label("unrelated heading", self.fields)[0])

    def test_sample_values_are_not_copied(self):
        pages = [SimpleNamespace(text="Customer Name: Alice Example\nInvoice Date: 01/02/2026")]
        layout, decisions = suggest_layout(pages, self.fields)
        self.assertEqual([b["field"] for b in layout["blocks"]], ["customer_name", "posting_date"])
        self.assertNotIn("Alice", str(layout))
        self.assertEqual(len(decisions), 2)

    def test_image_requires_ocr(self):
        with self.assertRaisesRegex(ValueError, "OCR"):
            suggest_layout([SimpleNamespace(text="")], self.fields)
