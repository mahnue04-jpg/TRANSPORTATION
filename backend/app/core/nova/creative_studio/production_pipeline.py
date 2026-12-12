"""Durable Creative Studio production pipeline.

Workflow:
  script → pronunciation → voice → audio QC → alignment → video →
  lipsync → captions → final QC → owner preview → approved export

Never marks incomplete/defective media as a successful production.
Paid provider steps remain gated; this module coordinates checkpoints.
"""

from __future__ import annotations

import json
import uuid
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .audio_quality import validate_master_audio
from .av_timeline import build_from_master_narration, create_timeline, get_timeline
from .brand_pronunciation import apply_spoken, caption_text, approval_state
from .caption_verify import parse_srt, verify_captions
from .lipsync_strategy import strategy_report
from .master_narration import create_master_narration, get_narration, approve_narration
from .media_qc_gates import run_acceptance_gates


PIPELINE_STAGES = (
    "script",
    "pronunciation_validation",
    "voice_generation",
    "audio_quality_validation",
    "word_phoneme_alignment",
    "video_generation",
    "lip_synchronization",
    "caption_synchronization",
    "final_quality_inspection",
    "owner_preview",
    "approved_export",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class PipelineJob:
    job_id: str
    project_id: str | None = None
    status: str = "created"
    stage: str = "script"
    error: str | None = None
    error_code: str | None = None
    checkpoints: dict[str, Any] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)
    retries: dict[str, int] = field(default_factory=dict)
    max_retries_per_stage: int = 2
    production_success: bool = False
    media_quality_accepted: bool = False
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    config: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


_JOBS: dict[str, PipelineJob] = {}
_STORE_DIR = Path("/tmp/nova_creative_pipeline_jobs")


def _persist(job: PipelineJob) -> None:
    _STORE_DIR.mkdir(parents=True, exist_ok=True)
    path = _STORE_DIR / f"{job.job_id}.json"
    path.write_text(json.dumps(job.as_dict(), indent=2) + "\n", encoding="utf-8")


def _load(job_id: str) -> PipelineJob | None:
    if job_id in _JOBS:
        return _JOBS[job_id]
    path = _STORE_DIR / f"{job_id}.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    job = PipelineJob(**{k: v for k, v in data.items() if k in PipelineJob.__dataclass_fields__})
    _JOBS[job_id] = job
    return job


def create_production_job(
    *,
    project_id: str | None = None,
    display_script: str,
    voice_catalog_id: str = "edge_jenny",
    speaking_rate: str = "+8%",
    pronunciation_variant_id: str | None = None,
    job_id: str | None = None,
) -> dict[str, Any]:
    jid = job_id or f"prod_{uuid.uuid4().hex[:12]}"
    job = PipelineJob(
        job_id=jid,
        project_id=project_id,
        status="created",
        stage="script",
        config={
            "display_script": caption_text(display_script),
            "voice_catalog_id": voice_catalog_id,
            "speaking_rate": speaking_rate,
            "pronunciation_variant_id": pronunciation_variant_id,
            "pipeline_stages": list(PIPELINE_STAGES),
        },
    )
    job.checkpoints["script"] = {
        "at": _now(),
        "display_script": job.config["display_script"],
        "ok": bool(job.config["display_script"].strip()),
    }
    _JOBS[jid] = job
    _persist(job)
    return job.as_dict()


def get_production_job(job_id: str) -> dict[str, Any] | None:
    job = _load(job_id)
    return job.as_dict() if job else None


def _fail(job: PipelineJob, stage: str, code: str, message: str) -> dict[str, Any]:
    job.status = "failed"
    job.stage = stage
    job.error_code = code
    job.error = message
    job.production_success = False
    job.media_quality_accepted = False
    job.updated_at = _now()
    job.history.append({"at": _now(), "stage": stage, "event": "failed", "code": code, "message": message})
    _persist(job)
    return job.as_dict()


def _advance(job: PipelineJob, stage: str, payload: dict[str, Any]) -> None:
    job.stage = stage
    job.status = "running"
    job.checkpoints[stage] = {"at": _now(), **payload}
    job.history.append({"at": _now(), "stage": stage, "event": "checkpoint"})
    job.updated_at = _now()
    job.error = None
    job.error_code = None
    _persist(job)


def run_through_audio_gate(job_id: str, *, out_dir: str | Path) -> dict[str, Any]:
    """Execute script → pronunciation → voice → audio QC → alignment (zero-cost path)."""
    job = _load(job_id)
    if not job:
        raise KeyError(f"Unknown pipeline job: {job_id}")

    script = job.config["display_script"]
    if not script.strip():
        return _fail(job, "script", "SCRIPT_REQUIRED", "Display script is empty.")

    # Pronunciation validation
    variant = job.config.get("pronunciation_variant_id")
    approval = approval_state()
    if not variant:
        if approval.get("approved") and approval.get("variant_id"):
            variant = approval["variant_id"]
        else:
            return _fail(
                job,
                "pronunciation_validation",
                "PRONUNCIATION_NOT_APPROVED",
                "Owner must approve a brand pronunciation variant before voice generation.",
            )
    spoken = apply_spoken(script, variant_id=variant)
    _advance(
        job,
        "pronunciation_validation",
        {"variant_id": variant, "spoken_preview": spoken[:240], "display_safe": caption_text(script)},
    )

    # Voice / master narration
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    try:
        narration = create_master_narration(
            job_id=f"{job.job_id}_narr",
            display_script=script,
            voice_catalog_id=str(job.config.get("voice_catalog_id") or "edge_jenny"),
            speaking_rate=str(job.config.get("speaking_rate") or "+8%"),
            pronunciation_variant_id=variant,
            out_dir=out,
        )
    except Exception as exc:  # noqa: BLE001
        retries = job.retries.get("voice_generation", 0)
        job.retries["voice_generation"] = retries + 1
        if retries + 1 <= job.max_retries_per_stage:
            job.status = "retry_scheduled"
            job.error = str(exc)
            job.error_code = "VOICE_GENERATION_RETRY"
            _persist(job)
            return run_through_audio_gate(job_id, out_dir=out_dir)
        return _fail(job, "voice_generation", "VOICE_GENERATION_FAILED", str(exc))

    _advance(
        job,
        "voice_generation",
        {
            "narration_job_id": narration["job_id"],
            "audio_path": narration.get("audio_path"),
            "duration_seconds": narration.get("duration_seconds"),
            "voice_catalog_id": narration.get("voice_catalog_id"),
            "cost_usd": 0.0,
        },
    )

    # Audio quality
    audio_qc = validate_master_audio(
        wav_path=narration["audio_path"],
        display_script=script,
        spoken_transcript=narration.get("spoken_script") or spoken,
        word_timestamps=narration.get("word_timestamps") or [],
    )
    _advance(job, "audio_quality_validation", audio_qc)
    if not audio_qc.get("ready_for_video"):
        return _fail(
            job,
            "audio_quality_validation",
            "AUDIO_QUALITY_REJECTED",
            f"Audio QC failed: {[d.get('code') for d in audio_qc.get('defects') or []]}",
        )

    # Alignment + timeline
    srt_path = narration.get("srt_path")
    srt_text = Path(srt_path).read_text(encoding="utf-8") if srt_path and Path(srt_path).is_file() else ""
    cues = parse_srt(srt_text) if srt_text else []
    cap = verify_captions(
        caption_cues=cues,
        speech_words=narration.get("word_timestamps") or [],
        display_script=script,
        audio_duration=float(narration.get("duration_seconds") or 0),
    )
    timeline = build_from_master_narration(
        timeline_id=f"tl_{job.job_id}",
        narration=narration,
    )
    _advance(
        job,
        "word_phoneme_alignment",
        {
            "word_count": len(narration.get("word_timestamps") or []),
            "sentence_count": len(narration.get("sentence_timestamps") or []),
            "phoneme_timing_supported": False,
            "caption_verification": cap,
            "timeline_id": timeline.get("timeline_id"),
            "srt_path": srt_path,
        },
    )
    if not cap.get("passed"):
        return _fail(
            job,
            "word_phoneme_alignment",
            "CAPTION_ALIGNMENT_REJECTED",
            f"Caption verification failed with {cap.get('high_severity_count')} high defects.",
        )

    job.status = "awaiting_video_authorization"
    job.updated_at = _now()
    job.checkpoints["ready_for_gated_video"] = {
        "at": _now(),
        "message": "Audio + captions approved for local path. Video/lipsync require owner spend authorization.",
        "lipsync_strategy": strategy_report()["short_proof"],
    }
    _persist(job)
    return job.as_dict()


def mark_video_stage(
    job_id: str,
    *,
    video_path: str | None,
    lipsync_meta: dict[str, Any] | None,
    authorized: bool,
) -> dict[str, Any]:
    job = _load(job_id)
    if not job:
        raise KeyError(job_id)
    if not authorized:
        return _fail(job, "video_generation", "VIDEO_NOT_AUTHORIZED", "Owner spend authorization required.")
    if not video_path:
        return _fail(job, "video_generation", "VIDEO_MISSING", "No video asset provided.")
    _advance(job, "video_generation", {"video_path": video_path, "authorized": True})
    _advance(job, "lip_synchronization", lipsync_meta or {})
    return job.as_dict()


def run_final_inspection(
    job_id: str,
    *,
    media_path: str | Path | None = None,
    srt_text: str | None = None,
    lipsync_meta: dict[str, Any] | None = None,
    watch_listen_complete: bool = False,
    media_quality_accepted: bool = False,
) -> dict[str, Any]:
    job = _load(job_id)
    if not job:
        raise KeyError(job_id)
    narr_id = (job.checkpoints.get("voice_generation") or {}).get("narration_job_id")
    narration = get_narration(narr_id) if narr_id else None
    if srt_text is None:
        srt_path = (job.checkpoints.get("word_phoneme_alignment") or {}).get("srt_path")
        if srt_path and Path(srt_path).is_file():
            srt_text = Path(srt_path).read_text(encoding="utf-8")
    gates = run_acceptance_gates(
        media_path=media_path,
        narration=narration,
        srt_text=srt_text,
        lipsync_meta=lipsync_meta,
        review_meta={
            "owner_or_agent_watch_listen_complete": watch_listen_complete,
            "provider_success": bool(media_path),
            "media_quality_accepted": media_quality_accepted,
        },
    )
    _advance(job, "final_quality_inspection", gates)
    if not gates.get("passed"):
        return _fail(
            job,
            "final_quality_inspection",
            "FINAL_QC_REJECTED",
            f"Critical: {gates.get('critical_failures')}; high: {gates.get('high_failures')}",
        )
    job.status = "awaiting_owner_preview"
    job.stage = "owner_preview"
    job.updated_at = _now()
    _persist(job)
    return job.as_dict()


def approve_export(job_id: str, *, approved_by: str = "owner") -> dict[str, Any]:
    job = _load(job_id)
    if not job:
        raise KeyError(job_id)
    if job.stage not in {"owner_preview", "final_quality_inspection", "approved_export"}:
        return _fail(job, "approved_export", "PREVIEW_REQUIRED", "Owner preview/QC not complete.")
    if job.status == "failed":
        return _fail(job, "approved_export", "FAILED_JOB", "Cannot export a failed production.")
    qc = job.checkpoints.get("final_quality_inspection") or {}
    if not qc.get("passed"):
        return _fail(job, "approved_export", "QC_NOT_PASSED", "Final QC must pass before export.")
    _advance(job, "approved_export", {"approved_by": approved_by, "at": _now()})
    job.status = "exported"
    job.production_success = True
    job.media_quality_accepted = True
    job.updated_at = _now()
    _persist(job)
    return job.as_dict()


def resume_production_job(job_id: str, *, out_dir: str | Path) -> dict[str, Any]:
    """Checkpoint recovery: resume from last successful stage without claiming success."""
    job = _load(job_id)
    if not job:
        raise KeyError(job_id)
    if job.production_success:
        return job.as_dict()
    # If failed at/after audio, rebuild audio gate; video stages need explicit assets
    if job.stage in {
        "script",
        "pronunciation_validation",
        "voice_generation",
        "audio_quality_validation",
        "word_phoneme_alignment",
    } or job.status in {"failed", "retry_scheduled", "created"}:
        job.status = "resuming"
        _persist(job)
        return run_through_audio_gate(job_id, out_dir=out_dir)
    job.history.append({"at": _now(), "event": "resume_noop", "stage": job.stage})
    _persist(job)
    return job.as_dict()
