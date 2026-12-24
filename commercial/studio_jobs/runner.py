#!/usr/bin/env python3
"""Independent Creative Studio job runner.

Each job gets its own directory, state, cache, and deliverables. The runner
does not call Cursor, ChatGPT, or paid generation. Cancellation is durable.
"""

from __future__ import annotations

import fcntl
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

REPO = Path(__file__).resolve().parents[2]
PRODUCE = REPO / "commercial/crystal-30s/produce_commercial.py"
def _crystal_demo_assets() -> Path:
    configured = os.environ.get("CRYSTAL30_SOURCE_ASSETS", "").strip()
    candidates = []
    if configured:
        candidates.append(Path(configured))
    candidates.extend(
        [
            Path("/opt/cursor/artifacts/crystal-30s-continuous"),
            REPO / "commercial" / "crystal-assets",
        ]
    )
    required = ("recovered", "screens", "mattes", "voice-v5")
    for candidate in candidates:
        if all((candidate / name).exists() for name in required):
            return candidate
    return candidates[0]


SOURCE_ASSETS = _crystal_demo_assets()
JOBS_ROOT = Path(os.environ.get("STUDIO_JOBS_ROOT", "").strip() or (Path.home() / ".amicor" / "studio" / "demo-jobs"))
APPROVED_COMMERCIAL = REPO / "commercial/crystal-30s/deliver/crystal-product-commercial-30s.mp4"
APPROVED_SHA256 = "727d10f7e884afdb260b29492e352caaa7162a6a3ba0f1e33f0c2250047ff976"
PRODUCER_MARKER = "produce_commercial.py"
_LOCK_FH = None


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


def _merge_producer_identity(target: dict, source: dict | None) -> None:
    if not source:
        return
    source_pid = source.get("pid")
    target_pid = target.get("pid")
    if target_pid is None and isinstance(source_pid, int):
        target["pid"] = source_pid
        target_pid = source_pid
    if (
        target.get("pid_starttime") is None
        and isinstance(source.get("pid_starttime"), int)
        and target_pid in {None, source_pid}
    ):
        target["pid_starttime"] = source["pid_starttime"]
        if target.get("pid") is None and isinstance(source_pid, int):
            target["pid"] = source_pid


def save_state(job_id: str, payload: dict) -> None:
    payload = dict(payload)
    lock_path = job_dir(job_id) / ".state.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        existing = load_state(job_id)
        # A cancel write must stay terminal. Later progress saves cannot revive it,
        # but they may still record the producer identity needed for safe cleanup.
        if (
            existing
            and existing.get("status") == "cancelled"
            and payload.get("status") != "cancelled"
        ):
            merged = dict(existing)
            _merge_producer_identity(merged, payload)
            if merged != existing:
                merged["job_id"] = job_id
                merged["updated_unix"] = int(time.time())
                write_json(state_path(job_id), merged)
            return
        if payload.get("status") == "cancelled":
            _merge_producer_identity(payload, existing)
            if payload.get("started_unix") is None and existing and existing.get("started_unix") is not None:
                payload["started_unix"] = existing["started_unix"]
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
        source = SOURCE_ASSETS / name
        if not source.exists():
            raise JobSpecError(f"Crystal demo asset pack is missing {name}")
        link_or_copy(source, root / name)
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


async def _edge_save_rate(text: str, dest: Path, rate: str) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, "en-US-JennyNeural", rate=rate)
    await communicate.save(str(dest))


def synthesize_voice(
    lines: list[dict],
    voice_dir: Path,
    job_id: str | None = None,
    rate: str = "+0%",
) -> None:
    import asyncio

    voice_dir.mkdir(parents=True, exist_ok=True)
    voice_root = voice_dir.resolve()
    for row in lines:
        if job_id and cancelled(job_id):
            raise JobSpecError("cancelled")
        name = row["name"]
        mp3 = (voice_dir / f"{name}.mp3").resolve()
        wav = (voice_dir / f"{name}.wav").resolve()
        if voice_root not in mp3.parents or voice_root not in wav.parents:
            raise JobSpecError(f"line name escaped voice directory: {name}")
        asyncio.run(_edge_save_rate(row.get("spoken") or row["text"], mp3, rate))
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


def pid_alive(pid: object) -> bool:
    if not isinstance(pid, int) or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def producer_starttime(pid: int) -> int | None:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        return None
    close = stat.rfind(")")
    if close < 0:
        return None
    fields = stat[close + 2 :].split()
    if len(fields) < 20:
        return None
    try:
        return int(fields[19])
    except ValueError:
        return None


def producer_cmdline(pid: int) -> str:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return ""
    return raw.replace(b"\0", b" ").decode("utf-8", "replace")


def producer_identity(pid: int) -> dict | None:
    if not pid_alive(pid):
        return None
    starttime = producer_starttime(pid)
    cmdline = producer_cmdline(pid)
    if starttime is None or PRODUCER_MARKER not in cmdline:
        return None
    return {"pid": pid, "pid_starttime": starttime, "pid_cmdline": cmdline.strip()}


def producer_matches(state: dict) -> bool:
    pid = state.get("pid")
    if not isinstance(pid, int) or pid <= 1 or pid == os.getpid():
        return False
    identity = producer_identity(pid)
    if not identity:
        return False
    recorded = state.get("pid_starttime")
    if isinstance(recorded, int) and recorded != identity["pid_starttime"]:
        return False
    return True


def kill_job_tree(pid: int, state: dict | None = None) -> None:
    if not isinstance(pid, int) or pid <= 1 or pid == os.getpid():
        return
    if state is not None and not producer_matches(state):
        return
    if state is None and not producer_matches({"pid": pid}):
        return
    try:
        pgid = os.getpgid(pid)
    except OSError:
        return
    # Never signal this server's own process group.
    if pgid == os.getpgid(0):
        targets = (("pid", pid),)
    else:
        targets = (("pgid", pgid), ("pid", pid))
    for kind, value in targets:
        try:
            if kind == "pgid":
                os.killpg(value, signal.SIGTERM)
            else:
                os.kill(value, signal.SIGTERM)
            break
        except OSError:
            continue
    deadline = time.time() + 2.0
    while time.time() < deadline and pid_alive(pid):
        time.sleep(0.05)
    check = state if state is not None else {"pid": pid}
    if pid_alive(pid) and producer_matches(check):
        try:
            if pgid != os.getpgid(0):
                os.killpg(pgid, signal.SIGKILL)
            else:
                os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def customer_wait_seconds(state: dict) -> float | None:
    started = state.get("started_unix")
    if not isinstance(started, (int, float)):
        return None
    return round(max(0.0, time.time() - float(started)), 2)


def find_job_producer(job_id: str) -> dict | None:
    needle = f"CRYSTAL30_JOB_ID={job_id}".encode("utf-8")
    proc = Path("/proc")
    if not proc.exists():
        return None
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        identity = producer_identity(pid)
        if not identity:
            continue
        try:
            environ = (entry / "environ").read_bytes().split(b"\0")
        except OSError:
            continue
        if needle in environ:
            return identity
    return None


def reap_job_producer(job_id: str, state: dict) -> None:
    pid = state.get("pid")
    if isinstance(pid, int) and pid > 1 and producer_matches(state):
        kill_job_tree(pid, state)
        return
    identity = find_job_producer(job_id)
    if identity:
        kill_job_tree(int(identity["pid"]), identity)


def request_cancel(job_id: str) -> dict:
    state = load_state(job_id) or {"job_id": job_id}
    if state.get("status") in {"complete", "failed", "cancelled"}:
        reap_job_producer(job_id, state)
        return state
    cancel_path(job_id).parent.mkdir(parents=True, exist_ok=True)
    cancel_path(job_id).write_text("cancel\n", encoding="utf-8")
    reap_job_producer(job_id, state)
    waited = customer_wait_seconds(state)
    state.update(
        {
            "status": "cancelled",
            "message": "Cancellation requested",
            "elapsed_seconds": waited if waited is not None else state.get("elapsed_seconds"),
        }
    )
    save_state(job_id, state)
    return state


def stop_active_jobs() -> None:
    if not JOBS_ROOT.exists():
        return
    for state_file in JOBS_ROOT.glob("*/state.json"):
        state = read_json(state_file)
        if not state:
            continue
        job_id = state_file.parent.name
        try:
            if state.get("status") in {"queued", "running"}:
                request_cancel(job_id)
            elif state.get("status") == "cancelled":
                reap_job_producer(job_id, state)
        except Exception:
            continue


def acquire_jobs_lock() -> None:
    global _LOCK_FH
    JOBS_ROOT.mkdir(parents=True, exist_ok=True)
    handle = open(JOBS_ROOT / ".server.lock", "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        handle.close()
        raise SystemExit("another isolated studio server already owns the job runner") from error
    handle.seek(0)
    handle.truncate()
    handle.write(f"{os.getpid()}\n")
    handle.flush()
    _LOCK_FH = handle


def recover_stale_jobs() -> None:
    JOBS_ROOT.mkdir(parents=True, exist_ok=True)
    for state_file in JOBS_ROOT.glob("*/state.json"):
        state = read_json(state_file)
        if not state:
            continue
        job_id = state_file.parent.name
        if state.get("status") == "cancelled":
            reap_job_producer(job_id, state)
            continue
        if state.get("status") not in {"queued", "running"}:
            continue
        reap_job_producer(job_id, state)
        waited = customer_wait_seconds(state)
        update = {
            "status": "failed",
            "message": "Job interrupted by server restart",
            "error": "interrupted",
        }
        if waited is not None:
            update["elapsed_seconds"] = waited
        state.update(update)
        save_state(job_id, state)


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
        if not state or state.get("status") not in {"queued", "running"}:
            continue
        # Queued jobs and narration synthesis have no producer pid yet.
        if not state.get("pid") or producer_matches(state):
            return True
    return False


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_job(job_id: str, spec: dict) -> dict:
    if str(spec.get("job_kind") or "") == "studio_production":
        return _run_studio_job(job_id, spec)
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
        from commercial.independent_worker.readiness import commercial_blockers

        blockers = commercial_blockers()
        if blockers:
            raise JobSpecError("commercial production is not ready: " + "; ".join(blockers))
        prepare_job_assets(root)
        order_path = root / "order.json"
        write_json(order_path, spec)
        voice_dir = root / "voice"
        state["message"] = "Synthesizing narration"
        save_state(job_id, state)
        synthesize_voice(spec["lines"], voice_dir, job_id, str(spec.get("narration_rate") or "+0%"))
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
                "CRYSTAL30_JOB_ID": job_id,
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
        # Record the pid before identity polling so shutdown can still find it.
        state["pid"] = process.pid
        save_state(job_id, state)
        identity = None
        for _ in range(20):
            identity = producer_identity(process.pid)
            if identity:
                break
            time.sleep(0.05)
        if identity and identity.get("pid_starttime") is not None:
            state["pid_starttime"] = identity["pid_starttime"]
            save_state(job_id, state)
        log_path = root / "deliver" / "produce.log"
        lines: list[str] = []
        assert process.stdout is not None
        for line in process.stdout:
            lines.append(line)
            if cancelled(job_id):
                kill_job_tree(process.pid, state)
                raise JobSpecError("cancelled")
            progress = read_json(root / "deliver" / "production-progress.json")
            if progress:
                state["progress"] = progress
                state["stage"] = progress.get("stage")
                state["percent"] = progress.get("percent")
                # Keep customer wait separate from the producer timer.
                waited = customer_wait_seconds(state)
                if waited is not None:
                    state["elapsed_seconds"] = waited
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


def _run_studio_job(job_id: str, spec: dict) -> dict:
    from commercial.production.engine import ProductionError
    from commercial.production.studio_job import render_studio_job

    started = time.perf_counter()
    root = job_dir(job_id)
    state = {
        "job_id": job_id,
        "status": "running",
        "message": "Running general studio production",
        "spec": {key: value for key, value in spec.items() if key != "records"},
        "started_unix": int(time.time()),
    }
    save_state(job_id, state)
    try:
        if cancelled(job_id):
            raise JobSpecError("cancelled")
        produced = render_studio_job(spec, root / "deliver")
        state.update(
            {
                "status": "complete",
                "message": "Playable studio commercial ready",
                "elapsed_seconds": round(time.perf_counter() - started, 2),
                "commercial": produced["commercial"],
                "commercial_sha256": produced["sha256"],
                "video_url": f"/jobs/{job_id}/commercial.mp4",
                "cache_hit": produced.get("cache_hit"),
                "timings": produced.get("timings"),
                "crystal_footage_used": False,
                "public_release_approved": False,
            }
        )
    except (ProductionError, JobSpecError, Exception) as error:  # noqa: BLE001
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
