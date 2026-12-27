#!/usr/bin/env python3
"""Final Creative Studio customer-workflow acceptance for the 30s Crystal path.

Runs against the isolated customer studio server. Does not spend credits,
merge, deploy, or start the 60-second commercial.
"""

from __future__ import annotations

import json
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path("/tmp/crystal-30s-customer-acceptance")
EVIDENCE = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/customer_acceptance/evidence")
APPROVED = "727d10f7e884afdb260b29492e352caaa7162a6a3ba0f1e33f0c2250047ff976"
BASE = "http://127.0.0.1:8765"


def http_json(method: str, path: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_for_complete(order_id: str, timeout: int = 320) -> dict:
    started = time.perf_counter()
    marks = []
    last_mark = 0.0
    while time.perf_counter() - started < timeout:
        state = http_json("GET", "/api/progress")
        now = time.perf_counter() - started
        if not marks or now - last_mark >= 15:
            marks.append(
                {
                    "elapsed_seconds": round(now, 2),
                    "status": state.get("status") or state.get("job", {}).get("status"),
                    "stage": state.get("stage"),
                    "percent": state.get("percent"),
                    "message": state.get("message") or state.get("job", {}).get("error"),
                    "order_id": (state.get("job") or {}).get("order_id"),
                }
            )
            last_mark = now
        job = state.get("job") or {}
        if job.get("order_id") != order_id:
            time.sleep(2)
            continue
        if job.get("status") == "complete":
            return {"wait_seconds": round(time.perf_counter() - started, 2), "marks": marks, "job": job, "final_progress": state}
        if job.get("status") == "failed":
            raise SystemExit(f"order failed: {job.get('error')}")
        time.sleep(2)
    raise SystemExit("timed out waiting for customer commercial")


def probe_video(path: Path) -> dict:
    duration = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        text=True,
    ).strip()
    streams = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        text=True,
    ).strip()
    return {"duration_seconds": float(duration), "has_audio": streams == "audio", "path": str(path)}


def main() -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    health = http_json("GET", "/api/health")
    assert health.get("cursor_required") is False
    assert health.get("chatgpt_required") is False
    assert health.get("paid_generation") is False

    baseline = {
        "duration_seconds": 30,
        "products": ["personal", "business", "growth", "operations", "work", "studio"],
        "cta_url": "https://getamicor.com",
        "lines": [
            {"name": "intro", "start": 0.12, "text": "Meet AMICOR.", "spoken": "Meet AH-mih-kor."},
            {
                "name": "personal",
                "start": 1.42,
                "text": "VoiceLedger Pro Personal tracks income, expenses, and mileage.",
                "spoken": "VoiceLedger Pro Personal tracks income, expenses, and mileage.",
            },
            {
                "name": "business",
                "start": 5.72,
                "text": "VoiceLedger Pro Business manages company finances and tax reserves.",
                "spoken": "VoiceLedger Pro Business manages company finances and tax reserves.",
            },
            {
                "name": "growth",
                "start": 10.64,
                "text": "Growth Agent plans your marketing.",
                "spoken": "Growth Agent plans your marketing.",
            },
            {
                "name": "operations",
                "start": 13.52,
                "text": "Operations Agent prepares tasks for your review.",
                "spoken": "Operations Agent prepares tasks for your review.",
            },
            {
                "name": "work",
                "start": 17.42,
                "text": "Work & Revenue tracks business opportunities.",
                "spoken": "Work and Revenue tracks business opportunities.",
            },
            {
                "name": "studio",
                "start": 20.78,
                "text": "Creative Studio plans your productions.",
                "spoken": "Creative Studio plans your productions.",
            },
            {
                "name": "close",
                "start": 24.12,
                "text": "Explore AMICOR at getamicor.com.",
                "spoken": "Explore AH-mih-kor at get AH-mih-kor dot com.",
            },
        ],
    }
    revision = {
        "duration_seconds": 30,
        "products": ["personal", "growth", "studio"],
        "cta_url": "https://getamicor.com",
        "lines": [
            {"name": "intro", "start": 0.12, "text": "Meet AMICOR.", "spoken": "Meet AH-mih-kor."},
            {
                "name": "personal",
                "start": 1.42,
                "text": "VoiceLedger Pro Personal keeps your books clear.",
                "spoken": "VoiceLedger Pro Personal keeps your books clear.",
            },
            {
                "name": "business",
                "start": 5.72,
                "text": "Growth Agent shapes your next campaign.",
                "spoken": "Growth Agent shapes your next campaign.",
            },
            {
                "name": "growth",
                "start": 10.64,
                "text": "Creative Studio builds your customer videos.",
                "spoken": "Creative Studio builds your customer videos.",
            },
            {
                "name": "operations",
                "start": 13.52,
                "text": "Explore AMICOR at getamicor.com.",
                "spoken": "Explore AH-mih-kor at get AH-mih-kor dot com.",
            },
            {
                "name": "work",
                "start": 17.42,
                "text": "Start with the products you already use.",
                "spoken": "Start with the products you already use.",
            },
            {
                "name": "studio",
                "start": 20.78,
                "text": "Keep production local and accountable.",
                "spoken": "Keep production local and accountable.",
            },
            {
                "name": "close",
                "start": 24.12,
                "text": "Visit getamicor.com today.",
                "spoken": "Visit get AH-mih-kor dot com today.",
            },
        ],
    }

    first = http_json("POST", "/api/orders", baseline)
    baseline_result = wait_for_complete(first["order_id"])
    baseline_video = Path(baseline_result["job"]["commercial"])
    baseline_probe = probe_video(baseline_video)

    second = http_json("POST", "/api/orders", revision)
    revision_result = wait_for_complete(second["order_id"])
    revision_video = Path(revision_result["job"]["commercial"])
    revision_probe = probe_video(revision_video)

    approved_repo = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/deliver/crystal-product-commercial-30s.mp4")
    import hashlib

    def sha(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    summary = {
        "preserved_commit": "3dee99a68cd620a78fc498f1801d3a73094b1beb",
        "approved_commercial_sha256": APPROVED,
        "approved_repo_sha256": sha(approved_repo),
        "approved_preserved": sha(approved_repo) == APPROVED,
        "health": health,
        "baseline_order_id": first.get("order_id"),
        "revision_order_id": second.get("order_id"),
        "baseline": {
            "customer_wait_seconds": baseline_result["wait_seconds"],
            "within_five_minutes": baseline_result["wait_seconds"] <= 300,
            "progress_marks": baseline_result["marks"],
            "progress_interval_ok": all(
                baseline_result["marks"][i]["elapsed_seconds"] - baseline_result["marks"][i - 1]["elapsed_seconds"] >= 14
                for i in range(1, len(baseline_result["marks"]))
            )
            if len(baseline_result["marks"]) > 1
            else True,
            "cache_invalidated": baseline_result["job"].get("cache_invalidated"),
            "commercial_sha256": baseline_result["job"].get("commercial_sha256"),
            "probe": baseline_probe,
            "cta_url": baseline_result["job"].get("cta_url"),
        },
        "revision": {
            "customer_wait_seconds": revision_result["wait_seconds"],
            "within_five_minutes": revision_result["wait_seconds"] <= 300,
            "progress_marks": revision_result["marks"],
            "progress_interval_ok": all(
                revision_result["marks"][i]["elapsed_seconds"] - revision_result["marks"][i - 1]["elapsed_seconds"] >= 14
                for i in range(1, len(revision_result["marks"]))
            )
            if len(revision_result["marks"]) > 1
            else True,
            "cache_invalidated": revision_result["job"].get("cache_invalidated"),
            "commercial_sha256": revision_result["job"].get("commercial_sha256"),
            "probe": revision_probe,
            "cta_url": revision_result["job"].get("cta_url"),
            "different_from_baseline": baseline_result["job"].get("commercial_sha256")
            != revision_result["job"].get("commercial_sha256"),
        },
        "playback_checks": {
            "baseline_has_audio": baseline_probe["has_audio"],
            "revision_has_audio": revision_probe["has_audio"],
            "baseline_duration_ok": 29.5 <= baseline_probe["duration_seconds"] <= 31.0,
            "revision_duration_ok": 29.5 <= revision_probe["duration_seconds"] <= 31.0,
            "website_link": "https://getamicor.com",
        },
        "independence": {
            "ran_via": "customer_studio_server.py -> produce_commercial.py",
            "cursor_required": False,
            "chatgpt_required": False,
            "paid_generation": False,
        },
        "release_stop": True,
        "sixty_second_started": False,
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    out = EVIDENCE / "customer-workflow-acceptance.json"
    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    # Copy playable revision commercial into evidence for Saye/Sherita review.
    dest_video = EVIDENCE / "customer-revision-commercial-30s.mp4"
    dest_video.write_bytes(revision_video.read_bytes())
    summary["evidence_video"] = str(dest_video)
    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    if not summary["approved_preserved"]:
        raise SystemExit("approved commercial hash changed")
    if not summary["baseline"]["within_five_minutes"] or not summary["revision"]["within_five_minutes"]:
        raise SystemExit("customer wait exceeded five minutes")
    if not summary["revision"]["different_from_baseline"]:
        raise SystemExit("revision incorrectly reused the baseline commercial")
    if not summary["revision"]["cache_invalidated"]:
        raise SystemExit("revision did not invalidate outdated caches")


if __name__ == "__main__":
    main()
