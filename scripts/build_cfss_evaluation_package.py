#!/usr/bin/env python3
"""Build an offline CFSS fictional-data evaluation ZIP, never a paid release."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "website" / "cfss-copilot"
FILES = ("index.html", "app.js", "planning.js", "style.css", "VERSION.json", "EVALUATION-GUIDE.md", "PROFESSIONAL-REVIEW-PACKET.md", "CUSTOMER-GUIDE-DRAFT.md", "LICENSE-AND-PRIVACY-DRAFT.md")
NOTICE = """AMICOR Nova CFSS Budget Co-Pilot 1.4.0-rc.1 — fictional-data release candidate

Sales are disabled. DHS approval is not claimed. Professional program review is still pending.
AMICOR is not an FMS provider. Use fictional numbers only.

Extract all files to a private folder. Open index.html in a supported browser.
If local browser security prevents scripts from running, use a local HTTP server
bound to 127.0.0.1 only. No internet or public hosting is necessary for calculations.
External reference and feedback links require a network if deliberately opened.
Use fictional numbers only. Do not enter real participant, medical, or FMS records.
Not DHS/FMS approved; not an authorization, payroll or official accounting system.
See EVALUATION-GUIDE.md, PROFESSIONAL-REVIEW-PACKET.md and CUSTOMER-GUIDE-DRAFT.md.
Do not sell, distribute to customers, or enable payments before owner approval and
independent program validation. This package is an internal evaluation artifact.
"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = {name: (SOURCE / name).read_bytes() for name in FILES}
    payload["README.txt"] = NOTICE.encode("utf-8")
    version = json.loads(payload["VERSION.json"].decode("utf-8"))
    expected_version = {
        "version": "1.4.0-rc.1",
        "salesEnabled": False,
        "fictionalDataOnly": True,
        "dhsApproved": False,
    }
    for key, expected in expected_version.items():
        if version.get(key) != expected:
            raise SystemExit("VERSION.json field mismatch: " + key)
    html = payload["index.html"].decode("utf-8")
    if "connect-src 'none'" not in html or "fictional" not in html.lower():
        raise SystemExit("Missing evaluation privacy/scope safeguards")
    if "1.4.0-rc.1" not in html or "https://getamicor.com/contact" not in html:
        raise SystemExit("Missing release-candidate version or support link")
    if b"./planning.js" not in payload["index.html"]:
        raise SystemExit("index.html must load planning.js")
    secret_markers = (b"sk_live_", b"BEGIN PRIVATE KEY", b"BEGIN RSA PRIVATE KEY")
    for name, data in payload.items():
        for marker in secret_markers:
            if marker in data:
                raise SystemExit("Refusing to package secret-like content in " + name)
    for test in ("cfss_calculation.mjs", "cfss_planning_dates.mjs", "cfss_expense_split.mjs", "cfss_browser_click_smoke.mjs"):
        subprocess.run(["node", str(ROOT / "website" / "tests" / test)], cwd=ROOT, check=True)
    manifest = {"status": "fictional-data-evaluation-only", "files": {
        name: hashlib.sha256(data).hexdigest() for name, data in sorted(payload.items())}}
    payload["MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(payload.items()):
            info = zipfile.ZipInfo("CFSS-Evaluation/" + name, date_time=(2026, 11, 30, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(args.output) as archive:
        if archive.testzip() is not None:
            raise SystemExit("Archive integrity check failed")
        for name, data in payload.items():
            if archive.read("CFSS-Evaluation/" + name) != data:
                raise SystemExit("Archive content verification failed: " + name)
    print("Verified evaluation archive:", args.output)
    print("SHA256:", hashlib.sha256(args.output.read_bytes()).hexdigest())

if __name__ == "__main__":
    main()
