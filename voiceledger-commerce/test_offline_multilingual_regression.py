"""Offline package + multilingual speech catalog regression (no network)."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "voiceledger-preview"
BUILD = ROOT / "scripts" / "build_voiceledger_evaluation_package.py"

# Fifteen catalog languages in the preview speech selector (includes English).
EXPECTED_LANGS = frozenset(
    {
        "en-US",
        "so-SO",
        "ar-SA",
        "fr-FR",
        "es-ES",
        "de-DE",
        "el-GR",
        "hi-IN",
        "it-IT",
        "ja-JP",
        "ko-KR",
        "pt-BR",
        "ru-RU",
        "tr-TR",
        "zh-CN",
    }
)


class OfflineMultilingualRegressionTests(unittest.TestCase):
    def test_preview_speech_language_catalog(self):
        html = (PREVIEW / "index.html").read_text(encoding="utf-8")
        options = set(re.findall(r'<option value="([a-z]{2}-[A-Z]{2})"', html))
        self.assertEqual(options, EXPECTED_LANGS, msg=f"delta={options ^ EXPECTED_LANGS}")
        # Non-English transcripts must not auto-parse amounts without typed confirmation.
        self.assertIn("Other-language transcripts are not parsed into amounts", html)
        self.assertIn("type and confirm the amount", html)
        self.assertIn('value="en-US"', html)
        self.assertEqual(len(EXPECTED_LANGS), 15)

    def test_offline_evaluation_package_builds_and_checksums(self):
        self.assertTrue(BUILD.is_file())
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "voiceledger-pro-eval.zip"
            proc = subprocess.run(
                ["python3", str(BUILD), "--output", str(out)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
            self.assertTrue(out.is_file())
            with zipfile.ZipFile(out) as zf:
                names = set(zf.namelist())
                prefix = "VoiceLedger-Evaluation/"
                for required in (
                    "index.html",
                    "manifest.webmanifest",
                    "service-worker.js",
                    "VERSION.json",
                    "MANIFEST.json",
                    "CUSTOMER-MANUAL.md",
                    "README.txt",
                ):
                    self.assertIn(prefix + required, names)
                manifest = json.loads(zf.read(prefix + "MANIFEST.json"))
                self.assertEqual(manifest["status"], "internal-evaluation-only")
                for name, digest in manifest["files"].items():
                    data = zf.read(prefix + name)
                    self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
                version = json.loads(zf.read(prefix + "VERSION.json"))
                self.assertEqual(version["version"], "1.7.0-rc.1")
                self.assertFalse(version.get("salesEnabled", True))
                readme = zf.read(prefix + "README.txt").decode("utf-8")
                self.assertIn("Sales are not enabled", readme)
                self.assertIn("14 catalog languages", readme)


if __name__ == "__main__":
    unittest.main()
