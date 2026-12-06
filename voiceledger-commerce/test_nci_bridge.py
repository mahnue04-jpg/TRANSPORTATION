"""VoiceLedger NCI bridge emits redacted NovaOperationalEvent-shaped records."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from nci_bridge import build_event, publish_commerce_event


class NciBridgeTests(unittest.TestCase):
    def test_build_event_strips_secrets_and_blocks_sale(self):
        event = build_event(
            event_type="voiceledger.entitlement_issued",
            session_id="cs_test_1",
            detail={"token": "should-not-appear", "sku": "voiceledger_pro"},
        )
        self.assertEqual(event["source"], "nova.voiceledger_commerce")
        self.assertEqual(event["operational_context"]["commercial_sale"], "BLOCKED")
        self.assertFalse(event["operational_context"]["live_payments"])
        self.assertNotIn("token", event["operational_context"]["detail"])
        self.assertEqual(event["operational_context"]["detail"]["sku"], "voiceledger_pro")

    def test_publish_persists_when_path_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nci-events.json"
            os.environ["NOVA_NCI_REPORT_PATH"] = str(path)
            try:
                first = publish_commerce_event(
                    "voiceledger.entitlement_issued",
                    session_id="cs_test_a",
                    detail={"sku": "voiceledger_pro"},
                )
                second = publish_commerce_event(
                    "voiceledger.entitlement_revoked",
                    session_id="cs_test_a",
                    detail={"reason": "refund"},
                    severity="medium",
                )
                self.assertTrue(first["persisted"])
                self.assertTrue(second["persisted"])
                rows = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(len(rows), 2)
                blob = path.read_text(encoding="utf-8")
                self.assertNotRegex(blob, r"sk_(live|test)_")
                self.assertNotIn("whsec_", blob)
            finally:
                os.environ.pop("NOVA_NCI_REPORT_PATH", None)


if __name__ == "__main__":
    unittest.main()
