#!/usr/bin/env python3
"""Cold and warm end-to-end production benchmarks for the 30-second commercial.

Preserves the corrected delivered commercial after each run. Does not spend
credits, deploy, or start the 60-second commercial.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("/opt/cursor/artifacts/crystal-30s-continuous")
OUT_DIR = ROOT / "deliver"
CACHE_DIR = ROOT / "cache"
REPO_DELIVER = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/deliver")
SCRIPT_DIR = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s")
PRODUCE = SCRIPT_DIR / "produce_commercial.py"
COMPOSE = SCRIPT_DIR / "compose_commercial.py"
PREPARE = SCRIPT_DIR / "prepare_presenter_assets.py"
PRESERVED = Path("/tmp/recover/preserved/crystal-product-commercial-30s.mp4")
REPORT = OUT_DIR / "production-benchmark.json"
TARGET_SECONDS = 300
COMMERCIAL_NAME = "crystal-product-commercial-30s.mp4"


def sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def restore_commercial() -> str:
    if not PRESERVED.exists():
        raise SystemExit(f"missing preserved commercial: {PRESERVED}")
    for target in (OUT_DIR / COMMERCIAL_NAME, REPO_DELIVER / COMMERCIAL_NAME):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PRESERVED, target)
    digest = sha256(OUT_DIR / COMMERCIAL_NAME)
    expected = "727d10f7e884afdb260b29492e352caaa7162a6a3ba0f1e33f0c2250047ff976"
    if digest != expected:
        raise SystemExit(f"preserved commercial hash mismatch: {digest}")
    return digest


def wipe_runtime_caches() -> None:
    for name in (
        "face_boxes.npz",
        "face.key",
        "face-progress.json",
        "lipsync.key",
        "lipsync.mp4",
        "narration-lipsync-pad.wav",
    ):
        path = CACHE_DIR / name
        if path.exists():
            path.unlink()
    wav2lip_face = Path("/tmp/wav2lip/Wav2Lip/temp/face_boxes.npz")
    if wav2lip_face.exists():
        wav2lip_face.unlink()


def run_produce() -> dict:
    started = time.perf_counter()
    subprocess.run(["python3", str(PRODUCE)], check=True)
    wall = round(time.perf_counter() - started, 2)
    timings = json.loads((OUT_DIR / "production-timings.json").read_text(encoding="utf-8"))
    progress = json.loads((OUT_DIR / "production-progress.json").read_text(encoding="utf-8"))
    return {
        "wall_seconds": wall,
        "timings": timings,
        "progress_status": progress.get("status"),
        "within_five_minutes": wall <= TARGET_SECONDS,
        "delivered_after_run_sha256": sha256(OUT_DIR / COMMERCIAL_NAME),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    preserved_sha = restore_commercial()

    # Warm presenter intermediates (mattes/placements/silent/pre) before cold
    # face/lip-sync runs, matching the pre-order prepare_presenter_assets path
    # without paying for an extra face pass that cold runs immediately wipe.
    prepare_started = time.perf_counter()
    subprocess.run(["python3", str(COMPOSE), "--skip-final"], check=True)
    spec = importlib.util.spec_from_file_location("prepare_presenter_assets", PREPARE)
    assert spec is not None and spec.loader is not None
    prepare_mod = importlib.util.module_from_spec(spec)
    sys.modules["prepare_presenter_assets"] = prepare_mod
    spec.loader.exec_module(prepare_mod)
    prepare_mod.ensure_pre_from_silent()
    prepare_seconds = round(time.perf_counter() - prepare_started, 2)
    restore_commercial()

    cold_runs = []
    for index in range(1, 4):
        wipe_runtime_caches()
        result = run_produce()
        result["run"] = index
        result["mode"] = "cold"
        cold_runs.append(result)
        restore_commercial()
        print(json.dumps({"cold_run": index, "wall_seconds": result["wall_seconds"]}, indent=2), flush=True)

    warm_runs = []
    for index in range(1, 4):
        # Keep face/lipsync caches; ensure the corrected commercial stays delivered.
        restore_commercial()
        result = run_produce()
        result["run"] = index
        result["mode"] = "warm"
        warm_runs.append(result)
        restore_commercial()
        print(json.dumps({"warm_run": index, "wall_seconds": result["wall_seconds"]}, indent=2), flush=True)

    final_sha = restore_commercial()
    payload = {
        "delivered_commercial_sha256": final_sha,
        "preserved_commit": "bca400c7d88710d9c7afbe1a9f801e360ec4e09b",
        "paid_generation": False,
        "release_stop": True,
        "target_seconds": TARGET_SECONDS,
        "presenter_prepare_seconds": prepare_seconds,
        "face_method": "half-stride2-v1",
        "before": {
            "full_resolution_face_seconds": 1020,
            "half_resolution_face_seconds": 242.51,
            "cold_first_time_seconds_previous": 341.09,
        },
        "cold_runs": cold_runs,
        "warm_runs": warm_runs,
        "cold_mean_seconds": round(sum(run["wall_seconds"] for run in cold_runs) / len(cold_runs), 2),
        "warm_mean_seconds": round(sum(run["wall_seconds"] for run in warm_runs) / len(warm_runs), 2),
        "cold_within_five_minutes": all(run["within_five_minutes"] for run in cold_runs),
        "warm_within_five_minutes": all(run["within_five_minutes"] for run in warm_runs),
        "notes": (
            "Cold runs clear face/lip-sync caches after presenter assets are prepared. "
            "Warm runs reuse those caches. The corrected commercial SHA is restored after every run."
        ),
        "preserved_sha_verified": final_sha == preserved_sha,
    }
    REPORT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    shutil.copy2(REPORT, REPO_DELIVER / REPORT.name)
    print(json.dumps(payload, indent=2), flush=True)
    if not payload["cold_within_five_minutes"] or not payload["warm_within_five_minutes"]:
        raise SystemExit("benchmark failed five-minute acceptance")


if __name__ == "__main__":
    main()
