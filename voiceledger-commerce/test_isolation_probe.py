"""Offline isolation probe: reserved buckets denied, payloads stay redacted."""
from __future__ import annotations

import json
import unittest
from io import StringIO
from unittest import mock

import isolation_probe


class IsolationProbeTests(unittest.TestCase):
    def test_probe_denies_reserved_buckets_without_secrets(self):
        result = isolation_probe.run_probe()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["commercial_sale"], "BLOCKED")
        self.assertFalse(result["values_exposed"])
        self.assertTrue(result["allowed_bucket_accepted"])
        self.assertIn("amicor-prod", result["reserved_buckets_denied"])
        self.assertIn("amicor-nova-operations-prod", result["reserved_buckets_denied"])
        payload = json.dumps(result)
        self.assertNotIn("sk_test_", payload)
        self.assertNotIn("sk_live_", payload)
        self.assertNotIn("whsec_", payload)

    def test_cli_exits_zero(self):
        with mock.patch("sys.stdout", new=StringIO()) as out:
            code = isolation_probe.main([])
        self.assertEqual(code, 0)
        body = json.loads(out.getvalue())
        self.assertTrue(body["ok"])


if __name__ == "__main__":
    unittest.main()
