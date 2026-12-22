#!/usr/bin/env python3
"""Independent Creative Studio job runner.

Each job gets its own directory, state, cache, and deliverables. The runner
does not call Cursor, ChatGPT, or paid generation. Cancellation is durable.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import time
import wave
from pathlib import Path

import numpy as np

from commercial.studio_jobs.job_spec import CAPABILITIES, JobSpecError, validate_job_spec

REPO = Path("/agent/repos/TRANSPORTATION")
PRODUCE = REPO / "commercial/crystal-30s/produce_commercial.py"
SOURCE_ASSETS = Path("/opt/cursor/artifacts/crystal-30s-continuous")
JOBS_ROOT = Path(os.environ.get("STUDIO_JOBS_ROOT", "/tmp/studio-jobs"))
APPROVED_COMMERCIAL = REPO / "commercial/crystal-30s/deliver/crystal-product-commercial-30s.mp4"
APPROVED_SHA256 = "727d10f7e884afdb260b29492e352caaa7162a6a3ba0f1e33f0c2250047ff976"


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".partial")
    temp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    for _ in range(8):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            time.sleep(0.05)
    return None


def job_dir(job_id: str) -> Path:
    if not job_id or any(part in job_id for part in ("/", "\\", "..")):
        raise JobSpecError("invalid job id")
    return JOBS_ROOT / job_id


def state_path(job_id: str) -> Path:
    return job_dir(job_id) / "state.json"


def cancel_path(job_id: str) -> Path:
    return job_dir(job_id) / "cancel.flag"


def load_state(job_id: str) -> dict | None:
    return read_json(state_path(job_id))


def save_state(job_id: str, payload: dict) -> None:
    payload = dict(payload)
    existing = load_state(job_id)
    # A cancel write must stay terminal. Later progress saves cannot revive it.
    if (
        existing
        and existing.get("status") == "cancelled"
        and payload.get("status") != "cancelled"
    ):
        return
    payload["job_id"] = job_id
    payload["updated_unix"] = int(time.time())
    write_json(state_path(job_id), payload)


def link_or_copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() or dest.is_symlink():
        if dest.is_dir() and not dest.is_symlink():
            shutil.rmtree(dest)
        else:
            dest.unlink()
    try:
        dest.symlink_to(src)
    except OSError:
        if src.is_dir():
            shutil.copytree(src, dest)
        else:
            shutil.copy2(src, dest)


def prepare_job_assets(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for name in ("recovered", "screens", "mattes", "voice-v5"):
        link_or_copy(SOURCE_ASSETS / name, root / name)
    for name in ("stage-plate.png", "stage-plate.stamp"):
        src = SOURCE_ASSETS / name
        if src.exists():
            link_or_copy(src, root / name)
    (root / "deliver").mkdir(parents=True, exist_ok=True)
    (root / "cache").mkdir(parents=True, exist_ok=True)
    placements = SOURCE_ASSETS / "cache" / "placements.json"
    if placements.exists():
        shutil.copy2(placements, root / "cache" / "placements.json")


async def _edge_save(text: str, dest: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, "en-US-JennyNeural")
    await communicate.save(str(dest))


def synthesize_voice(lines: list[dict], voice_dir: Path) -> None:
    import asyncio

    voice_dir.mkdir(parents=True, exist_ok=True)
    voice_root = voice_dir.resolve()
    for row in lines:
        name = row["name"]
        mp3 = (voice_dir / f"{name}.mp3").resolve()
        wav = (voice_dir / f"{name}.wav").resolve()
        if voice_root not in mp3.parents or voice_root not in wav.parents:
            raise JobSpecError(f"line name escaped voice directory: {name}")
        asyncio.run(_edge_save(row.get("spoken") or row["text"], mp3))
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(mp3), "-ac", "1", "-ar", "48000", str(wav)],
            check=True,
            capture_output=True,
        )


COMMERCIAL_SECONDS = 30.041667


def speech_seconds(path: Path) -> float:
    """Match compositor trimming so silence does not force a repack."""
    with wave.open(str(path), "rb") as handle:
        sr = handle.getframerate()
        channels = handle.getnchannels()
        samples = np.frombuffer(handle.readframes(handle.getnframes()), dtype=np.int16)
    if channels > 1:
        samples = samples.reshape(-1, channels)[:, 0]
    win = max(1, int(0.02 * sr))
    usable = len(samples) - (len(samples) % win)
    if usable <= 0:
        raise JobSpecError(f"no speech in {path}")
    rms = np.sqrt(np.mean(samples[:usable].reshape(-1, win).astype(np.float32) ** 2, axis=1))
    voiced = np.where(rms > 180)[0]
    if len(voiced) == 0:
        raise JobSpecError(f"no speech in {path}")
    pad = int(0.04 * sr)
    start = max(0, int(voiced[0] * win) - pad)
    end = min(len(samples), int((voiced[-1] + 1) * win) + pad)
    return (end - start) / float(sr)


def fit_line_starts(lines: list[dict], voice_dir: Path) -> list[dict]:
    """Keep requested starts when trimmed speech fits. Otherwise pack into the commercial."""
    ordered = [dict(row) for row in sorted(lines, key=lambda row: float(row["start"]))]
    durations = {row["name"]: speech_seconds(voice_dir / f"{row['name']}.wav") for row in ordered}
    fits = True
    for index, row in enumerate(ordered):
        end = float(row["start"]) + durations[row["name"]]
        limit = float(ordered[index + 1]["start"]) if index + 1 < len(ordered) else COMMERCIAL_SECONDS
        if end > limit:
            fits = False
            break
    if fits:
        return ordered
    cursor = 0.12
    packed = []
    for row in ordered:
        row["start"] = round(cursor, 2)
        cursor += durations[row["name"]] + 0.12
        packed.append(row)
    if cursor - 0.12 > COMMERCIAL_SECONDS:
        raise JobSpecError("script speech does not fit in 30 seconds")
    return packed


def cancelled(job_id: str) -> bool:
    return cancel_path(job_id).exists()


def kill_job_tree(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGTERM)
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass


def request_cancel(job_id: str) -> dict:
    state = load_state(job_id) or {"job_id": job_id}
    if state.get("status") in {"complete", "failed", "cancelled"}:
        return state
    cancel_path(job_id).parent.mkdir(parents=True, exist_ok=True)
    cancel_path(job_id).write_text("cancel\n", encoding="utf-8")
    pid = state.get("pid")
    if isinstance(pid, int) and pid > 1:
        kill_job_tree(pid)
    state.update({"status": "cancelled", "message": "Cancellation requested"})
    save_state(job_id, state)
    return state


def pid_alive(pid: object) -> bool:
    if not isinstance(pid, int) or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def recover_stale_jobs() -> None:
    JOBS_ROOT.mkdir(parents=True, exist_ok=True)
    for state_file in JOBS_ROOT.glob("*/state.json"):
        state = read_json(state_file)
        if not state or state.get("status") not in {"queued", "running"}:
            continue
        pid = state.get("pid")
        if pid_alive(pid):
            kill_job_tree(int(pid))
        state.update({"status": "failed", "message": "Job interrupted by server restart", "error": "interrupted"})
        save_state(state_file.parent.name, state)


def latest_job() -> dict | None:
    newest = None
    newest_mtime = -1.0
    if not JOBS_ROOT.exists():
        return None
    for state_file in JOBS_ROOT.glob("*/state.json"):
        state = read_json(state_file)
        if not state or state.get("status") != "complete":
            continue
        mtime = state_file.stat().st_mtime
        if mtime >= newest_mtime:
            newest = state
            newest_mtime = mtime
    return newest


def active_disk_job() -> bool:
    if not JOBS_ROOT.exists():
        return False
    for state_file in JOBS_ROOT.glob("*/state.json"):
        state = read_json(state_file)
        if state and state.get("status") in {"queued", "running"} and pid_alive(state.get("pid")):
            return True
    return False


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_job(job_id: str, spec: dict) -> dict:
    started = time.perf_counter()
    root = job_dir(job_id)
    state = {
        "job_id": job_id,
        "status": "running",
        "message": "Preparing isolated job assets",
        "spec": spec,
        "started_unix": int(time.time()),
    }
    save_state(job_id, state)
    try:
        if cancelled(job_id):
            raise JobSpecError("cancelled")
        prepare_job_assets(root)
        order_path = root / "order.json"
        write_json(order_path, spec)
        voice_dir = root / "voice"
        state["message"] = "Synthesizing narration"
        save_state(job_id, state)
        synthesize_voice(spec["lines"], voice_dir)
        spec = dict(spec)
        spec["lines"] = fit_line_starts(spec["lines"], voice_dir)
        write_json(order_path, spec)
        state["spec"] = spec
        if cancelled(job_id):
            raise JobSpecError("cancelled")
        env = os.environ.copy()
        env.update(
            {
                "CRYSTAL30_ROOT": str(root),
                "CRYSTAL30_WORK": str(root / "work"),
                "CRYSTAL30_VOICE": str(voice_dir),
                "CRYSTAL30_ORDER_PATH": str(order_path),
                "CRYSTAL30_ISOLATED": "1",
                "CRYSTAL30_REPO_DELIVER": str(root / "deliver"),
            }
        )
        process = subprocess.Popen(
            ["python3", str(PRODUCE)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        state["pid"] = process.pid
        save_state(job_id, state)
        log_path = root / "deliver" / "produce.log"
        lines: list[str] = []
        assert process.stdout is not None
        for line in process.stdout:
            lines.append(line)
            if cancelled(job_id):
                kill_job_tree(process.pid)
                raise JobSpecError("cancelled")
            progress = read_json(root / "deliver" / "production-progress.json")
            if progress:
                state["progress"] = progress
                state["stage"] = progress.get("stage")
                state["percent"] = progress.get("percent")
                state["elapsed_seconds"] = progress.get("elapsed_seconds")
                state["message"] = progress.get("message") or state["message"]
                save_state(job_id, state)
        code = process.wait()
        log_path.write_text("".join(lines[-400:]), encoding="utf-8")
        if cancelled(job_id):
            raise JobSpecError("cancelled")
        if code != 0:
            raise JobSpecError(f"produce failed with exit {code}")
        commercial = root / "deliver" / "crystal-product-commercial-30s.mp4"
        if not commercial.exists():
            raise JobSpecError("commercial was not delivered")
        # The approved review cut must remain untouched.
        if APPROVED_COMMERCIAL.exists() and sha256(APPROVED_COMMERCIAL) != APPROVED_SHA256:
            raise JobSpecError("approved review commercial hash changed")
        summary = read_json(root / "deliver" / "compose-summary.json") or {}
        state.update(
            {
                "status": "complete",
                "message": "Playable commercial ready",
                "elapsed_seconds": round(time.perf_counter() - started, 2),
                "commercial": str(commercial),
                "commercial_sha256": sha256(commercial),
                "video_url": f"/jobs/{job_id}/crystal-product-commercial-30s.mp4",
                "cta_url": spec["cta_url"],
                "compose_summary": summary,
                "approved_commercial_preserved": True,
            }
        )
    except Exception as error:  # noqa: BLE001
        status = "cancelled" if str(error) == "cancelled" or cancelled(job_id) else "failed"
        state.update(
            {
                "status": status,
                "message": str(error),
                "error": str(error),
                "elapsed_seconds": round(time.perf_counter() - started, 2),
            }
        )
    save_state(job_id, state)
    return state


def create_and_validate(payload: dict) -> dict:
    return validate_job_spec(payload)


def capability_report() -> dict:
    return {"capabilities": CAPABILITIES, "paid_generation": False, "release_stop": True}
