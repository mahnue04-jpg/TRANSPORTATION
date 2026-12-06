"""Offline commercial-release preparation verifier for VoiceLedger.

Runs credential isolation probe, delivery manifest emit, and evaluation
package build. Never prints secret values. Never claims hosted success.
Commercial sale remains BLOCKED.

Unit/integration tests stay in ``test_*.py`` (run separately via unittest).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from delivery_manifest import write_manifest_json
from isolation_probe import run_probe
from staging_runtime import COMMERCIAL_SALE

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent


def _build_evaluation_package() -> dict:
    builder = REPO / "scripts" / "build_voiceledger_evaluation_package.py"
    if not builder.is_file():
        return {"ok": False, "error": "builder_missing"}
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "voiceledger-pro-eval.zip"
        proc = subprocess.run(
            [sys.executable, str(builder), "--output", str(out)],
            cwd=str(REPO),
            capture_output=True,
            text=True,
            check=False,
        )
        return {
            "ok": proc.returncode == 0 and out.is_file(),
            "bytes": out.stat().st_size if out.is_file() else 0,
            "returncode": proc.returncode,
            "stderr_tail": (proc.stderr or "")[-400:],
        }


def verify_release_prep() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        manifest_path = Path(tmp) / "delivery-manifest.json"
        write_manifest_json(manifest_path)
        text = manifest_path.read_text(encoding="utf-8")
        manifest_ok = (
            manifest_path.is_file()
            and "voiceledger_pro" in text
            and "BLOCKED" in text
            and "sk_live_" not in text
            and "whsec_" not in text
        )

    probe = run_probe()
    package = _build_evaluation_package()

    report = {
        "commercial_sale": COMMERCIAL_SALE,
        "values_exposed": False,
        "isolation_probe_ok": bool(probe.get("ok")),
        "manifest_ok": manifest_ok,
        "evaluation_package_ok": bool(package.get("ok")),
        "evaluation_package_bytes": package.get("bytes"),
        "hosted_claimed": False,
        "ok": bool(
            probe.get("ok")
            and manifest_ok
            and package.get("ok")
            and COMMERCIAL_SALE == "BLOCKED"
        ),
    }
    return report


def main(argv: list[str] | None = None) -> int:
    del argv
    report = verify_release_prep()
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
