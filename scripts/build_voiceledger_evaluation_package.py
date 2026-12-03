#!/usr/bin/env python3
"""Build and verify the existing VoiceLedger Pro standalone evaluation archive."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "voiceledger-preview"
FILES = ("index.html", "manifest.webmanifest", "service-worker.js", "voiceledger-icon.svg")
NOTICE = """AMICOR Nova — VoiceLedger Pro 1.7.0-rc.1 standalone evaluation
Evaluation channel. Sales are not enabled.

Extract the entire archive to a private folder. Read CUSTOMER-MANUAL.md.
For consistent browser storage, serve that folder locally on the same port
and browser profile each time:
    python -m http.server 8765 --bind 127.0.0.1
Then open http://127.0.0.1:8765/ in your browser.

Review and save entries explicitly. Export regular JSON backups; browser data
is local to the browser profile and origin and does not migrate automatically.
Do not use private or shared browsing profiles for important records.
No bank connection, cloud synchronization, or official tax calculation.
Microphone support depends on your browser and OS; keyboard dictation or typing
is an alternative. Speech transcription may use an external provider, even
when the ledger itself is local. Do not assume speech is processed offline.
English financial parsing is verified. The other 14 catalog languages require
a typed, confirmed amount. They are not fully supported speech accounting.
The existing service worker registers only on HTTPS; localhost/file mode
does not guarantee installable PWA behavior. Keep extracted files available.
Use synthetic entries for internal evaluation. Not a licensed paid release.
Live sale, license activation, and Minnesota sales-tax collection are not enabled.
Support: https://getamicor.com/contact
"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = {name: (SOURCE / name).read_bytes() for name in FILES}
    manual_path = SOURCE / "CUSTOMER-MANUAL.md"
    if not manual_path.is_file():
        raise SystemExit("CUSTOMER-MANUAL.md is missing")
    payload["CUSTOMER-MANUAL.md"] = manual_path.read_bytes()
    license_path = SOURCE / "CUSTOMER-LICENSE-DRAFT.md"
    if not license_path.is_file():
        raise SystemExit("CUSTOMER-LICENSE-DRAFT.md is missing")
    payload["CUSTOMER-LICENSE-DRAFT.md"] = license_path.read_bytes()
    version = {
        "version": "1.7.0-rc.1",
        "channel": "evaluation-release-candidate",
        "salesEnabled": False,
    }
    payload["VERSION.json"] = (json.dumps(version, indent=2, sort_keys=True) + "\n").encode("utf-8")
    html = payload["index.html"].decode("utf-8")
    for marker in ("VoiceLedger Pro 1.7.0-rc.1", "localStorage", "SpeechRecognition"):
        if marker not in html:
            raise SystemExit("Expected application marker missing: " + marker)
    manifest = json.loads(payload["manifest.webmanifest"])
    for ref in (manifest["start_url"], *(i["src"] for i in manifest["icons"])):
        if not ref.startswith("./") or ref[2:] not in FILES:
            raise SystemExit("Unbundled manifest asset: " + ref)
    scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", html, flags=re.I | re.S)
    if not scripts:
        raise SystemExit("Application JavaScript not found")
    with tempfile.TemporaryDirectory() as temp:
        for i, script in enumerate(scripts):
            path = Path(temp) / f"script-{i}.js"
            path.write_text(script, encoding="utf-8")
            subprocess.run(["node", "--check", str(path)], check=True)
        subprocess.run(["node", "--check", str(SOURCE / "service-worker.js")], check=True)
    payload["README.txt"] = NOTICE.encode("utf-8")
    payload["MANIFEST.json"] = (json.dumps({
        "status": "internal-evaluation-only",
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(payload.items())}
    }, indent=2, sort_keys=True) + "\n").encode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(payload.items()):
            info = zipfile.ZipInfo("VoiceLedger-Evaluation/" + name, date_time=(2026, 11, 30, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(args.output) as archive:
        if archive.testzip() is not None:
            raise SystemExit("Archive integrity check failed")
        for name, data in payload.items():
            if archive.read("VoiceLedger-Evaluation/" + name) != data:
                raise SystemExit("Archive content verification failed: " + name)
    print("Verified VoiceLedger evaluation archive:", args.output)
    print("SHA256:", hashlib.sha256(args.output.read_bytes()).hexdigest())

if __name__ == "__main__":
    main()
