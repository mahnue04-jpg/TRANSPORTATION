import unittest
from app.modules.lifesaver.business_onboarding import register_fictional, advance, fictional_business_preview
from app.modules.lifesaver.business_agent_handoff import fictional_agent_handoff
from app.modules.lifesaver.enterprise_reporting import fictional_enterprise_report

class BusinessAcceptance(unittest.TestCase):
    def test_review_only(self):
        p = fictional_business_preview()
        self.assertEqual(p["stages"][-1], "OWNER_REVIEW")
        self.assertFalse(p["payment_enabled"])
        self.assertFalse(p["customer_activated"])
        self.assertFalse(p["pricing_approved"])
    def test_tenant_isolation(self):
        p = register_fictional("a", "p", "clinic", ("appointments",))
        with self.assertRaises(PermissionError):
            advance(p, "assess", organization_id="b")
    def test_no_activation(self):
        p = register_fictional("a", "p", "clinic", ("appointments",))
        with self.assertRaises(ValueError):
            advance(p, "activate", organization_id="a")
    def test_no_clinical_service(self):
        with self.assertRaises(ValueError):
            register_fictional("a", "p", "clinic", ("diagnosis",))
    def test_agent_delivery_disabled(self):
        p = fictional_agent_handoff()
        for key in ("growth", "operations", "enterprise"):
            self.assertFalse(p[key]["delivered"])
        self.assertFalse(p["external_connected"])
    def test_enterprise_contract(self):
        p = fictional_enterprise_report()
        self.assertEqual(set(p), {"product", "simulation", "release_stop", "configured_clinics", "active_subscriptions", "simulated_monthly_cents", "simulated_invoice_cents", "actual_revenue_cents", "outreach_enabled", "external_connected"})
        self.assertEqual(p["actual_revenue_cents"], 0)
        self.assertTrue(p["release_stop"])
