import unittest
from dataclasses import replace
from datetime import datetime, timezone
from app.modules.lifesaver.unified_preview import fictional_preview
from app.modules.lifesaver.connected_health.lab_exchange import LabOrder, LabResult, validate_synthetic_result
from app.modules.lifesaver.telehealth_workflow import Consultation, advance
from app.modules.lifesaver.receptionist_scheduling import Slot, synthetic_booking_request

class UnifiedAcceptance(unittest.TestCase):
    def test_composition(self):
        p = fictional_preview()
        self.assertTrue(p["release_stop"])
        self.assertTrue(p["laboratory"]["matched"])
        self.assertEqual(p["review"]["state"], "FOLLOWUP_REQUESTED")
        self.assertFalse(p["booking"]["appointment_confirmed"])
        self.assertEqual(p["consultation"]["state"], "FOLLOWUP_REQUESTED")
        self.assertFalse(p["consultation"]["video_connected"])
        self.assertEqual(p["recovery"]["task_counts"]["PENDING"], 1)
        self.assertFalse(p["enterprise_preview"]["external_connected"])
        self.assertEqual(p["enterprise_preview"]["actual_revenue_cents"], 0)

    def test_cross_tenant_lab(self):
        order = LabOrder("a","p","o","s","l")
        result = LabResult("b","p","o","s","l","r",1,"final")
        with self.assertRaises(ValueError):
            validate_synthetic_result(order,result)

    def test_missing_consent(self):
        with self.assertRaises(PermissionError):
            advance(Consultation("a","p","v"),"simulate_booking",
                    organization_id="a",profile_id="p",appointment_id="v")

    def test_duplicate_slot(self):
        slot = Slot("a","s","2030-01-02T00:00:00Z",True)
        with self.assertRaises(ValueError):
            synthetic_booking_request([slot,slot],"a","s",now=datetime(2030,1,1,tzinfo=timezone.utc))
