#!/usr/bin/env python3
"""Pre-warm reusable Crystal presenter assets before customer orders arrive.

Builds or refreshes mattes, placements, silent composite, face boxes, and
padded narration without requiring Cursor or ChatGPT. Does not call paid
services and does not replace the delivered lip-synced commercial unless
--produce is passed.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path("/opt/cursor/artifacts/crystal-30s-continuous")
OUT_DIR = ROOT / "deliver"
CACHE_DIR = ROOT / "cache"
WORK = Path("/tmp/crystal-30s-compose")
COMPOSE = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/compose_commercial.py")
DETECT = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/detect_faces.py")
PRODUCE = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/produce_commercial.py")
REPORT = OUT_DIR / "presenter-assets-ready.json"


def run(command: list[str], timeout: int) -> None:
    subprocess.run(command, check=True, timeout=timeout)


def ensure_pre_from_silent() -> Path:
    silent = WORK / "composited-silent.mp4"
    pre = OUT_DIR / "crystal-product-commercial-30s-pre-lipsync.mp4"
    stamp_path = CACHE_DIR / "pre-lipsync.stamp"
    composite_stamp = CACHE_DIR / "composite.stamp"
    if not silent.exists() or not composite_stamp.exists():
        raise SystemExit("silent composite missing; compose must run first")
    current = composite_stamp.read_text(encoding="utf-8").strip()
    if pre.exists() and stamp_path.exists() and stamp_path.read_text(encoding="utf-8").strip() == current:
        print("pre-lipsync: reused", flush=True)
        return pre
    WORK.mkdir(parents=True, exist_ok=True)
    temp_pre = WORK / "pre-lipsync-from-silent.mp4"
    run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(silent),
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "17",
            "-movflags",
            "+faststart",
            "-frames:v",
            "721",
            str(temp_pre),
        ],
        90,
    )
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(temp_pre, pre)
    stamp_path.write_text(current + "\n", encoding="utf-8")
    print("pre-lipsync: encoded from silent composite", flush=True)
    return pre


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--produce",
        action="store_true",
        help="Also run the full customer producer after caches are warm.",
    )
    args = parser.parse_args()
    started = time.perf_counter()
    stages: dict[str, float] = {}

    mark = time.perf_counter()
    run(["python3", str(COMPOSE), "--skip-final"], 420)
    stages["compose"] = round(time.perf_counter() - mark, 2)

    mark = time.perf_counter()
    pre = ensure_pre_from_silent()
    stages["pre_lipsync"] = round(time.perf_counter() - mark, 2)

    face_cache = CACHE_DIR / "face_boxes.npz"
    face_key = CACHE_DIR / "face.key"
    mark = time.perf_counter()
    run(
        [
            "python3",
            str(DETECT),
            "--video",
            str(pre),
            "--outfile",
            str(face_cache),
        ],
        240,
    )
    import hashlib

    digest = hashlib.sha256()
    with pre.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    face_key.write_text(f"{digest.hexdigest()}:half-stride2-v1\n", encoding="utf-8")
    stages["face"] = round(time.perf_counter() - mark, 2)

    narration = OUT_DIR / "narration-30s.wav"
    padded = CACHE_DIR / "narration-lipsync-pad.wav"
    mark = time.perf_counter()
    run(["ffmpeg", "-y", "-i", str(narration), "-af", "apad=pad_dur=0.10", str(padded)], 90)
    stages["pad_audio"] = round(time.perf_counter() - mark, 2)

    payload = {
        "status": "ready",
        "stages_seconds": stages,
        "total_seconds": round(time.perf_counter() - started, 2),
        "face_cache": str(face_cache),
        "pre_lipsync": str(pre),
        "paid_generation": False,
        "notes": "Presenter assets prepared for customer orders. Delivered commercial unchanged unless --produce.",
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2), flush=True)

    if args.produce:
        run(["python3", str(PRODUCE)], 600)


if __name__ == "__main__":
    main()
