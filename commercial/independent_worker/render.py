"""Render a commercial job only after license and readiness gates pass."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from commercial.independent_worker.readiness import commercial_blockers
from commercial.independent_worker.store import JobStore


class CommercialRenderError(RuntimeError):
    pass


def ensure_backend_path() -> None:
    backend = Path(__file__).resolve().parents[2] / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))


def render_production_job(job: dict, store: JobStore) -> dict:
    from commercial.production.engine import render_production
    from commercial.production.readiness import production_blockers

    blockers = production_blockers()
    if blockers:
        raise CommercialRenderError("production is not ready: " + "; ".join(blockers))
    payload = job.get("payload") or {}
    script = str(payload.get("script") or "").strip()
    if not script:
        raise CommercialRenderError("approved script is required")
    job_dir = store.root / "production" / str(job["job_id"])
    produced = render_production(
        job_dir=job_dir,
        script=script,
        voice=str(payload.get("voice") or "female"),
        speech_rate=str(payload.get("speech_rate") or "natural"),
        presenter=str(payload.get("presenter") or "realistic-human"),
        style=str(payload.get("style") or "realistic_human"),
        pronunciations=payload.get("pronunciations") if isinstance(payload.get("pronunciations"), dict) else None,
        cta_url=str(payload.get("cta_url") or "https://getamicor.com"),
    )
    commercial = Path(str(produced["commercial"]))
    data = commercial.read_bytes()
    digest = store.publish_artifact(
        job["job_id"],
        str(job.get("worker_id") or ""),
        int(job.get("attempts") or 0),
        data,
    )
    return {
        "sha256": digest,
        "duration_seconds": produced["validation"]["duration_seconds"],
        "path": str(store.artifact_path(job["job_id"])),
        "summary": produced,
    }


def render_studio_production_job(job: dict, store: JobStore) -> dict:
    from commercial.production.engine import ProductionError
    from commercial.production.studio_job import render_studio_job

    payload = dict(job.get("payload") or {})
    tenant_id = str(job.get("tenant_id") or "").strip()
    payload_tenant = str(payload.get("tenant_id") or "").strip()
    if not tenant_id or (payload_tenant and payload_tenant != tenant_id):
        raise CommercialRenderError("studio production tenant does not match the job tenant")
    payload["tenant_id"] = tenant_id
    job_dir = store.root / "studio" / str(job["job_id"])
    try:
        produced = render_studio_job(payload, job_dir)
    except ProductionError as exc:
        raise CommercialRenderError(str(exc)) from exc
    commercial = Path(str(produced["commercial"]))
    data = commercial.read_bytes()
    digest = store.publish_artifact(
        job["job_id"],
        str(job.get("worker_id") or ""),
        int(job.get("attempts") or 0),
        data,
    )
    return {
        "sha256": digest,
        "duration_seconds": produced["validation"]["duration_seconds"],
        "path": str(store.artifact_path(job["job_id"])),
        "summary": produced,
    }


def render_commercial_job(job: dict, store: JobStore) -> dict:
    blockers = commercial_blockers()
    if blockers:
        raise CommercialRenderError("commercial production is not ready: " + "; ".join(blockers))
    payload = job.get("payload") or {}
    script = str(payload.get("script") or "").strip()
    if not script:
        raise CommercialRenderError("approved script is required")
    ensure_backend_path()
    from app.core.nova.creative_studio.customer_commercial import render_existing_asset_commercial

    produced = render_existing_asset_commercial(
        project_id=str(payload.get("project_id") or job["job_id"]),
        script=script,
        speech_rate=str(payload.get("speech_rate") or "natural"),
        cta_url=str(payload.get("cta_url") or "https://getamicor.com"),
    )
    commercial = Path(str(produced["commercial"]))
    if not commercial.is_file() or commercial.stat().st_size <= 0:
        raise CommercialRenderError("renderer did not produce a media file")
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(commercial)],
        text=True,
    ).strip()
    audio = subprocess.check_output(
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
            str(commercial),
        ],
        text=True,
    ).strip()
    duration = float(probe)
    if audio != "audio" or not 28.0 <= duration <= 32.0:
        raise CommercialRenderError("rendered file failed 30s audio validation")
    data = commercial.read_bytes()
    digest = store.publish_artifact(
        job["job_id"],
        str(job.get("worker_id") or ""),
        int(job.get("attempts") or 0),
        data,
    )
    return {"sha256": digest, "duration_seconds": duration, "path": str(store.artifact_path(job["job_id"]))}
