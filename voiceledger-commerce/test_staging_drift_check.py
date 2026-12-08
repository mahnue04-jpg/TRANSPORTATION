"""Staging drift checker against local preview (RC markers)."""
from __future__ import annotations

import unittest
from pathlib import Path

from staging_drift_check import EXPECTED_VERSION, check_html, load_html

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "voiceledger-preview" / "index.html"


class StagingDriftCheckTests(unittest.TestCase):
    def test_repo_preview_matches_rc(self):
        html = load_html(str(PREVIEW))
        report = check_html(html, source=str(PREVIEW))
        self.assertTrue(report["ok"], msg=report)
        self.assertEqual(report["expected_version"], EXPECTED_VERSION)
        self.assertGreaterEqual(report["language_option_count"], 15)
        self.assertFalse(report["stale_v1_6_markers"])

    def test_stale_v16_html_fails(self):
        html = "<html>VoiceLedger Pro v1.6 SpeechRecognition localStorage</html>"
        report = check_html(html, source="synthetic")
        self.assertFalse(report["ok"])
        self.assertTrue(report["stale_v1_6_markers"])


if __name__ == "__main__":
    unittest.main()
