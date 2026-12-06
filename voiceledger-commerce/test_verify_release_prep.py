"""Offline release-prep verifier must pass with commercial sale BLOCKED."""
from __future__ import annotations

import unittest

from verify_release_prep import verify_release_prep


class VerifyReleasePrepTests(unittest.TestCase):
    def test_verify_release_prep_ok_offline(self):
        report = verify_release_prep()
        self.assertEqual(report["commercial_sale"], "BLOCKED")
        self.assertFalse(report["values_exposed"])
        self.assertFalse(report["hosted_claimed"])
        self.assertTrue(report["isolation_probe_ok"], msg=report)
        self.assertTrue(report["manifest_ok"], msg=report)
        self.assertTrue(report["evaluation_package_ok"], msg=report)
        self.assertTrue(report["ok"], msg=report)


if __name__ == "__main__":
    unittest.main()
