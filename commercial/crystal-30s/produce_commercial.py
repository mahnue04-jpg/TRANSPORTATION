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
DETECT = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/detect_faces.py")
PROGRESS = OUT_DIR / "production-progress.json"
TIMINGS = OUT_DIR / "production-timings.json"
FACE_METHOD = "half-v1"
TARGET_SECONDS = 600
REPEAT_TARGET_SECONDS = 120
STAGE_TIMEOUTS = {
    "compose": 720,
    "face": 480,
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


def face_cache_matches(face_key_path: Path, face_cache: Path, video_hash: str) -> bool:
    if not face_cache.exists() or not face_key_path.exists():
        return False
    stored = face_key_path.read_text(encoding="utf-8").strip()
    # The delivered cut was cached before the half-resolution detector. Keep that
    # cache valid so a repeat run does not rebuild or replace the commercial.
    return stored in {video_hash, f"{video_hash}:{FACE_METHOD}"}


def publish_progress() -> None:
    REPO_DELIVER.mkdir(parents=True, exist_ok=True)
    if PROGRESS.exists():
        shutil.copy2(PROGRESS, REPO_DELIVER / PROGRESS.name)


def detect_faces(video: Path, face_cache: Path, started: float) -> None:
    progress_path = CACHE_DIR / "face-progress.json"
    if progress_path.exists():
        progress_path.unlink()
    command = [
        "python3",
        str(DETECT),
        "--video",
        str(video),
        "--outfile",
        str(face_cache),
        "--progress",
        str(progress_path),
    ]
    process = subprocess.Popen(command)
    deadline = time.perf_counter() + STAGE_TIMEOUTS["face"]
    while process.poll() is None:
        if time.perf_counter() > deadline:
            process.kill()
            raise SystemExit(f"timed out after {STAGE_TIMEOUTS['face']}s: face detection")
        done = 0
        if progress_path.exists():
            try:
                done = int(json.loads(progress_path.read_text(encoding="utf-8")).get("done", 0))
            except json.JSONDecodeError:
                done = 0
        percent = 55 + int(20 * done / 721)
        write_progress("face-detection", percent, f"Finding Crystal's face, {done} of 721 frames", started)
        publish_progress()
        time.sleep(2)
    if process.returncode != 0:
        raise SystemExit("face detection failed")


def produce() -> None:
    started = time.perf_counter()
    timings: dict[str, float] = {}
    write_progress("prepare", 2, "Checking existing footage and local tools", started)
    publish_progress()
    require_assets()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)

    mark = time.perf_counter()
    write_progress("compose", 8, "Compositing product screens and Crystal", started)
    publish_progress()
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
    (WAV2LIP / "temp").mkdir(parents=True, exist_ok=True)
    if face_cache_matches(face_key_path, face_cache, face_key):
        shutil.copy2(face_cache, WAV2LIP / "temp" / "face_boxes.npz")
        write_progress("face-detection", 62, "Reusing the saved face positions", started)
        publish_progress()
    else:
        # A changed picture invalidates the previous face boxes.
        (WAV2LIP / "temp" / "face_boxes.npz").unlink(missing_ok=True)
        write_progress("face-detection", 55, "Finding Crystal's face", started)
        publish_progress()
        detect_faces(pre, face_cache, started)
        face_key_path.write_text(f"{face_key}:{FACE_METHOD}\n", encoding="utf-8")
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
        if (WAV2LIP / "temp" / "face_boxes.npz").exists() and not face_cache.exists():
            shutil.copy2(WAV2LIP / "temp" / "face_boxes.npz", face_cache)
            face_key_path.write_text(f"{face_key}:{FACE_METHOD}\n", encoding="utf-8")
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
    timings["within_target"] = timings["total"] <= REPEAT_TARGET_SECONDS
    timings["repeat_target_seconds"] = REPEAT_TARGET_SECONDS
    timings["first_time_target_seconds"] = TARGET_SECONDS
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
