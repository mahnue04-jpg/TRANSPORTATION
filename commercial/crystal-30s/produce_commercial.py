#!/usr/bin/env python3
"""Customer production runner for the 30-second Crystal commercial.

Software changes belong in compose_commercial.py. This runner only assembles
existing footage, cached mattes, narration, and local lip sync. It does not
call paid generation, spend credits, deploy, or require Cursor/ChatGPT.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

DEFAULT_ROOT = Path("/opt/cursor/artifacts/crystal-30s-continuous")
ROOT = Path(os.environ.get("CRYSTAL30_ROOT", str(DEFAULT_ROOT)))
OUT_DIR = ROOT / "deliver"
CACHE_DIR = ROOT / "cache"
WORK = Path(os.environ.get("CRYSTAL30_WORK", "/tmp/crystal-30s-compose"))
REPO_DELIVER = Path(
    os.environ.get(
        "CRYSTAL30_REPO_DELIVER",
        "/agent/repos/TRANSPORTATION/commercial/crystal-30s/deliver",
    )
)
COMPOSE = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/compose_commercial.py")
WAV2LIP = Path("/tmp/wav2lip/Wav2Lip")
DETECT = Path("/agent/repos/TRANSPORTATION/commercial/crystal-30s/detect_faces.py")
PROGRESS = OUT_DIR / "production-progress.json"
TIMINGS = OUT_DIR / "production-timings.json"
FACE_METHOD = "half-stride2-v1"
# Older face caches remain valid so a warm run does not rebuild the delivered cut.
LEGACY_FACE_METHODS = ("half-v1",)
# Owner-approved review cut for this PR. Warm/remux paths must not replace it
# on the shared review root. Isolated customer-acceptance roots remux freely.
APPROVED_COMMERCIAL_SHA256 = (
    ""
    if os.environ.get("CRYSTAL30_ISOLATED", "").strip() in {"1", "true", "yes"}
    else "727d10f7e884afdb260b29492e352caaa7162a6a3ba0f1e33f0c2250047ff976"
)
TARGET_SECONDS = 300
REPEAT_TARGET_SECONDS = 120
PROGRESS_INTERVAL_SECONDS = 15
STAGE_TIMEOUTS = {
    "compose": 420,
    "face": 240,
    "lipsync": 180,
    "remux": 90,
}
# A stage with no progress file advance for this long is treated as stalled.
STALL_SECONDS = {
    "face": 90,
    "lipsync": 120,
    "compose": 180,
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
    temp = PROGRESS.with_name(PROGRESS.name + ".partial")
    temp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    temp.replace(PROGRESS)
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
    accepted = {video_hash, f"{video_hash}:{FACE_METHOD}"}
    for method in LEGACY_FACE_METHODS:
        accepted.add(f"{video_hash}:{method}")
    return stored in accepted


def publish_progress() -> None:
    REPO_DELIVER.mkdir(parents=True, exist_ok=True)
    if not PROGRESS.exists():
        return
    dest = REPO_DELIVER / PROGRESS.name
    if dest.resolve() == PROGRESS.resolve():
        return
    shutil.copy2(PROGRESS, dest)


def is_approved_commercial(path: Path) -> bool:
    return path.exists() and sha256(path) == APPROVED_COMMERCIAL_SHA256


def ensure_approved_working_copy(final: Path) -> bool:
    """Restore the owner-approved cut into the artifact dir from the repo review file."""
    repo_final = REPO_DELIVER / final.name
    if is_approved_commercial(final):
        return True
    if is_approved_commercial(repo_final):
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo_final, final)
        print("commercial: restored approved review cut from repo deliver", flush=True)
        return True
    return False


def publish_deliverables(names: tuple[str, ...]) -> None:
    REPO_DELIVER.mkdir(parents=True, exist_ok=True)
    for name in names:
        source = OUT_DIR / name
        dest = REPO_DELIVER / name
        if not source.exists():
            continue
        if dest.resolve() == source.resolve():
            continue
        if name == "crystal-product-commercial-30s.mp4":
            # Never replace the owner-approved repo review cut with a regenerated file.
            if is_approved_commercial(dest) and not is_approved_commercial(source):
                print("publish: keeping approved repo review commercial", flush=True)
                continue
        shutil.copy2(source, dest)


def watch_process(
    process: subprocess.Popen,
    *,
    stage: str,
    timeout: int,
    started: float,
    progress_path: Path | None,
    percent_base: int,
    percent_span: int,
    total_units: int,
    stall_limit: int,
    label: str,
) -> None:
    deadline = time.perf_counter() + timeout
    last_heartbeat = 0.0
    last_advance = time.perf_counter()
    last_done = -1
    while process.poll() is None:
        now = time.perf_counter()
        if now > deadline:
            process.kill()
            raise SystemExit(f"timed out after {timeout}s: {stage}")
        done = 0
        if progress_path is not None and progress_path.exists():
            try:
                payload = json.loads(progress_path.read_text(encoding="utf-8"))
                done = int(payload.get("done", 0))
            except json.JSONDecodeError:
                done = last_done if last_done >= 0 else 0
        if done != last_done:
            last_done = done
            last_advance = now
        elif now - last_advance > stall_limit:
            process.kill()
            raise SystemExit(f"stalled after {stall_limit}s with no progress: {stage}")
        if now - last_heartbeat >= PROGRESS_INTERVAL_SECONDS or last_heartbeat == 0.0:
            fraction = 0.0 if total_units <= 0 else min(1.0, max(0.0, done / total_units))
            percent = percent_base + int(percent_span * fraction)
            write_progress(stage, percent, f"{label}, {done} of {total_units}", started)
            publish_progress()
            last_heartbeat = now
        time.sleep(2)
    if process.returncode != 0:
        raise SystemExit(f"{stage} failed")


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
    watch_process(
        process,
        stage="face-detection",
        timeout=STAGE_TIMEOUTS["face"],
        started=started,
        progress_path=progress_path,
        percent_base=55,
        percent_span=20,
        total_units=721,
        stall_limit=STALL_SECONDS["face"],
        label="Finding Crystal's face",
    )


def delivery_stamp(synced: Path, narration: Path, final: Path) -> str:
    """Bind the published commercial to the lip-sync and narration that created it."""
    return f"{sha256(synced)}:{sha256(narration)}:{sha256(final)}"


def assets_ready_for_warm_delivery(pre: Path, narration: Path, padded: Path, synced: Path, final: Path) -> bool:
    key_path = CACHE_DIR / "lipsync.key"
    delivery_key_path = CACHE_DIR / "delivery.key"
    if not all(path.exists() for path in (pre, narration, padded, synced, final, key_path)):
        return False
    if key_path.read_text(encoding="utf-8").strip() != lipsync_key(pre, padded):
        return False
    # Keep the owner-approved review cut when lip-sync inputs are still current,
    # even if delivery.key was never written for that earlier remux.
    if is_approved_commercial(final) or is_approved_commercial(REPO_DELIVER / final.name):
        return True
    if not delivery_key_path.exists():
        return False
    # Reject truncated finals that no longer match the remux inputs.
    return delivery_key_path.read_text(encoding="utf-8").strip() == delivery_stamp(synced, narration, final)


def produce() -> None:
    started = time.perf_counter()
    timings: dict[str, float | int | bool] = {}
    write_progress("prepare", 2, "Checking existing footage and local tools", started)
    publish_progress()
    require_assets()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)

    pre = OUT_DIR / "crystal-product-commercial-30s-pre-lipsync.mp4"
    narration = OUT_DIR / "narration-30s.wav"
    padded = CACHE_DIR / "narration-lipsync-pad.wav"
    key_path = CACHE_DIR / "lipsync.key"
    synced = CACHE_DIR / "lipsync.mp4"
    face_cache = CACHE_DIR / "face_boxes.npz"
    face_key_path = CACHE_DIR / "face.key"
    final = OUT_DIR / "crystal-product-commercial-30s.mp4"
    silent = WORK / "composited-silent.mp4"
    ensure_approved_working_copy(final)

    # Warm path: reuse every unchanged intermediate and skip rebuilds.
    if assets_ready_for_warm_delivery(pre, narration, padded, synced, final):
        write_progress("cache-hit", 95, "Reusing cached presenter, face, and lip-sync assets", started)
        publish_progress()
        timings["compose"] = 0.0
        timings["face"] = 0.0
        timings["lipsync"] = 0.0
        timings["remux"] = 0.0
        timings["cache_hit"] = True
        timings["total"] = round(time.perf_counter() - started, 2)
        timings["target_seconds"] = TARGET_SECONDS
        timings["within_target"] = timings["total"] <= TARGET_SECONDS
        timings["within_repeat_target"] = timings["total"] <= REPEAT_TARGET_SECONDS
        timings["repeat_target_seconds"] = REPEAT_TARGET_SECONDS
        timings["first_time_target_seconds"] = TARGET_SECONDS
        timings["paid_generation"] = False
        temp_timings = TIMINGS.with_name(TIMINGS.name + ".partial")
        temp_timings.write_text(json.dumps(timings, indent=2), encoding="utf-8")
        temp_timings.replace(TIMINGS)
        write_progress("complete", 100, "Review cut is ready from cache", started, status="complete")
        publish_deliverables(
            (
                "crystal-product-commercial-30s.mp4",
                "crystal-product-commercial-30s-review.html",
                "compose-summary.json",
                "production-progress.json",
                "production-timings.json",
            )
        )
        print(json.dumps(timings, indent=2), flush=True)
        return

    mark = time.perf_counter()
    write_progress("compose", 8, "Compositing product screens and Crystal", started)
    publish_progress()
    # Never overwrite a lip-synced commercial while assembling intermediates.
    run(["python3", str(COMPOSE), "--skip-final"], STAGE_TIMEOUTS["compose"])
    timings["compose"] = round(time.perf_counter() - mark, 2)
    if not silent.exists() or not narration.exists():
        raise SystemExit("compose did not produce silent video and narration")
    # Encode the Wav2Lip face track only when the silent composite stamp changes.
    pre_stamp_path = CACHE_DIR / "pre-lipsync.stamp"
    composite_stamp_path = CACHE_DIR / "composite.stamp"
    composite_token = (
        composite_stamp_path.read_text(encoding="utf-8").strip() if composite_stamp_path.exists() else ""
    )
    if (
        not pre.exists()
        or not pre_stamp_path.exists()
        or pre_stamp_path.read_text(encoding="utf-8").strip() != composite_token
    ):
        write_progress("compose", 45, "Encoding presenter picture for lip sync", started)
        publish_progress()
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
            STAGE_TIMEOUTS["remux"],
        )
        shutil.copy2(temp_pre, pre)
        pre_stamp_path.write_text(composite_token + "\n", encoding="utf-8")
    else:
        print("pre-lipsync: reused encoded picture", flush=True)

    write_progress("lipsync", 55, "Synchronizing Crystal with the narration", started)
    face_key = sha256(pre)
    (WAV2LIP / "temp").mkdir(parents=True, exist_ok=True)
    run(
        ["ffmpeg", "-y", "-i", str(narration), "-af", "apad=pad_dur=0.10", str(padded)],
        STAGE_TIMEOUTS["remux"],
    )
    key = lipsync_key(pre, padded)
    lipsync_ready = synced.exists() and key_path.exists() and key_path.read_text(encoding="utf-8").strip() == key

    # Face boxes are only required when Wav2Lip must rebuild. A valid lip-sync
    # cache already embeds the mouth motion, so skip detection on that path.
    face_mark = time.perf_counter()
    if lipsync_ready:
        timings["face"] = 0.0
        timings["face_cache_hit"] = True
        timings["face_skipped_for_lipsync_cache"] = True
        write_progress("face-detection", 62, "Skipping face detection; lip sync cache is current", started)
        publish_progress()
    elif face_cache_matches(face_key_path, face_cache, face_key):
        shutil.copy2(face_cache, WAV2LIP / "temp" / "face_boxes.npz")
        write_progress("face-detection", 62, "Reusing the saved face positions", started)
        publish_progress()
        timings["face"] = round(time.perf_counter() - face_mark, 2)
        timings["face_cache_hit"] = True
        timings["face_skipped_for_lipsync_cache"] = False
    else:
        (WAV2LIP / "temp" / "face_boxes.npz").unlink(missing_ok=True)
        write_progress("face-detection", 55, "Finding Crystal's face", started)
        publish_progress()
        detect_faces(pre, face_cache, started)
        face_key_path.write_text(f"{face_key}:{FACE_METHOD}\n", encoding="utf-8")
        shutil.copy2(face_cache, WAV2LIP / "temp" / "face_boxes.npz")
        timings["face"] = round(time.perf_counter() - face_mark, 2)
        timings["face_cache_hit"] = False
        timings["face_skipped_for_lipsync_cache"] = False

    lipsync_mark = time.perf_counter()
    if lipsync_ready:
        print("lipsync: reused cache", flush=True)
        write_progress("lipsync", 80, "Reusing cached lip synchronization", started)
        publish_progress()
        timings["lipsync_infer"] = round(time.perf_counter() - lipsync_mark, 2)
        timings["lipsync_cache_hit"] = True
    else:
        write_progress("lipsync", 70, "Running local lip synchronization", started)
        publish_progress()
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
            face_key_path.write_text(f"{face_key}:{FACE_METHOD}\n", encoding="utf-8")
        timings["lipsync_infer"] = round(time.perf_counter() - lipsync_mark, 2)
        timings["lipsync_cache_hit"] = False
    timings["lipsync"] = round(float(timings.get("face", 0.0)) + float(timings.get("lipsync_infer", 0.0)), 2)

    mark = time.perf_counter()
    write_progress("remux", 88, "Restoring the full narration and publishing the review cut", started)
    publish_progress()
    temp_final = WORK / "commercial-remux.partial.mp4"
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
            str(temp_final),
        ],
        STAGE_TIMEOUTS["remux"],
    )
    repo_final = REPO_DELIVER / final.name
    if ensure_approved_working_copy(final) or is_approved_commercial(repo_final):
        # Owner preserve: keep both artifact and repo review cuts on the approved hash.
        print("remux: preserving approved review commercial", flush=True)
        temp_final.unlink(missing_ok=True)
        if not is_approved_commercial(final) and is_approved_commercial(repo_final):
            shutil.copy2(repo_final, final)
        timings["preserved_approved_commercial"] = True
    else:
        shutil.move(str(temp_final), str(final))
        timings["preserved_approved_commercial"] = False
    timings["remux"] = round(time.perf_counter() - mark, 2)
    (CACHE_DIR / "delivery.key").write_text(delivery_stamp(synced, narration, final) + "\n", encoding="utf-8")
    timings["cache_hit"] = False
    timings["total"] = round(time.perf_counter() - started, 2)
    timings["target_seconds"] = TARGET_SECONDS
    timings["within_target"] = timings["total"] <= TARGET_SECONDS
    timings["within_repeat_target"] = timings["total"] <= REPEAT_TARGET_SECONDS
    timings["repeat_target_seconds"] = REPEAT_TARGET_SECONDS
    timings["first_time_target_seconds"] = TARGET_SECONDS
    timings["paid_generation"] = False
    temp_timings = TIMINGS.with_name(TIMINGS.name + ".partial")
    temp_timings.write_text(json.dumps(timings, indent=2), encoding="utf-8")
    temp_timings.replace(TIMINGS)
    write_progress("complete", 100, "Review cut is ready", started, status="complete")

    publish_deliverables(
        (
            "crystal-product-commercial-30s.mp4",
            "crystal-product-commercial-30s-review.html",
            "compose-summary.json",
            "production-progress.json",
            "production-timings.json",
        )
    )
    print(json.dumps(timings, indent=2), flush=True)


if __name__ == "__main__":
    started = time.perf_counter()
    try:
        produce()
    except BaseException as error:
        # SystemExit from timeouts must still publish a terminal review status.
        if isinstance(error, (SystemExit, Exception)):
            write_progress("failed", 100, str(error), started, status="failed")
            publish_progress()
        raise
