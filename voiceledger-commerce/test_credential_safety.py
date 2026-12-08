"""Credential binding and redaction tests. Never use live secrets."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import api
from credential_safety import (
    assert_safe_payload,
    contains_secret_material,
    credential_inventory,
    fingerprint,
    redact_text,
    scan_paths_for_secrets,
    verify_binding,
)
from staging_delivery import DeliveryError
from test_hosted_delivery import cloud_env


class CredentialSafetyTests(unittest.TestCase):
    def test_inventory_never_exposes_secret_values(self):
        env = cloud_env()
        with patch.dict(os.environ, env, clear=False):
            inventory = credential_inventory()
            payload = json.dumps(inventory)
            self.assertFalse(inventory["values_exposed"])
            self.assertEqual(inventory["commercial_sale"], "BLOCKED")
            self.assertEqual(inventory["cloud_delivery"], "ready")
            self.assertNotIn(env["SOFTWARE_DELIVERY_R2_ACCESS_KEY_ID"], payload)
            self.assertNotIn(env["SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY"], payload)
            self.assertNotIn(env["SOFTWARE_DELIVERY_D1_API_TOKEN"], payload)
            for item in inventory["variables"]:
                self.assertTrue(item["present"])
                self.assertIsNotNone(item["fingerprint"])
                self.assertEqual(len(item["fingerprint"]), 12)
            assert_safe_payload(inventory)
            result = verify_binding(probe_network=False)
            self.assertTrue(result["ok"])
            assert_safe_payload(result)

    def test_redaction_and_collision_detection(self):
        env = cloud_env()
        env["SOFTWARE_DELIVERY_D1_API_TOKEN"] = env["SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY"]
        with patch.dict(os.environ, env, clear=False):
            inventory = credential_inventory()
            self.assertIn("SOFTWARE_DELIVERY_D1_API_TOKEN", inventory["secret_collisions"])
            result = verify_binding(probe_network=False)
            self.assertFalse(result["ok"])
            blob = (
                "leak sk_test_abcdefghijklmnopqrstuvwxyz "
                "and rk_test_abcdefghijklmnopqrstuvwxyz "
                + env["SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY"]
            )
            cleaned = redact_text(blob)
            self.assertNotIn("sk_test_", cleaned)
            self.assertNotIn("rk_test_", cleaned)
            self.assertNotIn(env["SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY"], cleaned)
            self.assertTrue(contains_secret_material(blob))
            self.assertFalse(contains_secret_material(cleaned))

    def test_health_endpoint_stays_secret_free(self):
        env = cloud_env()
        env["VL_CHECKOUT_MODE"] = "disabled"
        with patch.dict(os.environ, env, clear=False):
            client = TestClient(api.app)
            response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        text = json.dumps(body)
        self.assertEqual(body["commercial_sale"], "BLOCKED")
        self.assertFalse(body["checkout_enabled"])
        self.assertFalse(body["values_exposed"])
        self.assertEqual(body["cloud_delivery"], "ready")
        self.assertTrue(body["cloud_delivery_binding_ok"])
        self.assertEqual(body["cloud_delivery_variables_present"], 7)
        self.assertNotIn(env["SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY"], text)
        self.assertNotIn(env["SOFTWARE_DELIVERY_D1_API_TOKEN"], text)
        assert_safe_payload(body)

    def test_repo_scan_flags_only_when_secret_material_is_present(self):
        with tempfile.TemporaryDirectory() as folder:
            clean = Path(folder) / "clean.txt"
            dirty = Path(folder) / "dirty.txt"
            clean.write_text("VoiceLedger commercial sale BLOCKED\n", encoding="utf-8")
            dirty.write_text("export VL_STRIPE_TEST_SECRET=sk_test_should_never_commit\n", encoding="utf-8")
            findings = scan_paths_for_secrets([str(clean), str(dirty)])
            self.assertEqual(findings, [{"path": str(dirty), "code": "possible_secret_material"}])
            name_only = Path(folder) / "names_only.txt"
            name_only.write_text("SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY must be set\n", encoding="utf-8")
            self.assertEqual(scan_paths_for_secrets([str(name_only)]), [])
            self.assertEqual(fingerprint("abc"), fingerprint("abc"))
            self.assertNotEqual(fingerprint("abc"), fingerprint("abcd"))
            with self.assertRaises(DeliveryError):
                assert_safe_payload({"token": "sk_test_should_never_commit"})


if __name__ == "__main__":
    unittest.main()
