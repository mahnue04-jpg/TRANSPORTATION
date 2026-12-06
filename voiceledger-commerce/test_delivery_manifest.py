"""Versioned delivery manifest + local checksum verification (offline)."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from delivery_manifest import (
    DELIVERY_DOWNLOAD_CAP,
    manifest_document,
    package_manifest,
    verify_local_package,
    write_manifest_json,
)
from staging_runtime import COMMERCIAL_SALE, PACKAGE_OBJECTS


class DeliveryManifestTests(unittest.TestCase):
    def test_package_manifest_matches_published_objects(self):
        for sku, spec in PACKAGE_OBJECTS.items():
            row = package_manifest(sku)
            self.assertEqual(row["sha256"], spec["sha256"])
            self.assertEqual(row["size_bytes"], spec["size_bytes"])
            self.assertEqual(row["object_key"], spec["key"])
            self.assertEqual(row["download_cap"], DELIVERY_DOWNLOAD_CAP)
            self.assertEqual(row["commercial_sale"], COMMERCIAL_SALE)
            self.assertFalse(row["values_exposed"])
            self.assertIn(row["version"], spec["key"])

    def test_manifest_document_covers_both_skus(self):
        doc = manifest_document()
        self.assertEqual(set(doc["packages"]), set(PACKAGE_OBJECTS))
        self.assertEqual(doc["commercial_sale"], "BLOCKED")

    def test_verify_local_package_fail_closed_on_missing_and_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "voiceledger-pro-1.7.0-rc.1.zip"
            expected = PACKAGE_OBJECTS["voiceledger_pro"]
            with self.assertRaises(FileNotFoundError):
                verify_local_package(path, sku="voiceledger_pro")
            data = b"x" * expected["size_bytes"]
            path.write_bytes(data)
            with self.assertRaises(ValueError) as ctx:
                verify_local_package(path, sku="voiceledger_pro")
            self.assertIn("does not match", str(ctx.exception))
            digest = hashlib.sha256(data).hexdigest()
            self.assertNotEqual(digest, expected["sha256"])

    def test_write_manifest_json_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "delivery-manifest.json"
            write_manifest_json(out)
            text = out.read_text(encoding="utf-8")
            self.assertIn("voiceledger_pro", text)
            self.assertIn("cfss_budget_copilot", text)
            self.assertIn('"commercial_sale": "BLOCKED"', text)
            self.assertNotRegex(text, r"sk_(live|test)_")
            self.assertNotRegex(text, r"whsec_")


if __name__ == "__main__":
    unittest.main()
