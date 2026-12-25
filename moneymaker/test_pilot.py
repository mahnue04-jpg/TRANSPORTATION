import unittest
from decimal import Decimal
from moneymaker.decision_engine import Opportunity, qualify
from moneymaker.website_inspection import inspect_html

class PilotTests(unittest.TestCase):
    def test_qualification(self):
        o = Opportunity("sample", 2900, 0, Decimal(".5"), Decimal("9"), True, True)
        result = qualify(o)
        self.assertEqual(result["status"], "qualified_for_offer_review")
        self.assertEqual(result["collected_revenue_cents"], 0)
    def test_cost_gate(self):
        o = Opportunity("sample", 2900, 1, Decimal(".5"), Decimal("9"), True, True)
        self.assertEqual(qualify(o)["status"], "hold")
    def test_unverified_gate(self):
        o = Opportunity("sample", 2900, 0, Decimal(".5"), Decimal("9"))
        self.assertEqual(qualify(o)["status"], "hold")
    def test_html(self):
        r = inspect_html("https://example.com/", '<img src="a.png"><a href="/contact">Contact</a>')
        self.assertIn("Missing title element", r["findings"])
        self.assertIn("1 images missing alt attributes", r["findings"])
        self.assertEqual(r["links_for_review"], ["https://example.com/contact"])
        self.assertFalse(r["broken_links_verified"])
    def test_invalid_url(self):
        with self.assertRaises(ValueError):
            inspect_html("file:///etc/passwd", "")

if __name__ == "__main__":
    unittest.main()
