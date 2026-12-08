"""Tests for hosted purchase preflight (never enables checkout)."""
from __future__ import annotations

import json
import unittest
from unittest import mock

from delivery_manifest import package_manifest
from hosted_purchase_preflight import (
    APPROVED_TIP_SHA,
    main,
    owner_binding_checklist,
    purchase_runbook_closed,
    run_preflight,
)


class HostedPurchasePreflightTests(unittest.TestCase):
    def test_owner_checklist_has_no_secret_values(self):
        blob = json.dumps(owner_binding_checklist())
        # Prefix names may appear in allow/deny guidance; raw secret material must not.
        self.assertNotRegex(blob, r"sk_live_[A-Za-z0-9]{8,}")
        self.assertNotRegex(blob, r"rk_live_[A-Za-z0-9]{8,}")
        self.assertNotRegex(blob, r"whsec_[A-Za-z0-9]{8,}")
        self.assertNotRegex(blob, r"sk_test_[A-Za-z0-9]{8,}")
        self.assertNotRegex(blob, r"rk_test_[A-Za-z0-9]{8,}")
        self.assertIn("prefer_prefix", blob)
        self.assertIn("srv-dcbo2ak9v7es73c0bcfg", blob)
        self.assertIn("eafd86a8-3200-4b7d-b740-a0af4217c24e", blob)
        self.assertIn("Account-wide D1 write token", blob)

    def test_runbook_preserves_approved_checksum(self):
        expected = package_manifest("voiceledger_pro")
        runbook = purchase_runbook_closed()
        self.assertEqual(runbook["approved_package"]["sha256"], expected["sha256"])
        self.assertEqual(runbook["approved_package"]["size_bytes"], expected["size_bytes"])
        self.assertEqual(runbook["status"], "prepared_checkout_closed")

    def test_enable_flag_refused(self):
        code = main(["--enable-test-checkout"])
        self.assertEqual(code, 3)

    def test_preflight_pass_when_closed_and_delivery_ready(self):
        health = {
            "mode": "test_only",
            "checkout_enabled": False,
            "production_checkout": False,
            "commercial_sale": "BLOCKED",
            "cloud_delivery": "ready",
            "cloud_delivery_binding_ok": True,
            "cloud_delivery_variables_present": 7,
            "cloud_delivery_variables_required": 7,
            "values_exposed": False,
            "email_delivery": "manual_test_outbox_only",
        }

        def fake_get(url, timeout=25.0):
            self.assertTrue(url.endswith("/health"))
            return 200, health, json.dumps(health)

        def fake_post(url, payload, timeout=25.0):
            self.assertIn(payload["customer_use"], ("personal", "business"))
            return 503, '{"detail":"Digital checkout is disabled."}'

        with mock.patch("hosted_purchase_preflight._get_json", side_effect=fake_get), mock.patch(
            "hosted_purchase_preflight._post_json", side_effect=fake_post
        ):
            report = run_preflight("https://example.test")
        self.assertTrue(report["ok"])
        self.assertFalse(report["checkout_enable_requested"])
        self.assertEqual(report["deploy_verification"]["tip_sha_expected"], APPROVED_TIP_SHA)
        self.assertFalse(report["approved_zip_identity"]["remote_sha_verified_this_run"])

    def test_preflight_fails_if_checkout_open(self):
        health = {
            "checkout_enabled": True,
            "production_checkout": False,
            "commercial_sale": "BLOCKED",
            "cloud_delivery": "ready",
            "cloud_delivery_binding_ok": True,
            "cloud_delivery_variables_present": 7,
            "cloud_delivery_variables_required": 7,
            "values_exposed": False,
        }
        with mock.patch(
            "hosted_purchase_preflight._get_json",
            return_value=(200, health, "{}"),
        ), mock.patch(
            "hosted_purchase_preflight._post_json",
            return_value=(200, '{"session_id":"cs_test_x"}'),
        ):
            report = run_preflight("https://example.test")
        self.assertFalse(report["ok"])
        self.assertIn("checkout_enabled_true", report["errors"])
        self.assertIn("personal_checkout_unexpectedly_open", report["errors"])


if __name__ == "__main__":
    unittest.main()
