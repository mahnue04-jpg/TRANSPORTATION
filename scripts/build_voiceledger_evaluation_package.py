#!/usr/bin/env python3
"""Build and verify standalone VoiceLedger Pro archives."""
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
COMMERCE = ROOT / "voiceledger-commerce"
VERSION = "1.7.0-rc.1"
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

COMMERCIAL_NOTICE = """VoiceLedger Pro 1.7.0-rc.1 | Private commercial release candidate

Extract the entire ZIP and open CUSTOMER-MANUAL.md for installation, backup,
and restore. Keep the extracted folder and backups private. The offline
application opens without entering a license key. Keep the purchase recovery
code separate from the software and from any shared files.

The included license, refund, support, and privacy terms describe a future
paid release. This copy is for private review. Checkout is closed.
Support: https://getamicor.com/contact
"""

COMMERCIAL_MANUAL_INTRO = """# VoiceLedger Pro customer manual

Version 1.7.0-rc.1. Private commercial release candidate. Keep the purchase
recovery code in a secure place. It is used in the purchase portal. The
installed ledger opens without entering a key.

## Install and reopen

1. Extract the entire ZIP into a private folder on your computer.
2. Open a terminal in the extracted `VoiceLedger-Pro` folder.
3. Start the local server. This requires Python 3 already installed.
   - Windows: `py -3 -m http.server 8765 --bind 127.0.0.1`
   - macOS or Linux: `python3 -m http.server 8765 --bind 127.0.0.1`
4. Open http://127.0.0.1:8765/ in a current browser. Leave the terminal open
   while you use the ledger. Press Ctrl+C in the terminal when finished.

Use the same browser profile, address, and port whenever you reopen the ledger.
To bring data from another browser or the hosted preview, first export a backup
there, then restore it into the standalone copy. Keep the original backup.
See CUSTOMER-SUPPORT.md for lost or exhausted purchase access.

"""


def customer_documents(commercial):
    manual = (SOURCE / "CUSTOMER-MANUAL.md").read_bytes()
    if not commercial:
        return {
            "CUSTOMER-MANUAL.md": manual,
            "CUSTOMER-LICENSE-DRAFT.md": (SOURCE / "CUSTOMER-LICENSE-DRAFT.md").read_bytes(),
        }

    marker = "## What stays on this computer"
    _, found, features = manual.decode("utf-8").partition(marker)
    if not found:
        raise SystemExit("Customer manual feature guide is missing")
    documents = {"CUSTOMER-MANUAL.md": (COMMERCIAL_MANUAL_INTRO + marker + features).encode("utf-8")}
    for topic in ("LICENSE", "PRIVACY", "REFUND", "SUPPORT"):
        name = f"CUSTOMER-{topic}.md"
        policy = (COMMERCE / name).read_text(encoding="utf-8")
        if topic == "SUPPORT":
            policy = policy.partition("\n## TEST support procedure")[0].rstrip() + "\n"
        documents[name] = policy.encode("utf-8")
    return documents


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--commercial-candidate", action="store_true", help="Build the private paid-format review ZIP")
    args = parser.parse_args()
    commercial = args.commercial_candidate
    archive_root = "VoiceLedger-Pro" if commercial else "VoiceLedger-Evaluation"
    payload = {name: (SOURCE / name).read_bytes() for name in FILES}
    payload.update(customer_documents(commercial))
    version = {
        "version": VERSION,
        "channel": "commercial-release-candidate" if commercial else "evaluation-release-candidate",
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
    payload["README.txt"] = (COMMERCIAL_NOTICE if commercial else NOTICE).encode("utf-8")
    payload["MANIFEST.json"] = (json.dumps({
        "status": "private-commercial-review" if commercial else "internal-evaluation-only",
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(payload.items())}
    }, indent=2, sort_keys=True) + "\n").encode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(payload.items()):
            info = zipfile.ZipInfo(archive_root + "/" + name, date_time=(2026, 11, 30, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(args.output) as archive:
        if archive.testzip() is not None:
            raise SystemExit("Archive integrity check failed")
        for name, data in payload.items():
            if archive.read(archive_root + "/" + name) != data:
                raise SystemExit("Archive content verification failed: " + name)
    print("Verified VoiceLedger archive:", args.output)
    print("SHA256:", hashlib.sha256(args.output.read_bytes()).hexdigest())

if __name__ == "__main__":
    main()
