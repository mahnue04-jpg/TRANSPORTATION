"""Compare a hosted/local VoiceLedger preview against the release-candidate markers.

Does not claim hosted success. Exit 0 only when expected RC markers are present.
Commercial sale remains BLOCKED.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

from delivery_manifest import package_manifest
from staging_runtime import COMMERCIAL_SALE

EXPECTED_VERSION = package_manifest("voiceledger_pro")["version"]  # e.g. 1.7.0-rc.1
REQUIRED_SUBSTRINGS = (
    f"VoiceLedger Pro {EXPECTED_VERSION}",
    "SpeechRecognition",
    "localStorage",
    "Other-language transcripts are not parsed into amounts",
)
LANG_RE = re.compile(r'<option value="([a-z]{2}-[A-Z]{2})"')
EXPECTED_LANG_COUNT = 15


def load_html(source: str) -> str:
    if source.startswith("http://") or source.startswith("https://"):
        req = urllib.request.Request(source, headers={"User-Agent": "amicor-vl-drift-check/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 — explicit owner/staging URLs only
            return resp.read().decode("utf-8", errors="replace")
    return Path(source).read_text(encoding="utf-8")


def check_html(html: str, *, source: str) -> dict:
    missing = [s for s in REQUIRED_SUBSTRINGS if s not in html]
    langs = sorted(set(LANG_RE.findall(html)))
    stale_16 = "VoiceLedger Pro v1.6" in html or "local build v1.6" in html
    result = {
        "ok": not missing and len(langs) >= EXPECTED_LANG_COUNT and not stale_16,
        "source": source,
        "expected_version": EXPECTED_VERSION,
        "commercial_sale": COMMERCIAL_SALE,
        "missing_markers": missing,
        "language_option_count": len(langs),
        "languages": langs,
        "stale_v1_6_markers": stale_16,
        "hosted_claimed": False,
        "values_exposed": False,
    }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source",
        help="Local HTML path or https URL (e.g. staging preview)",
    )
    args = parser.parse_args(argv)
    try:
        html = load_html(args.source)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": type(exc).__name__, "detail": str(exc)[:200], "hosted_claimed": False}, indent=2))
        return 1
    report = check_html(html, source=args.source)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
