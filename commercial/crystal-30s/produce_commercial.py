#!/usr/bin/env python3
"""Customer production runner for the 30-second Crystal commercial.

Software changes belong in compose_commercial.py. This runner only assembles
existing footage, cached mattes, narration, and local lip sync. It does not
call paid generation, spend credits, or deploy.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path("/opt/cursor/artifacts/crystal-30s-continuous")
OUT_DIR = ROOT / "deliver"
CACHE_DIR = ROOT / "cache"
WORK = Path("/tmp/crystal-30s-compose")
REPO_DELIVER = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/deliver")
COMPOSE = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/compose_commercial.py")
WAV2LIP = Path("/tmp/wav2lip/Wav2Lip")
PROGRESS = OUT_DIR / "production-progress.json"
TIMINGS = OUT_DIR / "production-timings.json"
TARGET_SECONDS = 600
STAGE_TIMEOUTS = {
    "compose": 720,
    "lipsync": 1500,
    "remux": 120,
}


def write_progress(stage: str, percent: int, message: str, started: float, status: str = "running") -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": status,
        "stage": stage,
        "percent": percent,
        "message": message,
        "elapsed_seconds": round(time.perf_counter() - started, 2),
        "target_seconds": TARGET_SECONDS,
        "updated_unix": int(time.time()),
    }
    PROGRESS.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"{stage} {percent}% {message} ({payload['elapsed_seconds']}s)", flush=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], timeout: int, cwd: Path | None = None) -> None:
    try:
        subprocess.run(command, check=True, timeout=timeout, cwd=cwd)
    except subprocess.TimeoutExpired as error:
        raise SystemExit(f"timed out after {timeout}s: {' '.join(command)}") from error


def require_assets() -> None:
    required = [
        ROOT / "recovered" / "motion-raw.mp4",
        ROOT / "voice-v5" / "intro.wav",
        ROOT / "screens",
        WAV2LIP / "checkpoints" / "wav2lip_gan.pth",
        WAV2LIP / "inference.py",
    ]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise SystemExit("missing production assets: " + ", ".join(missing))


def lipsync_key(face: Path, audio: Path) -> str:
    return f"{sha256(face)}:{sha256(audio)}"


def produce() -> None:
    started = time.perf_counter()
    timings: dict[str, float] = {}
    write_progress("prepare", 2, "Checking existing footage and local tools", started)
    require_assets()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)

    mark = time.perf_counter()
    write_progress("compose", 8, "Compositing product screens and Crystal", started)
    run(["python3", str(COMPOSE)], STAGE_TIMEOUTS["compose"])
    timings["compose"] = round(time.perf_counter() - mark, 2)

    pre = OUT_DIR / "crystal-product-commercial-30s-pre-lipsync.mp4"
    shutil.copy2(OUT_DIR / "crystal-product-commercial-30s.mp4", pre)
    narration = OUT_DIR / "narration-30s.wav"
    padded = CACHE_DIR / "narration-lipsync-pad.wav"
    key_path = CACHE_DIR / "lipsync.key"
    synced = CACHE_DIR / "lipsync.mp4"
    face_cache = CACHE_DIR / "face_boxes.npz"
    face_key_path = CACHE_DIR / "face.key"

    mark = time.perf_counter()
    write_progress("lipsync", 55, "Synchronizing Crystal with the narration", started)
    face_key = sha256(pre)
    if not (face_cache.exists() and face_key_path.exists() and face_key_path.read_text(encoding="utf-8").strip() == face_key):
        # A changed picture invalidates the previous face boxes.
        (WAV2LIP / "temp" / "face_boxes.npz").unlink(missing_ok=True)
    elif face_cache.exists():
        (WAV2LIP / "temp").mkdir(parents=True, exist_ok=True)
        shutil.copy2(face_cache, WAV2LIP / "temp" / "face_boxes.npz")

    run(
        ["ffmpeg", "-y", "-i", str(narration), "-af", "apad=pad_dur=0.10", str(padded)],
        STAGE_TIMEOUTS["remux"],
    )
    key = lipsync_key(pre, padded)
    if synced.exists() and key_path.exists() and key_path.read_text(encoding="utf-8").strip() == key:
        print("lipsync: reused cache", flush=True)
    else:
        run(
            [
                "python3",
                "inference.py",
                "--checkpoint_path",
                "checkpoints/wav2lip_gan.pth",
                "--face",
                str(pre),
                "--audio",
                str(padded),
                "--outfile",
                str(synced),
                "--pads",
                "0",
                "12",
                "0",
                "0",
                "--face_det_batch_size",
                "8",
                "--wav2lip_batch_size",
                "16",
                "--resize_factor",
                "1",
            ],
            STAGE_TIMEOUTS["lipsync"],
            cwd=WAV2LIP,
        )
        key_path.write_text(key + "\n", encoding="utf-8")
        if (WAV2LIP / "temp" / "face_boxes.npz").exists():
            shutil.copy2(WAV2LIP / "temp" / "face_boxes.npz", face_cache)
            face_key_path.write_text(face_key + "\n", encoding="utf-8")
    timings["lipsync"] = round(time.perf_counter() - mark, 2)

    mark = time.perf_counter()
    write_progress("remux", 88, "Restoring the full narration and publishing the review cut", started)
    final = OUT_DIR / "crystal-product-commercial-30s.mp4"
    run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(synced),
            "-i",
            str(narration),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "17",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-frames:v",
            "721",
            str(final),
        ],
        STAGE_TIMEOUTS["remux"],
    )
    timings["remux"] = round(time.perf_counter() - mark, 2)
    timings["total"] = round(time.perf_counter() - started, 2)
    timings["target_seconds"] = TARGET_SECONDS
    timings["within_target"] = timings["total"] <= TARGET_SECONDS
    timings["paid_generation"] = False
    TIMINGS.write_text(json.dumps(timings, indent=2), encoding="utf-8")
    write_progress("complete", 100, "Review cut is ready", started, status="complete")

    REPO_DELIVER.mkdir(parents=True, exist_ok=True)
    for name in (
        "crystal-product-commercial-30s.mp4",
        "crystal-product-commercial-30s-review.html",
        "compose-summary.json",
        "production-progress.json",
        "production-timings.json",
    ):
        source = OUT_DIR / name
        if source.exists():
            shutil.copy2(source, REPO_DELIVER / name)
    print(json.dumps(timings, indent=2), flush=True)


if __name__ == "__main__":
    started = time.perf_counter()
    try:
        produce()
    except Exception as error:
        write_progress("failed", 100, str(error), started, status="failed")
        raise
