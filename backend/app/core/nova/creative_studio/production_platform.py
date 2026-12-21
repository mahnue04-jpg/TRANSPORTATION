"""Shared Creative Studio production platform.

Ten divisions share one workspace, job registry, rights gate, and spend ceiling.
Offline scripts, storyboards, local narration, and original instrumentals are
real. Paid generation, genuine singing, and public sale stay blocked unless
separately authorized. Spoken text-to-speech is not singing.
"""

from __future__ import annotations

import contextvars
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.drama import drama_identity_continuity
from app.core.nova.creative_studio.local_voice import (
    piper_bin,
    synthesize_local_voice,
    voice_root,
)
from app.core.nova.creative_studio.local_composition import (
    capability_inventory,
    compose_controlled_score,
    compose_original_effect,
)
from app.core.nova.creative_studio.offline_release import (
    ORIGINAL_SCORE_ID,
    compose_original_instrumental,
    full_length_production_plan,
    original_instrumental_rights,
    stripe_test_presence,
)
from app.core.nova.creative_studio.pipeline_verify import _ffmpeg_bin, _probe_seconds
from app.core.nova.creative_studio.pronunciation import apply_pronunciation, caption_keeps_brand
from app.core.nova.creative_studio.safety import BLOCK, screen_creative_text
from app.core.nova.creative_studio.walking_presenter import synthesize_female_narration

DIVISIONS = (
    "commercial",
    "drama",
    "cartoon",
    "kids_movie",
    "movie",
    "music",
    "music_video",
    "soundtrack",
    "voice",
    "editing",
)

FORMATS = {
    "9:16": {"width": 1080, "height": 1920, "label": "vertical"},
    "16:9": {"width": 1920, "height": 1080, "label": "landscape"},
    "1:1": {"width": 1080, "height": 1080, "label": "square"},
}

GENRES = (
    "gospel",
    "afrobeats",
    "rnb",
    "hip-hop",
    "reggae",
    "jazz",
    "pop",
)

FEMALE_VOICE = "en_US-ljspeech-medium"
MALE_VOICE = "en_US-norman-medium"

_LOCK = threading.RLock()
_PERSIST_ON_LOAD = True
_PROJECTS: dict[str, dict[str, Any]] = {}
_JOBS: dict[str, dict[str, Any]] = {}
_IDEMPOTENCY: dict[str, str] = {}
_PENDING: dict[str, threading.Event] = {}
_LOADED = False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def platform_root() -> Path:
    configured = str(os.getenv("NOVA_CREATIVE_PLATFORM_DIR") or "").strip()
    if configured:
        return Path(configured)
    if os.getenv("PYTEST_CURRENT_TEST"):
        return Path(tempfile.gettempdir()) / "amicor-creative-platform-pytest"
    return Path(__file__).resolve().parents[4] / "data" / "nova-creative-platform"


def _store_path() -> Path:
    return platform_root() / "workspace.json"


def _workspace_lock_path() -> Path:
    root = platform_root()
    root.mkdir(parents=True, exist_ok=True)
    return root / "workspace.lock"


_FILE_GUARD = threading.local()


class _WorkspaceFileLock:
    """Serialize workspace.json writers across processes and threads."""

    def __enter__(self) -> "_WorkspaceFileLock":
        depth = int(getattr(_FILE_GUARD, "depth", 0) or 0)
        if depth:
            _FILE_GUARD.depth = depth + 1
            return self
        handle = open(_workspace_lock_path(), "a+", encoding="utf-8")
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        _FILE_GUARD.handle = handle
        _FILE_GUARD.depth = 1
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        depth = int(getattr(_FILE_GUARD, "depth", 1) or 1) - 1
        _FILE_GUARD.depth = depth
        if depth:
            return
        handle = getattr(_FILE_GUARD, "handle", None)
        _FILE_GUARD.handle = None
        if handle is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()


def _reload_workspace_locked(*, persist: bool) -> None:
    global _LOADED, _PERSIST_ON_LOAD
    _PROJECTS.clear()
    _JOBS.clear()
    _IDEMPOTENCY.clear()
    _LOADED = False
    previous = _PERSIST_ON_LOAD
    _PERSIST_ON_LOAD = persist
    try:
        _load_locked()
    finally:
        _PERSIST_ON_LOAD = previous


def _persist_locked() -> None:
    root = platform_root()
    root.mkdir(parents=True, exist_ok=True)
    payload = {"projects": _PROJECTS, "jobs": _JOBS, "idempotency": _IDEMPOTENCY}
    tmp = _store_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(_store_path())


def _load_locked() -> None:
    global _LOADED
    if _LOADED:
        return
    path = _store_path()
    if path.is_file():
        payload = json.loads(path.read_text(encoding="utf-8"))
        _PROJECTS.update(payload.get("projects") or {})
        _JOBS.update(payload.get("jobs") or {})
        _IDEMPOTENCY.update(payload.get("idempotency") or {})
        _interrupt_stale_jobs_locked()
    _LOADED = True


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _interrupt_stale_jobs_locked() -> None:
    """Interrupt a running job only when its worker process is gone."""
    changed = False
    for job in _JOBS.values():
        if job.get("status") != "running":
            continue
        try:
            worker_pid = int(job.get("worker_pid") or 0)
        except (TypeError, ValueError):
            worker_pid = 0
        if _pid_alive(worker_pid):
            continue
        job["status"] = "interrupted"
        job["interrupt_note"] = "The worker process ended before this job finished."
        changed = True
    for key, value in list(_IDEMPOTENCY.items()):
        if value == "pending":
            match = next(
                (
                    job
                    for job in _JOBS.values()
                    if f"{job.get('owner_id')}:{job.get('project_id')}:{job.get('idempotency_key')}" == key
                ),
                None,
            )
            if match is None:
                _IDEMPOTENCY.pop(key, None)
            else:
                _IDEMPOTENCY[key] = match["id"]
            changed = True
    if changed and _store_path().parent.exists() and _PERSIST_ON_LOAD:
        _persist_locked()


def reset_production_platform_for_tests() -> None:
    global _LOADED
    with _LOCK:
        _PROJECTS.clear()
        _JOBS.clear()
        _IDEMPOTENCY.clear()
        _PENDING.clear()
        root = platform_root()
        if root.exists():
            shutil.rmtree(root)
        _LOADED = True


def forget_production_platform_memory() -> None:
    """Drop in-memory state so the next read recovers the saved workspace."""
    global _LOADED
    with _LOCK:
        _PROJECTS.clear()
        _JOBS.clear()
        _IDEMPOTENCY.clear()
        _PENDING.clear()
        _LOADED = False


def division_catalog() -> list[dict[str, Any]]:
    return [
        {
            "id": "commercial",
            "name": "Commercial Studio",
            "status": "partial",
            "working": [
                "Approved five-second walking-and-talking artifact",
                "15/30/60 offline storyboards, local narration, captions, and CTA planning",
                "Duration-specific offline commercial previews that do not replace the preserved 15-second file",
                "Narration-only rights gate",
            ],
            "preview_or_simulation": [
                "Local 15/30/60 scene-card previews",
                "Generated 15-second narration-only commercial awaiting owner review",
            ],
            "provider_dependent": ["Genuine full-length walking, gestures, and lip sync"],
            "formats": list(FORMATS),
        },
        {
            "id": "drama",
            "name": "Drama Studio",
            "status": "partial",
            "working": [
                "Two-character script and identity continuity",
                "Separate local female and male dialogue audio",
                "Dialogue captions",
            ],
            "preview_or_simulation": ["Dialogue timing plan"],
            "provider_dependent": ["Multi-character performance video and verified dialogue lip sync"],
        },
        {
            "id": "cartoon",
            "name": "Cartoon Studio",
            "status": "partial",
            "working": ["Cartoon identity lock, storyboard, and local character narration"],
            "preview_or_simulation": ["Cartoon still review artifacts"],
            "provider_dependent": ["Consistent 2D/3D episode animation"],
        },
        {
            "id": "kids_movie",
            "name": "Kids Movie Studio",
            "status": "gated",
            "working": [
                "Age-band planning, parental review hold, and child-data refusal",
                "Multi-scene story outline and local narration after parental review",
            ],
            "preview_or_simulation": ["Story outline and narration preview"],
            "provider_dependent": ["Animated children's scenes"],
        },
        {
            "id": "movie",
            "name": "Movie Studio",
            "status": "partial",
            "working": ["Storyboard, shot list, scene continuity records, and resumable local jobs"],
            "preview_or_simulation": ["Shot plan and local narration assembly"],
            "provider_dependent": ["Multi-scene cinematic rendering"],
        },
        {
            "id": "music",
            "name": "Music Studio",
            "status": "partial",
            "working": [
                "Song structure planning",
                "Original local instrumental WAV and MP3 export",
            ],
            "preview_or_simulation": ["Lyrics, tempo, key, and arrangement plan"],
            "provider_dependent": ["Genuine singing. Spoken text-to-speech is not singing."],
        },
        {
            "id": "music_video",
            "name": "Music Video Studio",
            "status": "partial",
            "working": ["Lyric timing against a local instrumental and performer-continuity plan"],
            "preview_or_simulation": ["Lyric sheet"],
            "provider_dependent": ["Singing performance, dance, and music-synced picture"],
        },
        {
            "id": "soundtrack",
            "name": "Soundtrack Studio",
            "status": "working_local",
            "working": [
                "Original instrumental composition with authorship, license, checksum, and fades",
            ],
            "preview_or_simulation": ["Synthetic test tones remain uncleared"],
            "provider_dependent": [],
        },
        {
            "id": "voice",
            "name": "Voice and Recording Studio",
            "status": "partial",
            "working": [
                "Local female and male Piper narration",
                "AMICOR pronunciation, speed control, and loudness normalization",
                "Owner consent workflow",
            ],
            "preview_or_simulation": [],
            "provider_dependent": ["Multilingual commercial voices beyond the installed English pair"],
        },
        {
            "id": "editing",
            "name": "Editing and Mastering Studio",
            "status": "partial",
            "working": [
                "Timeline plan, local audio sequence, caption files, and secure owner playback",
                "Local assembly of stored project video, dialogue, and captions",
            ],
            "preview_or_simulation": ["Local preview exports"],
            "provider_dependent": [],
        },
    ]


def provider_capability_registry() -> list[dict[str, Any]]:
    return [
        {"id": "piper-local", "kind": "voice", "billable": False, "available_when_installed": True, "singing": False},
        {"id": "local-original-instrumental", "kind": "music", "billable": False, "available_when_installed": True, "singing": False},
        {"id": "kling-v3", "kind": "motion", "billable": True, "owner_authorization_required": True},
        {"id": "kling-lipsync", "kind": "lipsync", "billable": True, "owner_authorization_required": True},
        {
            "id": "singing-provider",
            "kind": "singing",
            "billable": True,
            "available": False,
            "dependency": "No authorized singing provider is connected.",
        },
    ]


def revenue_pathway_status() -> dict[str, Any]:
    """Prepare the first-customer path without enabling sales or LIVE payments."""
    stripe = stripe_test_presence()
    return {
        "moneymaker_introductory_price_usd": 29.0,
        "studio_checkout_price_usd": 49.0,
        "price_change_authorized": False,
        "sales_enabled": False,
        "live_payments": False,
        "stripe_test_values_present": bool(stripe.get("secret_present") and stripe.get("publishable_present")),
        "real_test_checkout_available": stripe.get("real_test_checkout_available") is True,
        "actual_revenue_usd": 0.0,
        "simulated_payments_are_revenue": False,
        "blocker": (
            "Stripe TEST secret values are not present in this runtime."
            if not stripe.get("real_test_checkout_available")
            else "Owner approval is still required before any customer charge."
        ),
    }


def production_cost_estimates() -> dict[str, Any]:
    plan = full_length_production_plan()
    return {
        "local_audio_usd": 0.0,
        "paid_generation": False,
        "commercial_quotes": [
            {
                "duration_seconds": row["duration_seconds"],
                "total_usd": row["total_usd"],
                "execute": False,
            }
            for row in plan["options"]
        ],
        "customer_price_usd": 49.0,
        "estimated_margin_note": "Planning remainder is not verified revenue.",
        "actual_revenue_usd": 0.0,
    }


_RENDER_DIR: contextvars.ContextVar[Path | None] = contextvars.ContextVar("creative_render_dir", default=None)


def _project_dir(project_id: str) -> Path:
    staged = _RENDER_DIR.get()
    path = staged if staged is not None else platform_root() / "projects" / project_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _commit_staged_project(project_id: str, staged: Path, unchanged: dict[str, str]) -> None:
    dest = platform_root() / "projects" / project_id
    dest.mkdir(parents=True, exist_ok=True)
    if not staged.is_dir():
        return
    for item in staged.iterdir():
        if not item.is_file():
            continue
        digest = _sha256(item)
        if unchanged.get(item.name) == digest:
            continue
        shutil.copy2(item, dest / item.name)
    shutil.rmtree(staged, ignore_errors=True)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _register_asset(project: dict[str, Any], *, kind: str, path: Path, label: str) -> dict[str, Any]:
    versions = [row for row in project.get("assets") or [] if row.get("label") == label]
    asset = {
        "id": uuid.uuid4().hex,
        "kind": kind,
        "label": label,
        "version": len(versions) + 1,
        "filename": path.name,
        "sha256": _sha256(path),
        "bytes": path.stat().st_size,
        "created_at": _now(),
        "public_url": None,
    }
    project.setdefault("assets", []).append(asset)
    return asset


def presenter_generation_restriction() -> dict[str, Any]:
    """Customer-facing block. Previews are not completed presenter commercials."""
    from app.core.nova.creative_studio.presenter_engine import detect_presenter_capabilities

    capabilities = detect_presenter_capabilities()
    return {
        "presenter": "Crystal",
        "presenter_generation_available": False,
        "continuous_performance_blocked": True,
        "preview_is_completed_presenter_commercial": False,
        "paid_generation": False,
        "capabilities": capabilities,
        "customer_message": (
            "Crystal continuous presenter generation is blocked until a suitable local runtime is available. "
            "Offline files are previews, not completed presenter commercials."
        ),
    }


def create_workspace_project(
    owner_id: str,
    *,
    division: str,
    title: str,
    output_format: str = "9:16",
    duration_seconds: int | None = None,
) -> dict[str, Any]:
    if division not in DIVISIONS:
        raise ValueError("Choose one Creative Studio division.")
    if output_format not in FORMATS:
        raise ValueError("Choose vertical, landscape, or square output.")
    duration = None
    if division == "commercial":
        duration = int(duration_seconds or 15)
        if duration not in {15, 30, 60}:
            raise ValueError("Commercial duration must be 15, 30, or 60 seconds.")
    elif duration_seconds is not None:
        raise ValueError("Duration selection applies to commercial projects.")
    project_id = uuid.uuid4().hex
    record = {
        "id": project_id,
        "owner_id": str(owner_id),
        "division": division,
        "title": str(title or "").strip() or division,
        "format": output_format,
        "format_pixels": FORMATS[output_format],
        "duration_seconds": duration,
        "status": "draft",
        "script": "",
        "storyboard": [],
        "characters": [],
        "assets": [],
        "revision": 1,
        "preview_review": None,
        "created_at": _now(),
        "updated_at": _now(),
        "paid_generation": False,
        "publish_ready": False,
        "presenter_commercial_complete": False,
    }
    with _LOCK:
        _load_locked()
        _PROJECTS[project_id] = record
        _persist_locked()
    return dict(record)


def get_workspace_project(owner_id: str, project_id: str) -> dict[str, Any]:
    with _LOCK:
        _load_locked()
        record = _PROJECTS.get(project_id)
        if not record or record["owner_id"] != str(owner_id):
            raise KeyError("Project not found.")
        return json.loads(json.dumps(record))


def list_workspace_projects(owner_id: str) -> list[dict[str, Any]]:
    with _LOCK:
        _load_locked()
        rows = [json.loads(json.dumps(row)) for row in _PROJECTS.values() if row["owner_id"] == str(owner_id)]
    rows.sort(key=lambda row: row.get("updated_at") or "", reverse=True)
    return rows


def save_project_script(owner_id: str, project_id: str, script: str) -> dict[str, Any]:
    text = str(script or "").strip()
    if not text:
        raise ValueError("A script is required.")
    screening = screen_creative_text(text)
    if screening.get("decision") == BLOCK or screening.get("status") == BLOCK:
        raise ValueError("This script is blocked by the safety screen.")
    with _LOCK:
        _load_locked()
        record = _PROJECTS.get(project_id)
        if not record or record["owner_id"] != str(owner_id):
            raise KeyError("Project not found.")
        record["script"] = text
        record["status"] = "script_ready"
        record["preview_review"] = None
        record["publish_ready"] = False
        record["presenter_commercial_complete"] = False
        record["updated_at"] = _now()
        _persist_locked()
        return json.loads(json.dumps(record))


def save_project_storyboard(owner_id: str, project_id: str, scenes: list[Any]) -> dict[str, Any]:
    lines: list[str] = []
    for scene in scenes or []:
        if isinstance(scene, dict):
            text = str(scene.get("action") or scene.get("text") or "").strip()
        else:
            text = str(scene or "").strip()
        if text:
            lines.append(text)
    if len(lines) < 2:
        raise ValueError("A storyboard needs at least two scenes.")
    screening = screen_creative_text("\n".join(lines))
    if screening.get("decision") == BLOCK or screening.get("status") == BLOCK:
        raise ValueError("This storyboard is blocked by the safety screen.")
    with _LOCK:
        _load_locked()
        record = _PROJECTS.get(project_id)
        if not record or record["owner_id"] != str(owner_id):
            raise KeyError("Project not found.")
        camera = "scene-card preview; continuous presenter blocked" if record.get("division") == "commercial" else "locked continuity shot"
        record["storyboard"] = _storyboard_from_lines(lines, camera=camera)
        record["status"] = "storyboard_ready"
        record["preview_review"] = None
        record["publish_ready"] = False
        record["presenter_commercial_complete"] = False
        record["updated_at"] = _now()
        _persist_locked()
        return json.loads(json.dumps(record))


def review_project_preview(owner_id: str, project_id: str, *, decision: str, note: str = "") -> dict[str, Any]:
    choice = str(decision or "").strip().lower()
    if choice not in {"approve_preview", "request_revision"}:
        raise ValueError("Choose approve preview or request revision.")
    with _LOCK:
        _load_locked()
        record = _PROJECTS.get(project_id)
        if not record or record["owner_id"] != str(owner_id):
            raise KeyError("Project not found.")
        if not any(row.get("kind") == "video" for row in record.get("assets") or []):
            raise ValueError("A private video preview is required before review.")
        if choice == "request_revision":
            record["revision"] = int(record.get("revision") or 1) + 1
            record["status"] = "revision_requested"
        else:
            record["status"] = "preview_approved"
        record["preview_review"] = {
            "decision": choice,
            "note": str(note or "").strip()[:400],
            "reviewed_at": _now(),
            "preview_only": True,
            "presenter_commercial_complete": False,
        }
        record["publish_ready"] = False
        record["presenter_commercial_complete"] = False
        record["updated_at"] = _now()
        _persist_locked()
        saved = json.loads(json.dumps(record))
    saved["customer_restriction"] = presenter_generation_restriction()["customer_message"]
    return saved


def register_character(owner_id: str, project_id: str, character: dict[str, Any]) -> dict[str, Any]:
    name = str(character.get("name") or "").strip()
    appearance = str(character.get("appearance") or character.get("description") or "").strip()
    if not name or not appearance:
        raise ValueError("Each character needs a name and appearance.")
    identity = {
        "name": name,
        "appearance": appearance,
        "wardrobe": str(character.get("wardrobe") or "").strip(),
        "voice": str(character.get("voice") or FEMALE_VOICE).strip(),
    }
    identity["identity_key"] = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
    with _LOCK:
        _load_locked()
        record = _PROJECTS.get(project_id)
        if not record or record["owner_id"] != str(owner_id):
            raise KeyError("Project not found.")
        existing = [row for row in record.get("characters") or [] if row.get("name") == name]
        if existing and existing[0].get("identity_key") != identity["identity_key"]:
            raise ValueError("Character identity is locked for this project. Create a new versioned character name to change appearance.")
        if not existing:
            record.setdefault("characters", []).append(identity)
        record["updated_at"] = _now()
        _persist_locked()
        return identity


def _voice_ready(voice_id: str) -> bool:
    root = voice_root()
    return (
        piper_bin().is_file()
        and (root / f"{voice_id}.onnx").is_file()
        and (root / f"{voice_id}.onnx.json").is_file()
        and (root / f"{voice_id}.MODEL_CARD").is_file()
    )


def narrate_local(
    script: str,
    dest: Path,
    *,
    voice_id: str = FEMALE_VOICE,
    speed: float = 1.0,
) -> dict[str, Any]:
    text = str(script or "").strip()
    if not text:
        raise ValueError("Narration needs a script.")
    if voice_id not in {FEMALE_VOICE, MALE_VOICE}:
        raise ValueError("Choose the installed female or male local voice.")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    pronounced = apply_pronunciation(text)
    if "AMICOR" in pronounced["caption_script"] and not caption_keeps_brand(pronounced["caption_script"]):
        raise ValueError("Captions must keep AMICOR.")
    if _voice_ready(voice_id):
        generated = synthesize_local_voice(text, dest, voice_id=voice_id, speed=speed)
        generated["commercial_voice"] = True
        generated["singing"] = False
        return generated
    if os.getenv("PYTEST_CURRENT_TEST"):
        fallback = synthesize_female_narration(text, dest)
        fallback["voice"] = voice_id
        fallback["singing"] = False
        fallback["commercial_voice"] = False
        return fallback
    raise ValueError("The local voice engine is not installed. Network speech is not used.")


def _export_mp3(wav_path: Path) -> Path | None:
    mp3 = wav_path.with_suffix(".mp3")
    run = subprocess.run(
        [_ffmpeg_bin(), "-y", "-i", str(wav_path), "-codec:a", "libmp3lame", "-q:a", "4", str(mp3)],
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    if run.returncode != 0 or not mp3.is_file():
        return None
    return mp3


def _fade_wav(source: Path, dest: Path, *, fade_seconds: float = 0.4) -> Path:
    duration = _probe_seconds(source)
    fade = min(float(fade_seconds), max(0.05, duration / 4 if duration else 0.4))
    start_out = max(0.0, duration - fade)
    run = subprocess.run(
        [
            _ffmpeg_bin(),
            "-y",
            "-i",
            str(source),
            "-af",
            f"afade=t=in:st=0:d={fade:.3f},afade=t=out:st={start_out:.3f}:d={fade:.3f}",
            str(dest),
        ],
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    if run.returncode != 0 or not dest.is_file():
        raise ValueError("Soundtrack fade failed.")
    return dest


def _concat_wavs(paths: list[Path], dest: Path, *, gap_seconds: float = 0.25) -> Path:
    if not paths:
        raise ValueError("Audio assembly needs at least one clip.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="amicor-concat-") as tmp:
        tmp_path = Path(tmp)
        normalized = []
        for index, source in enumerate(paths):
            wav = tmp_path / f"{index}.wav"
            run = subprocess.run(
                [_ffmpeg_bin(), "-y", "-i", str(source), "-ar", "24000", "-ac", "1", str(wav)],
                capture_output=True,
                text=True,
                timeout=40,
                check=False,
            )
            if run.returncode != 0 or not wav.is_file():
                raise ValueError("Audio clip could not be normalized for assembly.")
            normalized.append(wav)
            if gap_seconds > 0 and index < len(paths) - 1:
                silence = tmp_path / f"{index}-gap.wav"
                frames = int(24000 * gap_seconds)
                with wave.open(str(silence), "wb") as handle:
                    handle.setnchannels(1)
                    handle.setsampwidth(2)
                    handle.setframerate(24000)
                    handle.writeframes(b"\x00\x00" * frames)
                normalized.append(silence)
        manifest = tmp_path / "list.txt"
        manifest.write_text("".join(f"file '{path}'\n" for path in normalized), encoding="utf-8")
        run = subprocess.run(
            [_ffmpeg_bin(), "-y", "-f", "concat", "-safe", "0", "-i", str(manifest), "-c", "copy", str(dest)],
            capture_output=True,
            text=True,
            timeout=40,
            check=False,
        )
        if run.returncode != 0 or not dest.is_file():
            raise ValueError("Audio assembly failed.")
    return dest


def _srt_timestamp(seconds: float) -> str:
    millis = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(millis, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"


def _write_srt(cues: list[dict[str, Any]], dest: Path) -> Path:
    lines = []
    for index, cue in enumerate(cues, 1):
        lines.append(str(index))
        lines.append(f"{_srt_timestamp(float(cue['start']))} --> {_srt_timestamp(float(cue['end']))}")
        lines.append(str(cue["text"]))
        lines.append("")
    dest.write_text("\n".join(lines), encoding="utf-8")
    return dest


def _master_wav(source: Path, dest: Path) -> Path:
    run = subprocess.run(
        [
            _ffmpeg_bin(),
            "-y",
            "-i",
            str(source),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar",
            "24000",
            "-ac",
            "1",
            str(dest),
        ],
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    if run.returncode != 0 or not dest.is_file():
        raise ValueError("Audio mastering failed.")
    return dest


def compose_division_instrumental(
    path: Path,
    *,
    seconds: float = 8.0,
    mood: str = "steady",
    genre: str = "gospel",
    tempo_bpm: int = 96,
    musical_key: str = "C",
    rhythm: str = "straight",
    instruments: list[str] | None = None,
) -> dict[str, Any]:
    raw = Path(path).with_suffix(".raw.wav")
    record = compose_controlled_score(
        raw,
        seconds=seconds,
        genre=genre,
        tempo_bpm=tempo_bpm,
        musical_key=musical_key,
        rhythm=rhythm,
        instruments=instruments,
        mood=mood,
    )
    faded = _fade_wav(raw, Path(path).with_suffix(".fade.wav"))
    mastered = _master_wav(faded, Path(path))
    raw.unlink(missing_ok=True)
    faded.unlink(missing_ok=True)
    record["path"] = str(mastered)
    record["sha256"] = _sha256(mastered)
    record["mood"] = mood
    record["fade_seconds"] = 0.4
    record["mastered"] = True
    record["rights"] = original_instrumental_rights(record)
    record["test_tone"] = False
    sidecar = Path(path).with_suffix(".provenance.json")
    sidecar.write_text(json.dumps(record, indent=2), encoding="utf-8")
    mp3 = _export_mp3(mastered)
    if mp3:
        record["mp3_path"] = str(mp3)
        record["mp3_sha256"] = _sha256(mp3)
    return record


def _render_lyric_video(audio: Path, srt: Path, dest: Path, *, width: int, height: int) -> Path:
    duration = max(1.0, _probe_seconds(audio))
    run = subprocess.run(
        [
            _ffmpeg_bin(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x0f5c4c:s={width}x{height}:d={duration:.3f}",
            "-i",
            str(audio),
            "-vf",
            f"subtitles={srt}:force_style='FontSize=28,PrimaryColour=&H00FFFFFF&,Alignment=2'",
            "-shortest",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(dest),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if run.returncode != 0 or not dest.is_file() or dest.stat().st_size < 1000:
        raise ValueError("Lyric video render failed.")
    return dest


def _contained_project_file(project_id: str, filename: str) -> Path:
    work = _project_dir(project_id).resolve()
    path = (work / str(filename or "")).resolve()
    if path.parent != work or not path.is_file():
        raise ValueError("Editing refused a file outside the project workspace.")
    return path


def _hold_media_duration(source: Path, dest: Path, seconds: float) -> Path:
    current = _probe_seconds(source)
    target = max(float(seconds), current)
    video_pad = max(0.0, target - current)
    run = subprocess.run(
        [
            _ffmpeg_bin(),
            "-y",
            "-i",
            str(source),
            "-vf",
            f"tpad=stop_mode=clone:stop_duration={video_pad:.3f}",
            "-af",
            "apad",
            "-t",
            f"{target:.3f}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(dest),
        ],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    if run.returncode != 0 or not dest.is_file():
        raise ValueError("Commercial preview could not be held to the requested duration.")
    return dest


def _render_scene_preview(scenes: list[str], audio: Path, dest: Path, *, width: int, height: int) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    duration = max(1.0, _probe_seconds(audio))
    slot = duration / max(1, len(scenes))
    with tempfile.TemporaryDirectory(prefix="amicor-scenes-") as tmp:
        tmp_path = Path(tmp)
        clips = []
        font = ImageFont.load_default()
        for index, scene in enumerate(scenes, 1):
            image = Image.new("RGB", (width, height), (15, 92, 76))
            draw = ImageDraw.Draw(image)
            draw.text((36, height // 2), f"{index}. {scene[:80]}", fill="white", font=font)
            png = tmp_path / f"{index}.png"
            image.save(png)
            clip = tmp_path / f"{index}.mp4"
            run = subprocess.run(
                [
                    _ffmpeg_bin(),
                    "-y",
                    "-loop",
                    "1",
                    "-i",
                    str(png),
                    "-t",
                    f"{slot:.3f}",
                    "-vf",
                    f"scale={width}:{height}",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(clip),
                ],
                capture_output=True,
                text=True,
                timeout=40,
                check=False,
            )
            if run.returncode != 0 or not clip.is_file():
                raise ValueError("Scene preview card failed.")
            clips.append(clip)
        manifest = tmp_path / "list.txt"
        manifest.write_text("".join(f"file '{clip}'\n" for clip in clips), encoding="utf-8")
        silent = tmp_path / "silent.mp4"
        run = subprocess.run(
            [_ffmpeg_bin(), "-y", "-f", "concat", "-safe", "0", "-i", str(manifest), "-c", "copy", str(silent)],
            capture_output=True,
            text=True,
            timeout=40,
            check=False,
        )
        if run.returncode != 0 or not silent.is_file():
            raise ValueError("Scene preview assembly failed.")
        run = subprocess.run(
            [
                _ffmpeg_bin(),
                "-y",
                "-i",
                str(silent),
                "-i",
                str(audio),
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-shortest",
                "-movflags",
                "+faststart",
                str(dest),
            ],
            capture_output=True,
            text=True,
            timeout=40,
            check=False,
        )
        if run.returncode != 0 or not dest.is_file():
            raise ValueError("Scene preview audio mux failed.")
    return dest


def kids_safety_gate(story: str, *, age_band: str, parental_review: bool, collects_child_data: bool) -> dict[str, Any]:
    if collects_child_data:
        return {"allowed": False, "reason": "Kids Movie Studio does not collect child personal data."}
    if age_band not in {"3-5", "6-8", "9-12"}:
        return {"allowed": False, "reason": "Choose an age band of 3-5, 6-8, or 9-12."}
    screening = screen_creative_text(story)
    blocked = screening.get("decision") == BLOCK or screening.get("status") == BLOCK
    if blocked:
        return {"allowed": False, "reason": "The story failed the content safety screen.", "screening": screening}
    if not parental_review:
        return {
            "allowed": False,
            "reason": "Parental review is required before a children's story can proceed.",
            "parental_review_required": True,
        }
    return {"allowed": True, "age_band": age_band, "parental_review": True, "collects_child_data": False}


def music_production_plan(
    *,
    title: str,
    genre: str,
    lyrics: str,
    tempo_bpm: int = 96,
    musical_key: str = "C",
    request_singing: bool = False,
) -> dict[str, Any]:
    if genre not in GENRES:
        raise ValueError("Choose a listed genre.")
    if tempo_bpm < 60 or tempo_bpm > 180:
        raise ValueError("Tempo must be between 60 and 180 BPM.")
    sections = {"verse": "planned", "chorus": "planned", "hook": "planned"}
    return {
        "title": title,
        "genre": genre,
        "lyrics": lyrics,
        "tempo_bpm": tempo_bpm,
        "musical_key": musical_key,
        "sections": sections,
        "instrumental": "local_original_composition_available",
        "singing_requested": bool(request_singing),
        "singing_generated": False,
        "spoken_tts_is_not_singing": True,
        "singing_dependency": "Genuine singing requires a separately authorized singing provider.",
        "exports": ["wav", "mp3"],
        "paid_generation": False,
    }


def _storyboard_from_lines(lines: list[str], *, camera: str) -> list[dict[str, Any]]:
    board = []
    for index, line in enumerate(lines, 1):
        board.append(
            {
                "scene": index,
                "heading": f"Scene {index}",
                "action": line,
                "camera": camera,
                "continuity": "reuse locked character identity and wardrobe",
            }
        )
    return board


def plan_division_work(division: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    if division == "commercial":
        plan = full_length_production_plan()
        return {
            "division": division,
            "durations_seconds": [15, 30, 60],
            "formats": FORMATS,
            "production_plan": plan,
            "approved_presenter_preserved": True,
            "full_length_accepted": False,
            "fifteen_second_owner_accepted": False,
            "paid_generation": False,
        }
    if division == "kids_movie":
        gate = kids_safety_gate(
            str(body.get("story") or "A kind classroom adventure about sharing."),
            age_band=str(body.get("age_band") or "6-8"),
            parental_review=body.get("parental_review") is True,
            collects_child_data=body.get("collects_child_data") is True,
        )
        return {"division": division, "safety": gate, "paid_generation": False, "animated_scenes_generated": False}
    if division == "music":
        return music_production_plan(
            title=str(body.get("title") or "AMICOR original song plan"),
            genre=str(body.get("genre") or "gospel"),
            lyrics=str(body.get("lyrics") or "Original hook planned. Singing is not generated."),
            tempo_bpm=int(body.get("tempo_bpm") or 96),
            musical_key=str(body.get("musical_key") or "C"),
            request_singing=body.get("request_singing") is True,
        )
    if division == "soundtrack":
        return {
            "division": division,
            "score_id": ORIGINAL_SCORE_ID,
            "test_tones_cleared": False,
            "composition": "local_original_instrumental",
            "paid_generation": False,
        }
    if division == "voice":
        return {
            "division": division,
            "voices": [FEMALE_VOICE, MALE_VOICE],
            "pronunciation": {"caption": "AMICOR", "spoken": "Ah-mih-kor"},
            "owner_consent_required_for_human_voice": True,
            "impersonation_blocked": True,
            "multilingual_beyond_en_us": False,
            "paid_generation": False,
        }
    if division == "editing":
        return {
            "division": division,
            "timeline_tracks": ["video", "dialogue", "music", "effects", "captions"],
            "exports": ["mp4", "mp3", "wav"],
            "secure_mobile_playback": True,
            "paid_generation": False,
        }
    if division == "drama":
        return {
            "division": division,
            "characters_required": 2,
            "identity_continuity_required": True,
            "lip_sync_verified": False,
            "paid_generation": False,
            "rendered_performance": False,
        }
    if division == "cartoon":
        return {
            "division": division,
            "identity_lock_required": True,
            "storyboard_required": True,
            "animation_generated": False,
            "paid_generation": False,
        }
    if division == "movie":
        return {
            "division": division,
            "storyboard_required": True,
            "shot_planning": True,
            "resumable_jobs": True,
            "rendered_performance": False,
            "paid_generation": False,
        }
    if division == "music_video":
        return {
            "division": division,
            "lyric_timing": True,
            "singing_generated": False,
            "picture_generated": False,
            "paid_generation": False,
        }
    return {
        "division": division,
        "storyboard_required": True,
        "identity_continuity_required": True,
        "paid_generation": False,
        "rendered_performance": False,
        "note": "Planning is available. Genuine performance rendering stays provider-dependent and spend-gated.",
    }


def _produce_voice(project: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    if body.get("impersonate") is True or body.get("voice_clone") is True:
        raise ValueError("Unauthorized voice impersonation is blocked.")
    if body.get("human_recording") is True:
        if body.get("owner_consent") is not True or body.get("rights_attestation") is not True:
            raise ValueError("Human voice recording requires owner consent and a rights attestation.")
        return {
            "division": "voice",
            "human_recording_accepted": False,
            "reason": "Human recording intake is consent-gated. No upload was stored in this offline job.",
            "paid_generation": False,
        }
    script = str(body.get("script") or project.get("script") or "Welcome to AMICOR. Business work stays clear.")
    voice_id = str(body.get("voice_id") or FEMALE_VOICE)
    speed = float(body.get("speed") or 1.0)
    wav = _project_dir(project["id"]) / "narration.wav"
    generated = narrate_local(script, wav, voice_id=voice_id, speed=speed)
    asset = _register_asset(project, kind="audio", path=Path(generated["wav_path"]), label="narration")
    mp3 = _export_mp3(Path(generated["wav_path"]))
    mp3_asset = _register_asset(project, kind="audio", path=mp3, label="narration-mp3") if mp3 else None
    return {
        "division": "voice",
        "engine": generated.get("engine"),
        "voice": voice_id,
        "caption_script": generated.get("caption_script"),
        "spoken_script": generated.get("spoken_script"),
        "sha256": asset["sha256"],
        "asset": asset,
        "mp3_asset": mp3_asset,
        "singing": False,
        "commercial_voice": generated.get("commercial_voice", generated.get("license_status") == "GREEN"),
        "paid_generation": False,
    }


def _produce_soundtrack(project: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    seconds = float(body.get("seconds") or 8.0)
    mood = str(body.get("mood") or "steady")
    wav = _project_dir(project["id"]) / "soundtrack.wav"
    record = compose_division_instrumental(
        wav,
        seconds=seconds,
        mood=mood,
        genre=str(body.get("genre") or "gospel"),
        tempo_bpm=int(body.get("tempo_bpm") or 96),
        musical_key=str(body.get("musical_key") or "C"),
        rhythm=str(body.get("rhythm") or "straight"),
        instruments=body.get("instruments") if isinstance(body.get("instruments"), list) else None,
    )
    effect = compose_original_effect(_project_dir(project["id"]) / "effect-chime.wav", kind=str(body.get("effect") or "chime"))
    asset = _register_asset(project, kind="audio", path=wav, label="soundtrack")
    effect_asset = _register_asset(project, kind="audio", path=Path(effect["path"]), label="effect")
    return {
        "division": "soundtrack",
        "score": record,
        "asset": asset,
        "effect_asset": effect_asset,
        "test_tones_cleared": False,
        "rights_status": record["rights"]["status"],
        "paid_generation": False,
    }


def _produce_music(project: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    plan = music_production_plan(
        title=str(body.get("title") or project.get("title") or "AMICOR original song plan"),
        genre=str(body.get("genre") or "gospel"),
        lyrics=str(body.get("lyrics") or project.get("script") or "Original hook planned. Singing is not generated."),
        tempo_bpm=int(body.get("tempo_bpm") or 96),
        musical_key=str(body.get("musical_key") or "C"),
        request_singing=body.get("request_singing") is True,
    )
    soundtrack = _produce_soundtrack(
        project,
        {
            "seconds": body.get("seconds") or 8.0,
            "mood": plan["genre"],
            "genre": plan["genre"],
            "tempo_bpm": plan["tempo_bpm"],
            "musical_key": plan["musical_key"],
            "rhythm": body.get("rhythm") or "straight",
            "instruments": body.get("instruments"),
        },
    )
    plan.update(
        {
            "division": "music",
            "instrumental_asset": soundtrack["asset"],
            "instrumental_sha256": soundtrack["asset"]["sha256"],
            "rights_status": soundtrack["rights_status"],
            "mp3_exported": bool(soundtrack["score"].get("mp3_sha256")),
        }
    )
    return plan


def _drama_lines(body: dict[str, Any]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    characters = body.get("characters") or [
        {"name": "Maya", "appearance": "Adult hotel manager, cream suit, dark hair in a neat bun", "voice": FEMALE_VOICE},
        {"name": "Eli", "appearance": "Adult visitor, black coat over a charcoal suit, short dark hair", "voice": MALE_VOICE},
    ]
    if len(characters) != 2:
        raise ValueError("Drama production currently records exactly two characters.")
    cast = []
    for row in characters:
        name = str(row.get("name") or "").strip()
        appearance = str(row.get("appearance") or row.get("description") or "").strip()
        voice = str(row.get("voice") or "").strip()
        if voice not in {FEMALE_VOICE, MALE_VOICE}:
            voice = FEMALE_VOICE if not cast else MALE_VOICE
        if not name or not appearance:
            raise ValueError("Each drama character needs a name and appearance.")
        cast.append({"name": name, "description": appearance, "voice": voice, "appearance": appearance})
    if cast[0]["name"].casefold() == cast[1]["name"].casefold() or cast[0]["voice"] == cast[1]["voice"]:
        raise ValueError("Use different character names and different voices.")
    dialogue = str(
        body.get("dialogue")
        or "Maya: The night desk is closed.\nEli: Then who left the envelope?\nMaya: Someone who wanted you to find it."
    )
    by_name = {row["name"].casefold(): row for row in cast}
    lines = []
    for raw in dialogue.splitlines():
        if not raw.strip():
            continue
        speaker, separator, text = raw.partition(":")
        match = by_name.get(speaker.strip().casefold())
        if not separator or not match or not text.strip():
            raise ValueError("Use one Name: dialogue line per turn.")
        lines.append({"speaker": match["name"], "text": text.strip(), "voice": match["voice"]})
    if len(lines) < 2 or len({row["speaker"] for row in lines}) != 2:
        raise ValueError("Provide dialogue with both characters speaking.")
    return cast, lines


def _produce_drama(project: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    cast, lines = _drama_lines(body)
    work = _project_dir(project["id"])
    clips = []
    cues = []
    timeline = []
    cursor = 0.0
    for index, line in enumerate(lines, 1):
        wav = work / f"drama-{index}.wav"
        generated = narrate_local(line["text"], wav, voice_id=line["voice"], speed=float(body.get("speed") or 1.0))
        duration = float(generated.get("duration_seconds") or _probe_seconds(wav) or 1.0)
        clips.append(wav)
        caption = f"{line['speaker']}: {generated.get('caption_script') or line['text']}"
        cues.append({"start": cursor, "end": cursor + duration, "text": caption})
        timeline.append(
            {
                "speaker": line["speaker"],
                "voice": line["voice"],
                "text": line["text"],
                "start": cursor,
                "end": cursor + duration,
            }
        )
        cursor += duration + 0.25
    assembled = _concat_wavs(clips, work / "drama-dialogue.wav")
    srt = _write_srt(cues, work / "drama-dialogue.srt")
    continuity = drama_identity_continuity({"characters": cast}, timeline)
    audio_asset = _register_asset(project, kind="audio", path=assembled, label="drama-dialogue")
    caption_asset = _register_asset(project, kind="subtitle", path=srt, label="drama-captions")
    project["characters"] = [
        {
            "name": row["name"],
            "appearance": row["appearance"],
            "wardrobe": "",
            "voice": row["voice"],
            "identity_key": hashlib.sha256(
                json.dumps({"name": row["name"], "appearance": row["appearance"], "voice": row["voice"]}, sort_keys=True).encode()
            ).hexdigest()[:16],
        }
        for row in cast
    ]
    project["script"] = "\n".join(f"{row['speaker']}: {row['text']}" for row in lines)
    project["storyboard"] = _storyboard_from_lines([cue["text"] for cue in cues], camera=" alternating medium shot")
    return {
        "division": "drama",
        "characters": continuity["characters"],
        "identity_continuity_ok": continuity["identity_continuity_ok"],
        "timeline": continuity["timeline"],
        "audio_asset": audio_asset,
        "caption_asset": caption_asset,
        "lip_sync_verified": False,
        "rendered_performance": False,
        "paid_generation": False,
    }


def _produce_story_division(project: dict[str, Any], body: dict[str, Any], *, division: str) -> dict[str, Any]:
    if division == "kids_movie":
        gate = kids_safety_gate(
            str(body.get("story") or project.get("script") or "A kind classroom adventure about sharing."),
            age_band=str(body.get("age_band") or "6-8"),
            parental_review=body.get("parental_review") is True,
            collects_child_data=body.get("collects_child_data") is True,
        )
        if not gate["allowed"]:
            raise ValueError(gate["reason"])
    scenes = body.get("scenes")
    if not scenes and project.get("storyboard"):
        scenes = [str(row.get("action") or "").strip() for row in project.get("storyboard") or []]
    if not scenes and str(project.get("script") or "").strip():
        scenes = [line.strip() for line in str(project.get("script") or "").splitlines() if line.strip()]
    scenes = scenes or [
        "The friends arrive and notice a problem.",
        "They work together and learn the lesson.",
        "They finish safely and say goodbye.",
    ]
    lines = [str(scene).strip() for scene in scenes if str(scene).strip()]
    if len(lines) < 2:
        raise ValueError("Provide at least two scenes.")
    camera = {
        "cartoon": "storybook wide shot",
        "kids_movie": "gentle eye-level shot",
        "movie": "planned cinematic coverage",
        "commercial": "scene-card preview; continuous presenter blocked",
    }.get(division, "locked continuity shot")
    storyboard = _storyboard_from_lines(lines, camera=camera)
    project["storyboard"] = storyboard
    project["script"] = "\n".join(lines)
    work = _project_dir(project["id"])
    clips = []
    cues = []
    cursor = 0.0
    voice_id = str(body.get("voice_id") or FEMALE_VOICE)
    for index, line in enumerate(lines, 1):
        wav = work / f"{division}-{index}.wav"
        generated = narrate_local(line, wav, voice_id=voice_id)
        duration = float(generated.get("duration_seconds") or _probe_seconds(wav) or 1.0)
        clips.append(wav)
        cues.append({"start": cursor, "end": cursor + duration, "text": generated.get("caption_script") or line})
        cursor += duration + 0.25
    assembled = _concat_wavs(clips, work / f"{division}-narration.wav")
    srt = _write_srt(cues, work / f"{division}-narration.srt")
    pixels = project.get("format_pixels") or FORMATS["9:16"]
    preview = _render_scene_preview(
        lines,
        assembled,
        work / f"{division}-preview.mp4",
        width=int(pixels["width"] // 2),
        height=int(pixels["height"] // 2),
    )
    return {
        "division": division,
        "storyboard": storyboard,
        "scene_count": len(lines),
        "audio_asset": _register_asset(project, kind="audio", path=assembled, label=f"{division}-narration"),
        "caption_asset": _register_asset(project, kind="subtitle", path=srt, label=f"{division}-captions"),
        "preview_asset": _register_asset(project, kind="video", path=preview, label=f"{division}-preview"),
        "preview_only": True,
        "animated_scenes_generated": False,
        "rendered_performance": False,
        "parental_review": body.get("parental_review") is True if division == "kids_movie" else None,
        "paid_generation": False,
    }


def _produce_music_video(project: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    music = _produce_music(project, body)
    lyrics = [line.strip() for line in str(music.get("lyrics") or "").splitlines() if line.strip()] or [
        "Original lyric line one",
        "Original lyric line two",
    ]
    duration = float(music["instrumental_asset"] and _probe_seconds(_project_dir(project["id"]) / "soundtrack.wav") or 8.0)
    slot = duration / max(1, len(lyrics))
    cues = []
    for index, line in enumerate(lyrics):
        cues.append({"start": index * slot, "end": min(duration, (index + 1) * slot), "text": line})
    work = _project_dir(project["id"])
    srt = _write_srt(cues, work / "music-video-lyrics.srt")
    pixels = project.get("format_pixels") or FORMATS["9:16"]
    lyric_video = _render_lyric_video(
        work / "soundtrack.wav",
        srt,
        work / "lyric-video.mp4",
        width=int(pixels["width"] // 2),
        height=int(pixels["height"] // 2),
    )
    return {
        "division": "music_video",
        "instrumental_asset": music["instrumental_asset"],
        "lyric_asset": _register_asset(project, kind="subtitle", path=srt, label="music-video-lyrics"),
        "lyric_video_asset": _register_asset(project, kind="video", path=lyric_video, label="lyric-video"),
        "lyric_cues": cues,
        "lyric_video_rendered": True,
        "singing_generated": False,
        "spoken_tts_is_not_singing": True,
        "picture_generated": False,
        "performance_picture_generated": False,
        "dance_generated": False,
        "paid_generation": False,
        "dependency": "Genuine singing, dance, and music-synced performance picture require separately authorized providers.",
    }


_DEFAULT_COMMERCIAL_SCRIPT = "Welcome to AMICOR. Business work stays clear."


def _commercial_beats(duration_seconds: int, body: dict[str, Any]) -> list[str]:
    supplied = body.get("scenes") or body.get("script") or ""
    if isinstance(supplied, list):
        lines = [str(item).strip() for item in supplied if str(item).strip()]
    else:
        lines = [line.strip() for line in str(supplied).splitlines() if line.strip()]
    default_bits = [part.strip() for part in _DEFAULT_COMMERCIAL_SCRIPT.split(". ") ]
    default_bits = [part if part.endswith(".") else part + "." for part in default_bits if part]
    script = str(body.get("script") or "").strip()
    normalized = [line.rstrip(".") + "." for line in lines]
    if normalized == default_bits or (not lines and script == _DEFAULT_COMMERCIAL_SCRIPT):
        lines = []
    elif len(lines) < 2 and script and script != _DEFAULT_COMMERCIAL_SCRIPT:
        lines = [part.strip() for part in re.split(r"(?<=[.!?])\s+", script) if part.strip()]
    if len(lines) >= 2:
        if not any("getamicor.com" in line.lower() for line in lines):
            lines.append("Visit getamicor.com.")
        return lines
    defaults = {
        15: [
            "AMICOR keeps business work clear.",
            "Owners can review each step before anything is published.",
            "Visit getamicor.com.",
        ],
        30: [
            "AMICOR keeps business work clear.",
            "Creative review stays private until the owner accepts it.",
            "Captions keep the AMICOR name readable.",
            "Visit getamicor.com.",
        ],
        60: [
            "AMICOR keeps business work clear.",
            "Each commercial stays inside an owner-reviewed workspace.",
            "Narration, captions, and the website call to action are checked together.",
            "Paid generation stays off until the owner separately authorizes it.",
            "The preserved review file is not replaced by this offline preview.",
            "Visit getamicor.com.",
        ],
    }
    return defaults[duration_seconds]


def _produce_commercial(project: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    duration = int(body.get("duration_seconds") or project.get("duration_seconds") or 15)
    if duration not in {15, 30, 60}:
        raise ValueError("Commercial duration must be 15, 30, or 60 seconds.")
    prepared = dict(body)
    if not prepared.get("scenes") and not str(prepared.get("script") or "").strip():
        if project.get("storyboard"):
            prepared["scenes"] = [str(row.get("action") or "").strip() for row in project.get("storyboard") or [] if str(row.get("action") or "").strip()]
        elif str(project.get("script") or "").strip():
            prepared["script"] = str(project.get("script") or "")
    lines = _commercial_beats(duration, prepared)
    preview = _produce_story_division(project, {**prepared, "scenes": lines}, division="commercial")
    preview_path = _project_dir(project["id"]) / "commercial-preview.mp4"
    held = _hold_media_duration(preview_path, preview_path.with_name("commercial-preview-held.mp4"), float(duration))
    held.replace(preview_path)
    preview_asset = preview.get("preview_asset") if isinstance(preview.get("preview_asset"), dict) else None
    if preview_asset is not None:
        preview_asset["sha256"] = _sha256(preview_path)
        preview_asset["bytes"] = preview_path.stat().st_size
        for row in project.get("assets") or []:
            if row.get("id") == preview_asset.get("id"):
                row["sha256"] = preview_asset["sha256"]
                row["bytes"] = preview_asset["bytes"]
    else:
        preview["preview_asset"] = _register_asset(project, kind="video", path=preview_path, label="commercial-preview")
    try:
        preserved_checksum = _sha256(fifteen_second_review_file())
    except (FileNotFoundError, ValueError):
        preserved_checksum = None
    rendered = _probe_seconds(preview_path)
    return {
        **preview,
        "division": "commercial",
        "duration_seconds": duration,
        "rendered_duration_seconds": rendered,
        "cta": "getamicor.com",
        "caption_keeps_brand": True,
        "preview_only": True,
        "rendered_performance": False,
        "lip_sync_verified": False,
        "natural_motion_verified": False,
        "hand_shape_owner_review_required": True,
        "preserved_fifteen_second_checksum": preserved_checksum,
        "preserved_fifteen_second_replaced": False,
        "paid_generation": False,
        "presenter_generation_available": False,
        "presenter_commercial_complete": False,
        "customer_restriction": presenter_generation_restriction()["customer_message"],
    }


def _mux_project_video(video: Path, audio: Path | None, srt: Path | None, dest: Path) -> Path:
    video_seconds = max(0.1, _probe_seconds(video))
    audio_seconds = max(0.1, _probe_seconds(audio)) if audio is not None else video_seconds
    target = max(video_seconds, audio_seconds)
    command = [_ffmpeg_bin(), "-y", "-i", str(video)]
    if audio is not None:
        command.extend(["-i", str(audio)])
    filters = [f"tpad=stop_mode=clone:stop_duration={max(0.0, target - video_seconds):.3f}"]
    if srt is not None and srt.is_file():
        filters.append(f"subtitles={srt}:force_style='FontSize=22,PrimaryColour=&H00FFFFFF&,Alignment=2'")
    command.extend(["-vf", ",".join(filters)])
    if audio is not None:
        command.extend(["-af", "apad"])
    command.extend(["-t", f"{target:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart"])
    if audio is not None:
        command.extend(["-c:a", "aac"])
    else:
        command.append("-an")
    command.append(str(dest))
    run = subprocess.run(command, capture_output=True, text=True, timeout=90, check=False)
    if run.returncode != 0 or not dest.is_file():
        raise ValueError("Editing could not assemble the stored project video.")
    return dest


def _produce_editing(project: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    assets = [row for row in project.get("assets") or [] if row.get("kind") == "audio"]
    if not assets:
        soundtrack = _produce_soundtrack(project, body)
        assets = [soundtrack["asset"]]
    work = _project_dir(project["id"])
    paths = []
    for asset in assets:
        try:
            path = _contained_project_file(project["id"], str(asset.get("filename") or ""))
        except ValueError as exc:
            raise ValueError("Editing can only assemble audio already stored in this project.") from exc
        paths.append(path)
    timeline = _concat_wavs(paths, work / "edit-master.wav", gap_seconds=0.15)
    faded = _fade_wav(timeline, work / "edit-master-faded.wav")
    mastered = _master_wav(faded, work / "edit-master-mastered.wav")
    mp3 = _export_mp3(mastered)
    video_assets = [row for row in project.get("assets") or [] if row.get("kind") == "video"]
    caption_assets = [row for row in project.get("assets") or [] if row.get("kind") == "subtitle"]
    video_asset = None
    if video_assets:
        video_path = _contained_project_file(project["id"], str(video_assets[-1].get("filename") or ""))
        caption_path = None
        if caption_assets:
            caption_path = _contained_project_file(project["id"], str(caption_assets[-1].get("filename") or ""))
        assembled = _mux_project_video(video_path, mastered, caption_path, work / "edit-assembly.mp4")
        video_asset = _register_asset(project, kind="video", path=assembled, label="edit-assembly")
    tracks = ["dialogue", "music", "captions"]
    if video_asset is not None:
        tracks.insert(0, "video")
    return {
        "division": "editing",
        "timeline_tracks": tracks,
        "source_assets": [row["id"] for row in assets],
        "master_asset": _register_asset(project, kind="audio", path=mastered, label="edit-master"),
        "mp3_asset": _register_asset(project, kind="audio", path=mp3, label="edit-master-mp3") if mp3 else None,
        "video_asset": video_asset,
        "mastered": True,
        "video_assembled": video_asset is not None,
        "preview_only": True,
        "paid_generation": False,
    }


def produce_division_work(project: dict[str, Any], division: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    if division == "voice":
        return _produce_voice(project, body)
    if division == "soundtrack":
        return _produce_soundtrack(project, body)
    if division == "music":
        return _produce_music(project, body)
    if division == "drama":
        return _produce_drama(project, body)
    if division == "commercial":
        return _produce_commercial(project, body)
    if division in {"cartoon", "kids_movie", "movie"}:
        return _produce_story_division(project, body, division=division)
    if division == "music_video":
        return _produce_music_video(project, body)
    if division == "editing":
        return _produce_editing(project, body)
    return plan_division_work(division, body)


def _claim_workspace_job(
    owner_id: str,
    project_id: str,
    *,
    key: str,
    job_kind: str,
    body: dict[str, Any],
    idempotency_key: str,
) -> dict[str, Any]:
    global _LOADED
    with _LOCK:
        _PROJECTS.clear()
        _JOBS.clear()
        _IDEMPOTENCY.clear()
        _LOADED = False
        _load_locked()
        existing_id = _IDEMPOTENCY.get(key)
        if existing_id and existing_id in _JOBS and _JOBS[existing_id].get("status") == "completed":
            duplicate = json.loads(json.dumps(_JOBS[existing_id]))
            duplicate["duplicate"] = True
            return duplicate
        if existing_id == "pending" or (existing_id in _JOBS and _JOBS[existing_id].get("status") == "running"):
            waiter = _PENDING.get(key)
            if waiter is not None:
                return {"_wait": "local", "event": waiter}
            running_id = existing_id if existing_id in _JOBS else None
            if running_id is None:
                raise ValueError("This production request is already running.")
            return {"_wait": "foreign", "job_id": running_id}
        if existing_id and existing_id in _JOBS and _JOBS[existing_id].get("status") in {"failed", "cancelled", "interrupted"}:
            duplicate = json.loads(json.dumps(_JOBS[existing_id]))
            duplicate["duplicate"] = True
            return duplicate
        job_id = uuid.uuid4().hex
        _IDEMPOTENCY[key] = "pending"
        _PENDING[key] = threading.Event()
        _JOBS[job_id] = {
            "id": job_id,
            "owner_id": str(owner_id),
            "project_id": project_id,
            "division": _PROJECTS[project_id]["division"],
            "kind": job_kind,
            "status": "running",
            "worker_pid": os.getpid(),
            "idempotency_key": idempotency_key,
            "payload": body,
            "duplicate": False,
            "paid_generation": False,
            "created_at": _now(),
        }
        _persist_locked()
        return {"_wait": "start", "job_id": job_id}


def submit_workspace_job(
    owner_id: str,
    project_id: str,
    *,
    kind: str,
    payload: dict[str, Any] | None = None,
    idempotency_key: str,
    spend_ceiling_usd: float = 0.0,
) -> dict[str, Any]:
    project = get_workspace_project(owner_id, project_id)
    key = f"{owner_id}:{project_id}:{idempotency_key}"
    if float(spend_ceiling_usd or 0) > 0:
        raise ValueError("This workspace job cannot authorize spending.")
    body = payload or {}
    screening = screen_creative_text(json.dumps(body, sort_keys=True), project["title"])
    if screening.get("decision") == BLOCK or screening.get("status") == BLOCK:
        raise ValueError("This production request is blocked by the safety screen.")
    job_kind = str(kind or "plan")
    waiter: threading.Event | None = None
    foreign_id: str | None = None
    job_id = ""
    with _WorkspaceFileLock():
        early = _claim_workspace_job(
            owner_id,
            project_id,
            key=key,
            job_kind=job_kind,
            body=body,
            idempotency_key=idempotency_key,
        )
    if early.get("_wait") == "foreign":
        foreign_id = str(early["job_id"])
    elif early.get("_wait") == "local":
        waiter = early["event"]
    elif early.get("_wait") == "start":
        job_id = str(early["job_id"])
    else:
        return early
    if foreign_id is not None:
        deadline = time.time() + 900
        while time.time() < deadline:
            time.sleep(0.25)
            with _LOCK:
                _reload_workspace_locked(persist=False)
                current = _JOBS.get(foreign_id)
                if current and current.get("status") != "running":
                    duplicate = json.loads(json.dumps(current))
                    duplicate["duplicate"] = True
                    return duplicate
        raise ValueError("This production request is already running.")
    if waiter is not None:
        waiter.wait(timeout=900)
        with _WorkspaceFileLock():
            with _LOCK:
                _reload_workspace_locked(persist=False)
                finished_id = _IDEMPOTENCY.get(key)
                if finished_id == "pending":
                    finished_id = next((job["id"] for job in _JOBS.values() if job.get("idempotency_key") == idempotency_key and job.get("project_id") == project_id and job.get("owner_id") == str(owner_id)), None)
                if finished_id and finished_id in _JOBS:
                    duplicate = json.loads(json.dumps(_JOBS[finished_id]))
                    duplicate["duplicate"] = True
                    return duplicate
        raise ValueError("This production request is already running.")
    try:
        with _WorkspaceFileLock():
            with _LOCK:
                _reload_workspace_locked(persist=True)
                live_job = _JOBS.get(job_id) or {}
                if live_job.get("status") == "cancelled":
                    raise ValueError("This production request was cancelled.")
                working = json.loads(json.dumps(_PROJECTS[project_id]))
            start_asset_ids = {str(row.get("id")) for row in working.get("assets") or []}
            start_script = working.get("script")
            start_storyboard = json.loads(json.dumps(working.get("storyboard") or []))
            start_characters = json.loads(json.dumps(working.get("characters") or []))
        if job_kind == "produce":
            staged = platform_root() / "staging" / job_id
            source = platform_root() / "projects" / project_id
            unchanged: dict[str, str] = {}
            if source.is_dir():
                staged.mkdir(parents=True, exist_ok=True)
                for item in source.iterdir():
                    if item.is_file():
                        shutil.copy2(item, staged / item.name)
                        unchanged[item.name] = _sha256(staged / item.name)
            token = _RENDER_DIR.set(staged)
            try:
                result = produce_division_work(working, working["division"], body)
            except Exception:
                shutil.rmtree(staged, ignore_errors=True)
                raise
            finally:
                _RENDER_DIR.reset(token)
            with _WorkspaceFileLock():
                with _LOCK:
                    _reload_workspace_locked(persist=True)
                    job = _JOBS.get(job_id)
                    if job is None:
                        shutil.rmtree(staged, ignore_errors=True)
                        raise ValueError("This production request is no longer available.")
                    if job.get("status") == "cancelled":
                        shutil.rmtree(staged, ignore_errors=True)
                        project_snapshot = json.loads(json.dumps(_PROJECTS.get(project_id) or working))
                    else:
                        _commit_staged_project(project_id, staged, unchanged)
                        live = _PROJECTS[project_id]
                        if working.get("script") != start_script:
                            live["script"] = working.get("script")
                        if working.get("storyboard") != start_storyboard:
                            live["storyboard"] = working.get("storyboard")
                        if working.get("characters") != start_characters:
                            live["characters"] = working.get("characters")
                        live_ids = {str(row.get("id")) for row in live.get("assets") or []}
                        for asset in working.get("assets") or []:
                            if str(asset.get("id")) not in start_asset_ids and str(asset.get("id")) not in live_ids:
                                live.setdefault("assets", []).append(asset)
                        live["status"] = "produced_offline"
                        live["updated_at"] = _now()
                        project_snapshot = json.loads(json.dumps(live))
                        _persist_locked()
        else:
            result = plan_division_work(project["division"], body)
            project_snapshot = project
    except Exception as exc:
        with _WorkspaceFileLock():
            with _LOCK:
                _reload_workspace_locked(persist=True)
                job = _JOBS.get(job_id)
                if job and job.get("status") != "cancelled":
                    job["status"] = "failed"
                    job["error"] = str(exc)
                if job is not None:
                    _IDEMPOTENCY[key] = job_id
                elif _IDEMPOTENCY.get(key) == "pending":
                    _IDEMPOTENCY.pop(key, None)
                event = _PENDING.pop(key, None)
                _persist_locked()
        if event is not None:
            event.set()
        raise
    with _WorkspaceFileLock():
        with _LOCK:
            _reload_workspace_locked(persist=True)
            job = _JOBS.get(job_id)
            if job is None:
                event = _PENDING.pop(key, None)
                if event is not None:
                    event.set()
                raise ValueError("This production request is no longer available.")
            if job.get("status") == "cancelled":
                _IDEMPOTENCY[key] = job_id
                event = _PENDING.pop(key, None)
                _persist_locked()
                if event is not None:
                    event.set()
                return json.loads(json.dumps(job))
            job.update(
                {
                    "status": "completed",
                    "result": result,
                    "project_status": project_snapshot.get("status"),
                    "completed_at": _now(),
                }
            )
            _IDEMPOTENCY[key] = job_id
            project_record = _PROJECTS.get(project_id)
            if project_record is not None and job_kind != "produce":
                project_record["status"] = "planned"
                project_record["updated_at"] = _now()
            event = _PENDING.pop(key, None)
            _persist_locked()
            snapshot = json.loads(json.dumps(job))
    if event is not None:
        event.set()
    return snapshot


def cancel_workspace_job(owner_id: str, job_id: str) -> dict[str, Any]:
    with _WorkspaceFileLock():
        with _LOCK:
            _reload_workspace_locked(persist=True)
            job = _JOBS.get(job_id)
            if not job or job["owner_id"] != str(owner_id):
                raise KeyError("Job not found.")
            if job["status"] == "completed":
                job["cancel_note"] = "Completed local plans stay recorded. Cancellation does not delete the project."
            else:
                job["status"] = "cancelled"
                job["cancelled_at"] = _now()
                key = f"{job['owner_id']}:{job['project_id']}:{job.get('idempotency_key')}"
                if _IDEMPOTENCY.get(key) == "pending" and key not in _PENDING:
                    _IDEMPOTENCY[key] = job_id
            _persist_locked()
            return json.loads(json.dumps(job))


def recover_workspace_job(owner_id: str, job_id: str) -> dict[str, Any]:
    with _LOCK:
        _load_locked()
        job = _JOBS.get(job_id)
        if not job or job["owner_id"] != str(owner_id):
            raise KeyError("Job not found.")
        recovered = json.loads(json.dumps(job))
    recovered["recovered"] = True
    recovered["resubmitted"] = False
    return recovered


def resume_workspace_job(owner_id: str, job_id: str) -> dict[str, Any]:
    with _WorkspaceFileLock():
        with _LOCK:
            _reload_workspace_locked(persist=False)
            job = _JOBS.get(job_id)
            if not job or job["owner_id"] != str(owner_id):
                raise KeyError("Job not found.")
            status = str(job.get("status") or "")
            project_id = str(job["project_id"])
            kind = str(job.get("kind") or "plan")
            payload = dict(job.get("payload") or {})
    if status == "completed":
        recovered = recover_workspace_job(owner_id, job_id)
        recovered["resumed"] = False
        return recovered
    if status not in {"cancelled", "failed", "interrupted"}:
        raise ValueError("Only a cancelled, failed, or interrupted job can be resumed.")
    seen_resume_ids = {job_id}
    resume_from = job_id
    for _ in range(32):
        resume_key = f"resume-{resume_from}"
        with _WorkspaceFileLock():
            with _LOCK:
                _reload_workspace_locked(persist=False)
                existing_id = _IDEMPOTENCY.get(f"{owner_id}:{project_id}:{resume_key}")
                existing = _JOBS.get(existing_id) if existing_id and existing_id != "pending" else None
                existing_status = str((existing or {}).get("status") or "")
                existing_job_id = str((existing or {}).get("id") or "")
        if (
            existing
            and existing_status in {"failed", "cancelled", "interrupted"}
            and existing_job_id
        ):
            if existing_job_id in seen_resume_ids:
                raise ValueError("Resume retry chain could not advance.")
            seen_resume_ids.add(existing_job_id)
            resume_from = existing_job_id
            continue
        resumed = submit_workspace_job(
            owner_id,
            project_id,
            kind=kind,
            payload=payload,
            idempotency_key=resume_key,
            spend_ceiling_usd=0.0,
        )
        if resumed.get("duplicate") and resumed.get("status") == "cancelled":
            resumed["resumed"] = False
            resumed["resumed_from"] = job_id
            return resumed
        if resumed.get("duplicate") and resumed.get("status") in {"failed", "interrupted"}:
            failed_id = str(resumed.get("id") or "")
            if not failed_id or failed_id in seen_resume_ids:
                raise ValueError("Resume retry chain could not advance.")
            seen_resume_ids.add(failed_id)
            resume_from = failed_id
            continue
        resumed["resumed"] = True
        resumed["resumed_from"] = job_id
        return resumed
    raise ValueError("Resume retry limit reached.")


def production_platform_status() -> dict[str, Any]:
    return {
        "product_id": "creative_studio",
        "architecture": "shared_production_platform",
        "divisions": division_catalog(),
        "providers": provider_capability_registry(),
        "capability_inventory": capability_inventory(),
        "formats": FORMATS,
        "cost_estimates": production_cost_estimates(),
        "revenue_pathway": revenue_pathway_status(),
        "internal_use_first": True,
        "public_sales_enabled": False,
        "live_payments": False,
        "simulated_payments_are_revenue": False,
        "actual_revenue_usd": 0.0,
        "five_second_accepted": True,
        "rejected_thirty_second_commercial_approved": False,
        "fifteen_second_owner_accepted": False,
        "paid_generation": False,
        "workspace_persistence": True,
        "presenter_generation": presenter_generation_restriction(),
    }


def resolve_project_asset(owner_id: str, project_id: str, asset_id: str) -> Path:
    project = get_workspace_project(owner_id, project_id)
    asset = next((row for row in project.get("assets") or [] if row.get("id") == asset_id), None)
    if not asset:
        raise KeyError("Asset not found.")
    path = (_project_dir(project_id) / str(asset.get("filename") or "")).resolve()
    if path.parent != _project_dir(project_id).resolve() or not path.is_file():
        raise KeyError("Asset not found.")
    return path


def _recording_magic_ok(audio_bytes: bytes, suffix: str) -> bool:
    header = audio_bytes[:16]
    if suffix == ".wav":
        return header.startswith(b"RIFF") and b"WAVE" in audio_bytes[:16]
    if suffix == ".webm":
        return header.startswith(b"\x1a\x45\xdf\xa3")
    if suffix == ".ogg":
        return header.startswith(b"OggS")
    if suffix == ".mp3":
        return header.startswith(b"ID3") or header[:2] in {b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"}
    if suffix == ".m4a":
        return b"ftyp" in audio_bytes[:12]
    return False


def store_human_recording(
    owner_id: str,
    project_id: str,
    *,
    audio_bytes: bytes,
    filename: str,
    owner_consent: bool,
    rights_attestation: bool,
    impersonate: bool = False,
) -> dict[str, Any]:
    if impersonate:
        raise ValueError("Unauthorized voice impersonation is blocked.")
    if not owner_consent or not rights_attestation:
        raise ValueError("Human voice recording requires owner consent and a rights attestation.")
    if not audio_bytes or len(audio_bytes) > 8 * 1024 * 1024:
        raise ValueError("Recording upload must be a non-empty file up to 8 MB.")
    suffix = Path(filename or "recording.webm").suffix.lower()
    if suffix not in {".wav", ".webm", ".mp3", ".m4a", ".ogg"}:
        raise ValueError("Upload a WAV, WebM, MP3, M4A, or OGG recording.")
    if not _recording_magic_ok(audio_bytes, suffix):
        raise ValueError("Recording bytes do not match the declared audio type.")
    project = get_workspace_project(owner_id, project_id)
    dest = _project_dir(project_id) / f"human-recording{suffix}"
    dest.write_bytes(audio_bytes)
    with _LOCK:
        _load_locked()
        live = _PROJECTS[project_id]
        asset = _register_asset(live, kind="audio", path=dest, label="human-recording")
        live["recording_consent"] = {
            "owner_consent": True,
            "rights_attestation": True,
            "impersonation": False,
            "sha256": asset["sha256"],
        }
        live["updated_at"] = _now()
        _persist_locked()
    return {"asset": asset, "consent_recorded": True, "public_url": None, "paid_generation": False}


def backup_workspace() -> dict[str, Any]:
    with _LOCK:
        _load_locked()
        _persist_locked()
        backup = platform_root() / "workspace.backup.json"
        shutil.copy2(_store_path(), backup)
    return {"backup_present": True, "sha256": _sha256(backup), "paid_generation": False}


def list_workspace_jobs(owner_id: str, project_id: str | None = None) -> list[dict[str, Any]]:
    with _LOCK:
        _load_locked()
        rows = [
            json.loads(json.dumps(job))
            for job in _JOBS.values()
            if job.get("owner_id") == str(owner_id) and (project_id is None or job.get("project_id") == project_id)
        ]
    rows.sort(key=lambda row: row.get("created_at") or "", reverse=True)
    return rows


def restore_workspace() -> dict[str, Any]:
    global _LOADED
    backup = platform_root() / "workspace.backup.json"
    if not backup.is_file():
        raise ValueError("No workspace backup is available.")
    with _LOCK:
        _load_locked()
        if any(job.get("status") == "running" for job in _JOBS.values()) or _PENDING:
            raise ValueError("Restore refused while a production job is running.")
        shutil.copy2(backup, _store_path())
        _PROJECTS.clear()
        _JOBS.clear()
        _IDEMPOTENCY.clear()
        for event in _PENDING.values():
            event.set()
        _PENDING.clear()
        _LOADED = False
        _load_locked()
    return {"restored": True, "projects": len(_PROJECTS), "jobs": len(_JOBS)}


FIFTEEN_SECOND_REVIEW_CHECKSUM = "d68348c41d2fc0aece2739c7c123ae16fb9df78fa0253ee98b9aa848f4591383"


def fifteen_second_review_file() -> Path:
    configured = str(os.getenv("NOVA_CREATIVE_FIFTEEN_SECOND_REVIEW") or "").strip()
    path = Path(configured) if configured else Path("/opt/cursor/artifacts/amicor-15s-narration-only-commercial.mp4")
    if not path.is_file():
        raise FileNotFoundError("The 15-second review file is not available in this environment.")
    digest = _sha256(path)
    if digest != FIFTEEN_SECOND_REVIEW_CHECKSUM:
        raise ValueError("The 15-second review file checksum does not match the preserved commercial.")
    return path


def _checkout_orders_for_snapshot(owner_id: str | None) -> list[dict[str, Any]]:
    if not owner_id:
        return []
    checkout_owner = str(owner_id).split(":", 1)[-1]
    try:
        from app.core.nova.creative_studio.studio_checkout import list_studio_orders

        rows = list_studio_orders(owner_id=checkout_owner)
    except Exception:
        return []
    safe = []
    for row in rows:
        safe.append(
            {
                "order_id": row.get("id") or row.get("order_id"),
                "project_id": row.get("project_id"),
                "status": row.get("status"),
                "payment_status": row.get("payment_status"),
                "payment_mode": row.get("payment_mode"),
                "amount_usd": 49.0,
                "simulated": str(row.get("payment_mode") or "") not in {"test", "live"},
                "counts_as_revenue": False,
            }
        )
    return safe


def enterprise_production_snapshot(owner_id: str | None = None) -> dict[str, Any]:
    status = production_platform_status()
    stripe = stripe_test_presence()
    organization = str(owner_id or "").split(":", 1)[0]
    with _LOCK:
        _load_locked()
        orders = [
            {
                "project_id": row["id"],
                "division": row["division"],
                "status": row["status"],
                "title": row["title"],
            }
            for row in _PROJECTS.values()
            if not organization or str(row.get("owner_id") or "").startswith(organization + ":")
        ]
    return {
        "production_orders": orders,
        "customer_orders": _checkout_orders_for_snapshot(owner_id),
        "customer_delivery": "owner_preview_and_authenticated_download",
        "presenter_generation": presenter_generation_restriction(),
        "pricing": {
            "customer_price_usd": 49.0,
            "moneymaker_introductory_price_usd": 29.0,
            "price_change_authorized": False,
            "sales_enabled": False,
        },
        "revenue_pathway": revenue_pathway_status(),
        "estimated_margin_note": "Planning remainder is not verified revenue.",
        "stripe_test": "configured" if stripe.get("real_test_checkout_available") else "unconfigured_runtime_local_simulation_only",
        "stripe_values_returned": False,
        "actual_revenue_usd": 0.0,
        "divisions": [row["id"] for row in status["divisions"]],
        "live_payments": False,
        "simulated_payments_are_revenue": False,
    }
