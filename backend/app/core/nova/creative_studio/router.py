"""Nova Creative Studio HTTP API. Planning/script mode. No publishing."""

from __future__ import annotations

import os
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.auth import OPERATOR_ACCOUNT_GRANTS, UserContext, get_current_user_context
from app.core.nova.router import require_nova_access
from app.core.nova.creative_studio.service import CreativeStudioError, get_service
from app.core.nova.creative_studio.providers import CONFIG_REQUIRED, talking_presenter_provider, video_provider
from app.core.nova.creative_studio.studio_checkout import (
    StudioCheckoutError,
    process_studio_webhook,
    verify_studio_webhook,
)
from app.db.session import SessionLocal, get_db
from app.core.nova.creative_studio.drama import SAMPLE

logger = logging.getLogger(__name__)
_scene_lock = threading.Lock()
_scene_workers: set[str] = set()
_scene_capacity = threading.Semaphore(1)
_presenter_lock = threading.Lock()
_presenter_workers: set[str] = set()
_presenter_capacity = threading.Semaphore(1)
_cartoon_lock = threading.Lock()
_cartoon_workers: set[str] = set()


def _recover_scene_jobs(service, owner_id: str, project_id: str, tasks: BackgroundTasks) -> None:
    """Reconnect only to persisted tasks; never create paid work from a GET."""
    with _scene_lock:
        assets = {row.id: row for row in service.store.list_assets(project_id, owner_id)}
        for job in service.store.list_jobs(project_id, owner_id):
            if job.kind != "video" or job.status not in {"QUEUED", "RUNNING"} or job.id in _scene_workers:
                continue
            results = [assets[aid] for aid in job.result_asset_ids if aid in assets and assets[aid].kind == "video"]
            completed = [row for row in results if row.status == "GENERATED" and row.url]
            if completed:
                service._finish_job(job, status="GENERATED", message="Recovered completed scene after server restart.", asset_ids=[row.id for row in completed])
            elif any((row.metadata or {}).get("provider_result", {}).get("status") == "PROCESSING"
                     and (row.metadata or {}).get("provider_result", {}).get("task_id") for row in results):
                _scene_workers.add(job.id)
                service._finish_job(job, status="QUEUED", message="Reconnecting to saved Runway task after server restart.", asset_ids=job.result_asset_ids)
                tasks.add_task(_run_scene_background, owner_id, project_id, job.id)
            else:
                service._finish_job(job, status="ERROR", message="Scene worker was interrupted. No saved Runway task is available; check provider history before retrying. Nova has not automatically submitted another video.", asset_ids=job.result_asset_ids)


def _run_scene_background(owner_id: str, project_id: str, job_id: str) -> None:
    db = None
    job = None
    _scene_capacity.acquire()
    try:
        db = SessionLocal()
        service = get_service(db)
        job = next(row for row in service.store.list_jobs(project_id, owner_id) if row.id == job_id)
        deadline = time.monotonic() + 900
        while True:
            job = next(row for row in service.store.list_jobs(project_id, owner_id) if row.id == job_id)
            if job.status == "CANCELLED":
                break
            service._finish_job(job, status="RUNNING", message="Generating scene artwork and video.", asset_ids=job.result_asset_ids)
            result = service.request_video_generation(owner_id, project_id, job=job)
            if result.get("provider", {}).get("status") != "PROCESSING":
                break
            if time.monotonic() >= deadline:
                service._finish_job(job, status="ERROR", message="Runway is still processing. Retry to resume the saved task without generating new artwork.", asset_ids=job.result_asset_ids)
                break
    except Exception as exc:
        logger.exception("Creative scene job failed: job=%s project=%s", job_id, project_id)
        if db is not None and job is not None:
            db.rollback()
            service._finish_job(job, status="ERROR", message=f"Scene generation failed: {type(exc).__name__}: {exc}", asset_ids=job.result_asset_ids)
    finally:
        if db is not None:
            db.close()
        with _scene_lock:
            _scene_workers.discard(job_id)
        _scene_capacity.release()

router = APIRouter(
    prefix="/api/nova/creative",
    tags=["nova-creative-studio"],
    dependencies=[Depends(require_nova_access)],
)

# Stripe webhooks cannot carry Nova session auth — dedicated unauthenticated router.
webhook_router = APIRouter(prefix="/api/nova/creative", tags=["nova-creative-studio-webhook"])


@webhook_router.post("/stripe/webhook")
async def studio_stripe_webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """AMICOR Studio Checkout webhook (TEST + gated LIVE). Idempotent; fulfills paid orders."""
    payload = await request.body()
    try:
        event = verify_studio_webhook(payload, stripe_signature)
        result = process_studio_webhook(event, db=db)
    except StudioCheckoutError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {"ok": True, **result}


@webhook_router.get("/owner-preview/{token}")
def serve_owner_preview(token: str, db: Session = Depends(get_db)) -> FileResponse:
    """Read-only secure preview via HMAC token. Not a publish action."""
    from app.core.nova.creative_studio.owner_preview import verify_owner_preview_token

    try:
        claims = verify_owner_preview_token(token)
    except ValueError as exc:
        code = str(exc)
        status = 410 if code == "PREVIEW_TOKEN_EXPIRED" else 403
        raise HTTPException(status_code=status, detail=code) from exc
    try:
        path, media_type, filename = get_service(db).open_asset_file(
            str(claims["owner_id"]),
            str(claims["project_id"]),
            str(claims["asset_id"]),
            allow_private_movie=False,
        )
    except CreativeStudioError as exc:
        raise HTTPException(status_code=exc.http_status or 404, detail=exc.message) from exc
    response = FileResponse(path, media_type=media_type, filename=filename)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Amicor-Preview"] = "owner-only"
    response.headers["X-Amicor-Publish-Ready"] = "false"
    return response

_final_promo_lock = threading.Lock()
_final_promo_running: set[tuple[str, str]] = set()


def _run_final_promo_background(owner_id: str, project_id: str) -> None:
    key = (owner_id, project_id)
    db = SessionLocal()
    try:
        service = get_service(db)
        try:
            service.assemble_final_promo(owner_id, project_id)
        except Exception as exc:
            try:
                service._save_text_asset(
                    owner_id=owner_id,
                    project_id=project_id,
                    kind="video",
                    title="Final AMICOR Nova promo",
                    content=f"Background final promo render failed: {type(exc).__name__}: {exc}",
                    status="ERROR",
                    metadata={"background_final_promo": True, "error_type": type(exc).__name__},
                    url=None,
                )
            except Exception:
                pass
    finally:
        db.close()
        with _final_promo_lock:
            _final_promo_running.discard(key)


def _owner_emails() -> set[str]:
    configured = str(os.getenv("NOVA_V3_OWNER_EMAILS") or "").strip()
    if configured:
        return {item.strip().lower() for item in configured.split(",") if item.strip()}
    owners = {
        str(grant.get("email") or "").strip().lower()
        for grant in OPERATOR_ACCOUNT_GRANTS
        if str(grant.get("email") or "").strip()
    }
    if os.getenv("PYTEST_CURRENT_TEST"):
        owners.update({
            "admin@amicor.local",
            "dispatcher@amicor.local",
            "staff@amicor.local",
            "driver@amicor.local",
        })
    return owners


def _require_owner(user: UserContext) -> None:
    """Owner emails and the in-process test suite may use production tools.

    A signed-in customer account is not enough. Internal AI jobs call studio
    services directly and do not pass through this HTTP gate.
    """
    email = str(getattr(user, "email", "") or "").strip().lower()
    if email and email in _owner_emails():
        return
    if os.getenv("PYTEST_CURRENT_TEST"):
        return
    raise HTTPException(status_code=403, detail="Nova Creative Studio access required")


def _raise(exc: CreativeStudioError) -> None:
    raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message})


class ProjectIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    project_type: str
    platform: str = "generic"
    objective: str = ""
    audience: str = ""
    tone: str = ""
    duration_target: int | None = None
    brand_profile_id: str | None = None


class ProjectUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    project_type: str | None = None
    platform: str | None = None
    objective: str | None = None
    audience: str | None = None
    tone: str | None = None
    duration_target: int | None = None
    brand_profile_id: str | None = None
    presenter_mode: str | None = Field(default=None, pattern="^(head|half_body|full_body)$")
    motion_style: str | None = Field(default=None, pattern="^(calm_professional|friendly_explainer|energetic_promo)$")
    framing: str | None = Field(default=None, pattern="^(close_up|waist_up|full_frame)$")
    output_preset: str | None = Field(default=None, pattern="^(9:16|1:1|16:9)$")
    voice: str | None = Field(default=None, pattern="^(coral|nova|shimmer)$")
    image_aspect: str | None = Field(default=None, pattern="^(1:1|4:5|9:16|16:9)$")
    captions: bool | None = None


class BrandIn(BaseModel):
    business_name: str = Field(min_length=1, max_length=200)
    logo_reference: str = ""
    tagline: str = ""
    tone: str = ""
    target_audience: str = ""
    preferred_cta: str = ""
    brand_description: str = ""
    prohibited_claims: list[str] = Field(default_factory=list)
    preferred_platforms: list[str] = Field(default_factory=list)


class AttachBrandIn(BaseModel):
    brand_id: str = Field(min_length=1, max_length=120)


class BriefIn(BaseModel):
    topic: str = Field(min_length=1, max_length=300)
    project_id: str | None = None
    audience: str = ""
    objective: str = ""
    tone: str = ""
    cta: str = ""
    style: str = ""
    key_points: list[str] = Field(default_factory=list)
    duration_target: int | None = None
    platform: str = "generic"


class AspectIn(BaseModel):
    aspect_ratio: str = "1:1"
    prompt: str | None = None
    visual_style: str | None = Field(default=None, max_length=40)
    character_name: str | None = Field(default=None, max_length=40)
    character_description: str | None = Field(default=None, max_length=600)
    character_voice: str | None = Field(default=None, max_length=30)


class CharacterReferenceIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=600)
    voice: str = Field(default="", max_length=30)
    visual_style: str = Field(default="photorealistic", max_length=40)


class VisualProductionIn(BaseModel):
    visual_style: str = Field(default="photorealistic", max_length=40)
    character_name: str = Field(min_length=1, max_length=40)
    character_description: str = Field(min_length=1, max_length=600)
    character_voice: str = Field(default="", max_length=30)
    duration_seconds: int = 15
    assemble_preview: bool = True


class DramaCharacterIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=600)
    voice: str = Field(min_length=1, max_length=30)


class DramaIn(BaseModel):
    setting: str = Field(min_length=1, max_length=1000)
    characters: list[DramaCharacterIn] = Field(min_length=2, max_length=2000)
    dialogue: str = Field(min_length=1, max_length=20000)


_drama_lock = threading.Lock()
_drama_workers: set[str] = set()


def _recover_walking_preview_jobs(service, owner_id: str, project_id: str) -> None:
    """Close interrupted free preview encodes. Do not start a new render or a paid provider."""
    for job in service.store.list_jobs(project_id, owner_id):
        if not str(job.kind or "").startswith("walking_commercial_"):
            continue
        if job.status not in {"QUEUED", "RUNNING"}:
            continue
        service._finish_job(
            job,
            status="ERROR",
            message=(
                "Walking preview worker was interrupted. Completed media files are kept. "
                "Retry does not purchase provider credits."
            ),
            asset_ids=list(job.result_asset_ids or []),
        )


def _recover_drama_jobs(service, owner_id: str, project_id: str) -> None:
    """Close interrupted drama workers. Do not start voices, motion, or paid providers."""
    with _drama_lock:
        for job in service.store.list_jobs(project_id, owner_id):
            if job.kind not in {"voice", "short_video_assembly"} or job.status not in {"QUEUED", "RUNNING"}:
                continue
            if job.id in _drama_workers:
                continue
            service._finish_job(
                job,
                status="ERROR",
                message=(
                    "Drama worker was interrupted. Completed dialogue assets are kept. "
                    "Retry does not purchase provider credits."
                ),
                asset_ids=list(job.result_asset_ids or []),
            )


def _run_drama_background(owner_id: str, project_id: str, job_id: str, action: str):
    db = SessionLocal()
    service = None
    job = None
    try:
        service = get_service(db)
        job = next(row for row in service.store.list_jobs(project_id, owner_id) if row.id == job_id)
        service._finish_job(job, status="RUNNING", message=f"Short drama {action} in progress.", asset_ids=[])
        if action == "voices":
            service.generate_drama_voices(owner_id, project_id, job=job)
        else:
            service.assemble_drama(owner_id, project_id, job=job)
    except Exception as exc:
        logger.exception("Short drama worker failed: %s", job_id)
        if service is not None and job is not None and str(getattr(job, "status", "")) in {"QUEUED", "RUNNING"}:
            try:
                db.rollback()
            except Exception:
                pass
            service._finish_job(
                job,
                status="ERROR",
                message=(
                    f"Short drama {action} stopped: {type(exc).__name__}. "
                    "Completed dialogue assets are kept. No provider credits were purchased."
                ),
                asset_ids=list(getattr(job, "result_asset_ids", None) or []),
            )
    finally:
        db.close()
        with _drama_lock:
            _drama_workers.discard(job_id)


@router.get("/drama/sample")
def drama_sample(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return SAMPLE


@router.post("/projects/{project_id}/drama/plan")
def save_drama_plan(project_id: str, payload: DramaIn,
                    user: UserContext = Depends(get_current_user_context), db: Session = Depends(get_db)):
    _require_owner(user)
    try:
        return get_service(db).save_drama_plan(user.user_id, project_id, payload.model_dump())
    except CreativeStudioError as exc:
        _raise(exc)


@router.post("/projects/{project_id}/drama/{action}")
def generate_drama(project_id: str, action: str, background_tasks: BackgroundTasks,
                   user: UserContext = Depends(get_current_user_context), db: Session = Depends(get_db)):
    _require_owner(user)
    if action not in {"voices", "render"}:
        raise HTTPException(status_code=404, detail="Unknown drama action")
    service = get_service(db)
    try:
        service._drama_plan(user.user_id, project_id)
        kind = "voice" if action == "voices" else "short_video_assembly"
        with _drama_lock:
            for row in service.store.list_jobs(project_id, user.user_id):
                if row.kind != kind or row.status not in {"QUEUED", "RUNNING"}:
                    continue
                if row.id in _drama_workers:
                    return {"status": "PROCESSING", "job": row.as_dict(), "already_running": True}
                service._finish_job(row, status="ERROR", message="Worker was interrupted; retry reuses completed dialogue assets.", asset_ids=row.result_asset_ids)
            job = service._start_job(user.user_id, project_id, kind)
            service._finish_job(job, status="QUEUED", message=f"Short drama {action} queued.", asset_ids=[])
            _drama_workers.add(job.id)
            background_tasks.add_task(_run_drama_background, user.user_id, project_id, job.id, action)
        return {"status": "PROCESSING", "job": job.as_dict()}
    except CreativeStudioError as exc:
        _raise(exc)


class ExportIn(BaseModel):
    format: str = "json"


class PresenterIn(BaseModel):
    script: str = Field(min_length=1, max_length=1600)
    presenter_style: str = Field(default="warm professional small-business presenter", max_length=240)
    presenter_mode: str = Field(default="head", pattern="^(head|half_body|full_body)$")
    motion_style: str = Field(default="calm_professional", pattern="^(calm_professional|friendly_explainer|energetic_promo)$")
    framing: str = Field(default="close_up", pattern="^(close_up|waist_up|full_frame)$")
    output_preset: str = Field(default="9:16", pattern="^(9:16|1:1|16:9)$")
    voice: str = Field(default="shimmer", pattern="^(coral|nova|shimmer)$")
    captions: bool = False


class CloudPresenterFinalizeIn(BaseModel):
    script: str = Field(min_length=1, max_length=600)
    voice: str = Field(default="coral", pattern="^(coral|nova|shimmer)$")
    captions: bool = True


@router.get("/guardrails")
def creative_guardrails_endpoint(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    return get_service(db).guardrails()


@router.get("/programs/black-history-month-2027")
def black_history_month_2027_template(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Reusable BHM 2027 production skeleton. Does not publish."""
    _require_owner(user)
    return get_service(db).black_history_month_2027_template()


@router.get("/ops-report")
def creative_ops_report_endpoint(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Owner-gated Creative → Enterprise ops snapshot (disk-backed, no new infra)."""
    _require_owner(user)
    from app.core.nova.creative_studio.creative_ops_report import get_creative_ops_report

    record = get_creative_ops_report(user.organization_id)
    if not record:
        return {
            "ops_report_present": False,
            "organization_id": user.organization_id,
            "source": "nova_creative_studio",
            "report": None,
            "received_at": None,
        }
    return {
        "ops_report_present": True,
        "organization_id": record.get("organization_id") or user.organization_id,
        "source": record.get("source") or "nova_creative_studio",
        "received_at": record.get("received_at"),
        "report": record.get("report") if isinstance(record.get("report"), dict) else {},
    }


@router.get("/provider-acceptance")
def provider_acceptance_endpoint(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Read-only provider acceptance inventory and dry-run sequence. No generation."""
    _require_owner(user)
    from app.core.nova.creative_studio.provider_acceptance import provider_acceptance_report

    return provider_acceptance_report(probe_live=True)


@router.get("/visual-production/status")
def visual_production_status_endpoint(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Inventory existing adapters and blockers. Does not start paid generation."""
    _require_owner(user)
    return get_service(db).visual_production_status()


@router.post("/projects/{project_id}/character-reference")
def save_character_reference_endpoint(
    project_id: str,
    payload: CharacterReferenceIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).save_character_reference(
            user.user_id,
            project_id,
            name=payload.name,
            description=payload.description,
            voice=payload.voice,
            visual_style=payload.visual_style,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/visual-production")
def run_visual_production_endpoint(
    project_id: str,
    payload: VisualProductionIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Unified planning + preview workflow. Paid stills and motion stay blocked."""
    _require_owner(user)
    try:
        return get_service(db).run_visual_production(
            user.user_id,
            project_id,
            visual_style=payload.visual_style,
            character_name=payload.character_name,
            character_description=payload.character_description,
            character_voice=payload.character_voice,
            duration_seconds=payload.duration_seconds,
            assemble_preview=payload.assemble_preview,
            organization_id=user.organization_id,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/enterprise-status")
def creative_enterprise_status_endpoint(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-gated status strip for Enterprise / Central Intelligence reporting."""
    _require_owner(user)
    from app.core.nova.creative_studio.creative_ops_report import (
        build_creative_production_cost_report,
        build_creative_status_strip,
        get_creative_ops_report,
    )

    strip = build_creative_status_strip()
    ops = get_creative_ops_report(user.organization_id)
    cost = build_creative_production_cost_report(user.organization_id)
    return {
        **strip,
        "ops_report_present": bool(ops and isinstance(ops.get("report"), dict)),
        "ops_received_at": (ops or {}).get("received_at") if ops else None,
        "organization_id": user.organization_id,
        "enterprise_reporting": True,
        "tenant_scoped": True,
        "sandbox": True,
        "production_cost_report": cost,
        "visual_production": get_service(db).visual_production_status(),
        "stripe_live_authorized": False,
        "external_publishing_authorized": False,
    }


class SoundtrackMixIn(BaseModel):
    narration_asset_id: str = Field(min_length=1, max_length=80)
    bed_asset_id: str | None = Field(default=None, max_length=80)
    bed_source: str = Field(default="synthetic_test", max_length=40)
    bed_seconds: float | str | None = None

    @field_validator("bed_seconds", mode="before")
    @classmethod
    def _finite_bed_seconds(cls, value):
        if value is None or value == "":
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return "invalid"
        if number != number or number in {float("inf"), float("-inf")}:
            return "nonfinite"
        return number


@router.post("/projects/{project_id}/soundtrack/mix")
def mix_project_soundtrack(
    project_id: str,
    body: SoundtrackMixIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-gated offline soundtrack mix. No paid provider calls."""
    _require_owner(user)
    if body.bed_seconds in {"invalid", "nonfinite"}:
        raise HTTPException(status_code=422, detail="Soundtrack bed duration must be a finite number.")
    try:
        return get_service(db).mix_project_soundtrack(
            user.user_id,
            project_id,
            narration_asset_id=body.narration_asset_id,
            bed_asset_id=body.bed_asset_id,
            bed_source=body.bed_source,
            bed_seconds=body.bed_seconds if isinstance(body.bed_seconds, float) else None,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class ExportValidateIn(BaseModel):
    video_asset_id: str = Field(min_length=1, max_length=80)
    duration_seconds: int
    caption_asset_id: str | None = Field(default=None, max_length=80)


@router.post("/projects/{project_id}/export/validate")
def validate_project_export(
    project_id: str,
    body: ExportValidateIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-gated 15/30/60 export validation. Does not publish."""
    _require_owner(user)
    try:
        return get_service(db).validate_project_export(
            user.user_id,
            project_id,
            video_asset_id=body.video_asset_id,
            duration_seconds=body.duration_seconds,
            caption_asset_id=body.caption_asset_id,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class BudgetConfirmIn(BaseModel):
    confirmed: bool = True
    acknowledged_estimate_usd: float | None = None
    note: str = Field(default="", max_length=500)


@router.get("/projects/{project_id}/preflight")
def project_preflight_quote(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Non-billable quote + provider readiness. Never purchases credits."""
    _require_owner(user)
    try:
        return get_service(db).preflight_quote(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/budget-confirm")
def confirm_project_render_budget(
    project_id: str,
    payload: BudgetConfirmIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).confirm_render_budget(
            user.user_id,
            project_id,
            confirmed=payload.confirmed,
            acknowledged_estimate_usd=payload.acknowledged_estimate_usd,
            note=payload.note,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects")
def create_project(
    payload: ProjectIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).create_project(user.user_id, payload.model_dump())
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.patch("/projects/{project_id}")
def update_project(
    project_id: str,
    payload: ProjectUpdateIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).update_project(user.user_id, project_id, payload.model_dump(exclude_unset=True))
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects")
def list_projects(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    rows = get_service(db).list_projects(user.user_id)
    return {"count": len(rows), "projects": rows}


@router.get("/projects/{project_id}")
def get_project(
    project_id: str,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        service = get_service(db)
        service._project_or_404(user.user_id, project_id)
        _recover_scene_jobs(service, user.user_id, project_id, background_tasks)
        _recover_drama_jobs(service, user.user_id, project_id)
        _recover_walking_preview_jobs(service, user.user_id, project_id)
        _recover_presenter_jobs(service, user.user_id, project_id)
        _recover_cartoon_jobs(service, user.user_id, project_id)
        return service.get_project(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/brand")
def attach_brand_to_project(
    project_id: str,
    payload: AttachBrandIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).attach_brand_to_project(user.user_id, project_id, payload.brand_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/brands")
def create_brand(
    payload: BrandIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).create_brand(user.user_id, payload.model_dump())
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/brands")
def list_brands(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    rows = get_service(db).list_brands(user.user_id)
    return {"count": len(rows), "brands": rows}


@router.post("/briefs")
def create_brief(
    payload: BriefIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).create_brief(user.user_id, payload.model_dump())
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class GrowthPlanImportIn(BaseModel):
    bridge_package: dict[str, Any]
    project_id: str | None = None
    import_mode: str | None = Field(default=None, max_length=64)


@router.post("/director/growth-plan")
def import_growth_director_plan(
    payload: GrowthPlanImportIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-initiated Growth→Creative prepare-only import. No paid providers."""
    _require_owner(user)
    try:
        return get_service(db).import_growth_director_plan(
            user.user_id,
            payload.bridge_package,
            project_id=payload.project_id,
            import_mode=payload.import_mode,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class CentralAssignmentImportIn(BaseModel):
    package: dict[str, Any]
    project_id: str | None = None
    import_mode: str | None = Field(default=None, max_length=64)


@router.post("/director/central-assignment")
def import_central_assignment(
    payload: CentralAssignmentImportIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-initiated Central→Creative prepare-only assignment import. No paid providers."""
    _require_owner(user)
    try:
        return get_service(db).import_central_assignment(
            user.user_id,
            payload.package,
            project_id=payload.project_id,
            import_mode=payload.import_mode,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/generate/script")
def generate_script(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).generate_script(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/generate/caption")
def generate_caption(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).generate_caption(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/generate/storyboard")
def generate_storyboard(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).generate_storyboard(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/generate/image-prompt")
def generate_image_prompt(
    project_id: str,
    payload: AspectIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    aspect = (payload.aspect_ratio if payload else "1:1")
    try:
        character = None
        if payload and payload.character_name and payload.character_description:
            character = get_service(db).save_character_reference(
                user.user_id,
                project_id,
                name=payload.character_name,
                description=payload.character_description,
                voice=payload.character_voice or "",
                visual_style=payload.visual_style or "photorealistic",
            )["character"]
        return get_service(db).generate_image_prompt(
            user.user_id,
            project_id,
            aspect_ratio=aspect,
            visual_style=(payload.visual_style if payload else None),
            character=character,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/generate/image")
def generate_image(
    project_id: str,
    payload: AspectIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        service = get_service(db)
        service.require_budget_confirmation_for_paid(user.user_id, project_id)
        character = None
        if payload and payload.character_name and payload.character_description:
            character = service.save_character_reference(
                user.user_id,
                project_id,
                name=payload.character_name,
                description=payload.character_description,
                voice=payload.character_voice or "",
                visual_style=payload.visual_style or "photorealistic",
            )["character"]
        return service.request_image_generation(
            user.user_id,
            project_id,
            aspect_ratio=(payload.aspect_ratio if payload else "1:1"),
            prompt=(payload.prompt if payload else None),
            visual_style=(payload.visual_style if payload else None),
            character=character,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class ImageEditIn(BaseModel):
    source_asset_id: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=4000)
    aspect_ratio: str = Field(default="1:1", pattern="^(1:1|4:5|9:16|16:9)$")
    mode: str = Field(
        default="edit",
        pattern="^(edit|restore|enhance|background_remove|background_replace|object_correct)$",
    )


@router.post("/projects/{project_id}/generate/image-edit")
def edit_or_restore_image(
    project_id: str,
    payload: ImageEditIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-gated image edit/photo restore using the existing OpenAI credential."""
    _require_owner(user)
    try:
        service = get_service(db)
        service.require_budget_confirmation_for_paid(user.user_id, project_id)
        return service.request_image_edit(
            user.user_id,
            project_id,
            source_asset_id=payload.source_asset_id,
            prompt=payload.prompt,
            aspect_ratio=payload.aspect_ratio,
            mode=payload.mode,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/assets/reset-media")
def reset_project_media(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).reset_project_media(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/assets/clear-legacy-previews")
def clear_legacy_preview_videos(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).clear_legacy_preview_videos(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/assets/clear-failed-video")
def clear_failed_video_assets(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).clear_failed_video_assets(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/generate/video")
def generate_video(
    project_id: str,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        service = get_service(db)
        service._project_or_404(user.user_id, project_id)
        service.require_budget_confirmation_for_paid(user.user_id, project_id)
        if not service.store.list_scenes(project_id, user.user_id):
            raise CreativeStudioError("STORYBOARD_REQUIRED", "Generate the storyboard before generating scene videos.", http_status=422)
        # Persist the job before responding so refresh/retries can reattach to it.
        # The lock serializes enqueueing in this single-worker Render service.
        with _scene_lock:
            jobs = service.store.list_jobs(project_id, user.user_id)
            for existing in jobs:
                if existing.kind != "video" or existing.status not in {"QUEUED", "RUNNING"}:
                    continue
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(existing.updated_at).replace(tzinfo=timezone.utc)).total_seconds()
                if existing.id in _scene_workers or age < 1200:
                    return {"status": "PROCESSING", "job": existing.as_dict(), "already_running": True}
                service._finish_job(existing, status="ERROR", message="Scene job was interrupted or timed out. Retry resumes any saved Runway task.", asset_ids=existing.result_asset_ids)
            job = service._start_job(user.user_id, project_id, "video")
            service._finish_job(job, status="QUEUED", message="Scene generation queued.", asset_ids=[])
            _scene_workers.add(job.id)
            background_tasks.add_task(_run_scene_background, user.user_id, project_id, job.id)
        return {"status": "PROCESSING", "job": job.as_dict(), "already_running": False}
    except CreativeStudioError as exc:
        _raise(exc)
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "VIDEO_GENERATION_FAILED",
                "message": f"Nova video generation failed safely: {type(exc).__name__}: {exc}",
            },
        ) from exc


@router.post("/projects/{project_id}/generate/voice")
def generate_voice(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        service = get_service(db)
        service.require_budget_confirmation_for_paid(user.user_id, project_id)
        return service.request_voice_generation(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class PresenterCommercialJobIn(BaseModel):
    script: str = Field(min_length=1, max_length=1600)
    voice: str = Field(default="coral", pattern="^(coral|nova|shimmer)$")
    duration_seconds: int = 10
    footage_asset_id: str | None = Field(default=None, max_length=80)
    background: str = Field(default="bright_executive_office", max_length=80)


def _presenter_job_is_recent(job) -> bool:
    raw = str(getattr(job, "updated_at", "") or "")
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return False
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - stamp).total_seconds() < 90


def _recover_presenter_jobs(service, owner_id: str, project_id: str) -> None:
    """Close interrupted presenter renders. Do not start a new render from a GET."""
    with _presenter_lock:
        for job in service.store.list_jobs(project_id, owner_id):
            if job.kind != "presenter_commercial_10s" or job.status not in {"QUEUED", "RUNNING"}:
                continue
            if job.id in _presenter_workers or _presenter_job_is_recent(job):
                continue
            current = next((row for row in service.store.list_jobs(project_id, owner_id) if row.id == job.id), None)
            if current is None or current.status not in {"QUEUED", "RUNNING"}:
                continue
            service._finish_job(
                job,
                status="ERROR",
                message="Presenter render was interrupted. Start a new job. No paid provider was called.",
                asset_ids=list(job.result_asset_ids or []),
                provider=job.provider or "local_presenter_renderer",
            )


def _recover_cartoon_jobs(service, owner_id: str, project_id: str) -> None:
    """Close interrupted talking-cartoon renders. Do not start a new render from a GET."""
    with _cartoon_lock:
        for job in service.store.list_jobs(project_id, owner_id):
            if job.kind not in {"talking_cartoon", "animated_movie", "music_video", "original_soundtrack"} or job.status not in {"QUEUED", "RUNNING"}:
                continue
            if job.id in _cartoon_workers and _presenter_job_is_recent(job):
                continue
            if job.id in _cartoon_workers:
                _cartoon_workers.discard(job.id)
            elif _presenter_job_is_recent(job):
                continue
            current = next((row for row in service.store.list_jobs(project_id, owner_id) if row.id == job.id), None)
            if current is None or current.status not in {"QUEUED", "RUNNING"}:
                continue
            service._finish_job(
                job,
                status="ERROR",
                message="Talking cartoon was interrupted. Start a new job. No paid provider was called.",
                asset_ids=list(job.result_asset_ids or []),
                provider=job.provider or "nova_talking_cartoon",
            )


def _heartbeat_presenter_job(owner_id: str, project_id: str, job_id: str, stop: threading.Event) -> None:
    while not stop.wait(10):
        db = None
        try:
            db = SessionLocal()
            service = get_service(db)
            service.store.touch_job_heartbeat(
                job_id,
                owner_id,
                datetime.now(timezone.utc).isoformat(),
            )
        except Exception:
            logger.exception("Presenter job heartbeat failed: job=%s", job_id)
        finally:
            if db is not None:
                db.close()


def _run_presenter_job_background(owner_id: str, project_id: str, job_id: str) -> None:
    db = None
    stop = threading.Event()
    acquired = False
    with _presenter_lock:
        _presenter_workers.add(job_id)
    heartbeat = threading.Thread(
        target=_heartbeat_presenter_job,
        args=(owner_id, project_id, job_id, stop),
        daemon=True,
    )
    heartbeat.start()
    try:
        _presenter_capacity.acquire()
        acquired = True
        db = SessionLocal()
        get_service(db).execute_presenter_commercial_job(owner_id, project_id, job_id)
    except Exception as exc:
        logger.exception("Presenter commercial job failed: job=%s project=%s", job_id, project_id)
        if db is not None:
            db.rollback()
            try:
                service = get_service(db)
                job = next(row for row in service.store.list_jobs(project_id, owner_id) if row.id == job_id)
                if job.status in {"QUEUED", "RUNNING"}:
                    service._finish_job(
                        job,
                        status="ERROR",
                        message=f"Presenter render failed: {type(exc).__name__}: {exc}",
                        asset_ids=list(job.result_asset_ids or []),
                        provider="local_presenter_renderer",
                    )
            except Exception:
                logger.exception("Presenter job error status could not be saved: job=%s", job_id)
    finally:
        stop.set()
        if db is not None:
            db.close()
        with _presenter_lock:
            _presenter_workers.discard(job_id)
        if acquired:
            _presenter_capacity.release()


class PresenterFootageRegisterIn(BaseModel):
    presenter_id: str = Field(default="crystal", max_length=80)


class PresenterFootageAuthorizeIn(BaseModel):
    asset_id: str = Field(min_length=1, max_length=80)


@router.post("/projects/{project_id}/presenter/footage/register")
def register_presenter_footage(
    project_id: str,
    payload: PresenterFootageRegisterIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).register_authorized_presenter_footage(
            user.user_id,
            project_id,
            presenter_id=payload.presenter_id,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/presenter/footage/authorize")
def authorize_presenter_footage(
    project_id: str,
    payload: PresenterFootageAuthorizeIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).authorize_presenter_footage(user.user_id, project_id, payload.asset_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/presenter/footage/upload")
async def upload_presenter_footage(
    project_id: str,
    file: UploadFile = File(...),
    presenter_id: str = Form("customer"),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        payload = await file.read(80 * 1024 * 1024 + 1)
        return get_service(db).upload_presenter_footage(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "presenter.mp4",
            presenter_id=presenter_id,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/presenter/still/upload")
async def upload_presenter_still(
    project_id: str,
    file: UploadFile = File(...),
    authorized: str = Form("false"),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        payload = await file.read(15 * 1024 * 1024 + 1)
        return get_service(db).upload_presenter_still(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "still.png",
            authorized=str(authorized or "").strip().lower() in {"1", "true", "yes", "on"},
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class StillAnimateIn(BaseModel):
    still_asset_id: str = Field(min_length=1, max_length=80)


@router.post("/projects/{project_id}/presenter/still/animate")
def animate_presenter_still(
    project_id: str,
    payload: StillAnimateIn,
    tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Start a labeled still-hold video. Paid image-to-video stays off."""
    _require_owner(user)
    try:
        started = get_service(db).start_still_image_video(
            user.user_id,
            project_id,
            still_asset_id=payload.still_asset_id,
        )
        job = started.get("job") or {}
        if job.get("id"):
            tasks.add_task(_run_still_image_video_background, user.user_id, project_id, str(job["id"]))
        return started
    except CreativeStudioError as exc:
        _raise(exc)
        raise


def _run_still_image_video_background(owner_id: str, project_id: str, job_id: str) -> None:
    db = SessionLocal()
    failed = False
    try:
        get_service(db).run_still_image_video(owner_id, project_id, job_id)
    except Exception:
        failed = True
        try:
            db.rollback()
        except Exception:
            logger.exception("Still-image job rollback failed: job=%s", job_id)
    finally:
        db.close()
    if not failed:
        return
    db = SessionLocal()
    try:
        service = get_service(db)
        job = next((row for row in service.store.list_jobs(project_id, owner_id) if row.id == job_id), None)
        if job is not None and job.status in {"QUEUED", "RUNNING"}:
            service._finish_job(
                job,
                status="ERROR",
                message="Still-image video failed before it finished.",
                asset_ids=list(job.result_asset_ids or []),
            )
    except Exception:
        logger.exception("Still-image job could not be marked failed: job=%s", job_id)
    finally:
        db.close()


class CartoonSceneIn(BaseModel):
    script: str = Field(default="", max_length=220)
    background: str = Field(default="auto", max_length=40)
    gesture: str = Field(default="present", max_length=40)
    speaker: str = Field(default="primary", max_length=20)
    transition: str = Field(default="cut", max_length=12)


class CartoonCharacterIn(BaseModel):
    preset: str | None = Field(default=None, max_length=40)
    name: str | None = Field(default=None, max_length=40)
    voice: str | None = Field(default=None, max_length=20)
    skin: str | None = Field(default=None, max_length=20)
    shirt: str | None = Field(default=None, max_length=20)
    hair: str | None = Field(default=None, max_length=20)


class TalkingCartoonIn(BaseModel):
    character: CartoonCharacterIn | str | None = None
    second_character: CartoonCharacterIn | str | None = None
    characters: list[CartoonCharacterIn | str] | None = Field(default=None, min_length=1, max_length=2000)
    cast_source: str = Field(default="", max_length=40)
    movie_soundtrack: bool = False
    background: str = Field(default="auto", max_length=40)
    mood: str = Field(default="bright", max_length=20)
    genre: str = Field(default="", max_length=20)
    tempo: int | None = None
    instruments: dict[str, bool] | None = None
    lyrics: str = Field(default="", max_length=800)
    vocal_mode: str = Field(default="none", max_length=20)
    vocal_asset_id: str = Field(default="", max_length=80)
    scenes: list[CartoonSceneIn] | None = None


def _studio_options(payload: TalkingCartoonIn | None) -> dict[str, Any]:
    if payload is None:
        return {}
    data = payload.model_dump()
    if data.get("scenes"):
        data["scenes"] = [dict(row) for row in data["scenes"]]
    return data


def _start_studio_production(project_id: str, mode: str, payload: TalkingCartoonIn | None, tasks: BackgroundTasks, user: UserContext, db: Session) -> dict[str, Any]:
    _require_owner(user)
    try:
        started = get_service(db).start_studio_production_job(
            user.user_id,
            project_id,
            mode=mode,
            options=_studio_options(payload),
        )
        job = started.get("job") or {}
        if job.get("id"):
            with _cartoon_lock:
                _cartoon_workers.add(str(job["id"]))
            tasks.add_task(_run_talking_cartoon_background, user.user_id, project_id, str(job["id"]))
        return started
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/talking-cartoon")
def start_talking_cartoon(
    project_id: str,
    tasks: BackgroundTasks,
    payload: TalkingCartoonIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Start a 2D talking cartoon. This is not photoreal image-to-video."""
    return _start_studio_production(project_id, "cartoon", payload, tasks, user, db)


@router.post("/projects/{project_id}/animated-movie")
def start_animated_movie(
    project_id: str,
    tasks: BackgroundTasks,
    payload: TalkingCartoonIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Start a multi-scene 2D animated movie. This is not photoreal production."""
    return _start_studio_production(project_id, "movie", payload, tasks, user, db)


@router.post("/projects/{project_id}/music-video")
def start_music_video(
    project_id: str,
    tasks: BackgroundTasks,
    payload: TalkingCartoonIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Start a 2D music video with an original score. No paid music provider."""
    return _start_studio_production(project_id, "music_video", payload, tasks, user, db)


@router.post("/projects/{project_id}/soundtrack/generate")
def generate_original_soundtrack(
    project_id: str,
    tasks: BackgroundTasks,
    payload: TalkingCartoonIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Generate an original soundtrack. No paid music provider is called."""
    return _start_studio_production(project_id, "soundtrack", payload, tasks, user, db)


@router.post("/projects/{project_id}/studio-draft")
def save_studio_draft(
    project_id: str,
    payload: TalkingCartoonIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Save cartoon, movie, and music choices on the project so they can be reopened."""
    _require_owner(user)
    try:
        return get_service(db).save_studio_draft(user.user_id, project_id, _studio_options(payload))
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/lyrics/generate")
def generate_studio_lyrics(
    project_id: str,
    payload: TalkingCartoonIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Write original lyrics locally. No paid lyric model is called."""
    _require_owner(user)
    try:
        get_service(db)._project_or_404(user.user_id, project_id)
        from app.core.nova.creative_studio.soundtrack import SoundtrackError, write_original_lyrics

        try:
            return write_original_lyrics(genre=payload.genre or "instrumental", theme=payload.lyrics or "the studio")
        except SoundtrackError as exc:
            raise CreativeStudioError(exc.code, exc.message, http_status=422) from exc
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/vocals/upload")
async def upload_studio_vocal(
    project_id: str,
    file: UploadFile = File(...),
    authorized: str = Form("false"),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Store an owner-authorized vocal recording. Live microphone capture stays off."""
    _require_owner(user)
    try:
        payload = await file.read(12 * 1024 * 1024 + 1)
        return get_service(db).upload_studio_vocal(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "vocal.wav",
            authorized=str(authorized).strip().lower() in {"1", "true", "yes", "on"},
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/narration-alternatives")
def narration_alternatives(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Report local narration options. Does not install or purchase a voice."""
    _require_owner(user)
    from app.core.nova.creative_studio.talking_cartoon import narration_alternatives as report

    return report()


def _run_talking_cartoon_background(owner_id: str, project_id: str, job_id: str) -> None:
    db = None
    failed = False
    stop = threading.Event()
    with _cartoon_lock:
        _cartoon_workers.add(job_id)
    heartbeat = threading.Thread(
        target=_heartbeat_presenter_job,
        args=(owner_id, project_id, job_id, stop),
        daemon=True,
    )
    heartbeat.start()
    try:
        db = SessionLocal()
        get_service(db).run_talking_cartoon_job(owner_id, project_id, job_id)
    except Exception:
        failed = True
        if db is not None:
            try:
                db.rollback()
            except Exception:
                logger.exception("Talking cartoon rollback failed: job=%s", job_id)
    finally:
        stop.set()
        if db is not None:
            db.close()
        with _cartoon_lock:
            _cartoon_workers.discard(job_id)
    if not failed:
        return
    db = SessionLocal()
    try:
        service = get_service(db)
        job = next((row for row in service.store.list_jobs(project_id, owner_id) if row.id == job_id), None)
        if job is not None and job.status in {"QUEUED", "RUNNING"}:
            service._finish_job(
                job,
                status="ERROR",
                message="Talking cartoon failed before it finished.",
                asset_ids=list(job.result_asset_ids or []),
            )
    except Exception:
        logger.exception("Talking cartoon job could not be marked failed: job=%s", job_id)
    finally:
        db.close()


@router.post("/projects/{project_id}/presenter/commercial-jobs")
def start_presenter_commercial_job(
    project_id: str,
    payload: PresenterCommercialJobIn,
    tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Start one 10s presenter job on the local renderer. Paid providers stay off."""
    _require_owner(user)
    try:
        started = get_service(db).start_presenter_commercial_job(
            user.user_id,
            project_id,
            script=payload.script,
            voice=payload.voice,
            duration_seconds=payload.duration_seconds,
            footage_asset_id=payload.footage_asset_id,
            background=payload.background,
            wait=False,
        )
        job = started.get("job") or {}
        if job.get("status") == "RUNNING" and job.get("id"):
            with _presenter_lock:
                _presenter_workers.add(str(job["id"]))
            tasks.add_task(_run_presenter_job_background, user.user_id, project_id, job["id"])
        return started
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/jobs/{job_id}/cancel")
def cancel_project_job(
    project_id: str,
    job_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).cancel_generation_job(user.user_id, project_id, job_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/presenter/script")
def save_presenter_script(
    project_id: str,
    payload: PresenterIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    service = get_service(db)
    try:
        service._project_or_404(user.user_id, project_id)
        asset = service._save_text_asset(
            owner_id=user.user_id,
            project_id=project_id,
            kind="presenter_script",
            title="Talking presenter script",
            content=payload.script,
            status="GENERATED",
            metadata={"presenter_style": payload.presenter_style, "talking_presenter": True},
            url=None,
        )
        return {"status": "GENERATED", "message": "Presenter script saved for the next demo video.", "asset": asset.as_dict()}
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/presenter/voice")
def generate_presenter_voice(
    project_id: str,
    payload: PresenterIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        service = get_service(db)
        service.require_budget_confirmation_for_paid(user.user_id, project_id)
        result = service.request_voice_generation(user.user_id, project_id, script=payload.script, voice=payload.voice, presenter=payload.captions)
        result["presenter_script"] = payload.script
        return result
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/presenter/cloud-finalize")
def finalize_full_body_presenter_in_cloud(
    project_id: str,
    payload: CloudPresenterFinalizeIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Lip-sync and caption a generated full-body presenter without local FFmpeg."""
    _require_owner(user)
    service = get_service(db)
    try:
        service.require_budget_confirmation_for_paid(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise
    try:
        service._project_or_404(user.user_id, project_id)
        assets = service.store.list_assets(project_id, user.user_id)

        source = next((
            asset for asset in reversed(assets)
            if asset.kind == "presenter_video"
            and str(asset.status or "").upper() == "GENERATED"
            and asset.url
            and (asset.metadata or {}).get("presenter_mode") == "full_body"
            and not (asset.metadata or {}).get("cloud_stage")
        ), None)
        if source is None:
            raise HTTPException(status_code=422, detail="Generate and review one full-body presenter motion clip first.")

        audio = next((
            asset for asset in reversed(assets)
            if asset.kind == "audio"
            and str(asset.status or "").upper() == "GENERATED"
            and asset.url
            and str(asset.content or "").strip() == payload.script.strip()
            and (asset.metadata or {}).get("provider_result", {}).get("voice") == payload.voice
        ), None)
        if audio is None:
            voice_result = service.request_voice_generation(
                user.user_id,
                project_id,
                script=payload.script,
                voice=payload.voice,
                presenter=False,
            )
            audio_payload = voice_result.get("asset") or {}
            if not voice_result.get("url") or str(audio_payload.get("status") or "").upper() != "GENERATED":
                return {
                    "status": str((voice_result.get("provider") or {}).get("status") or "ERROR"),
                    "message": str((voice_result.get("provider") or {}).get("message") or "Nova could not generate the presenter narration."),
                    "stage": "voice",
                }
            audio = next((
                asset for asset in reversed(service.store.list_assets(project_id, user.user_id))
                if asset.id == audio_payload.get("id")
            ), None)
            if audio is None:
                raise HTTPException(status_code=422, detail="Presenter narration was generated but could not be reloaded.")

        from app.core.nova.creative_studio.fal_cloud import FalCloudProcessor
        processor = FalCloudProcessor()

        assets = service.store.list_assets(project_id, user.user_id)
        lip_asset = next((
            asset for asset in reversed(assets)
            if asset.kind == "presenter_video"
            and (asset.metadata or {}).get("cloud_stage") == "lipsync"
            and (asset.metadata or {}).get("source_presenter_asset_id") == source.id
            and (asset.metadata or {}).get("source_audio_asset_id") == audio.id
            and str(asset.status or "").upper() in {"GENERATED", "PROCESSING"}
        ), None)

        if lip_asset is None or str(lip_asset.status or "").upper() != "GENERATED":
            resume = None
            if lip_asset is not None:
                resume = str((lip_asset.metadata or {}).get("provider_result", {}).get("task_id") or "").strip() or None
            lip = processor.lip_sync(video_url=source.url, audio_url=audio.url, resume_task_id=resume)
            lip_status = str(lip.get("status") or "ERROR").upper()
            lip_asset = service._save_text_asset(
                owner_id=user.user_id,
                project_id=project_id,
                kind="presenter_video",
                title="Full-body Genova lip-synced presenter",
                content=payload.script,
                status=lip_status,
                url=str(lip.get("url") or "").strip() or None,
                metadata={
                    "cloud_stage": "lipsync",
                    "presenter_mode": "full_body",
                    "motion_style": (source.metadata or {}).get("motion_style") or "friendly_explainer",
                    "framing": (source.metadata or {}).get("framing") or "full_frame",
                    "output_preset": (source.metadata or {}).get("output_preset") or "16:9",
                    "voice": payload.voice,
                    "source_presenter_asset_id": source.id,
                    "source_audio_asset_id": audio.id,
                    "provider_result": {k: v for k, v in lip.items() if k != "url"},
                    "publish_ready": False,
                    "quality_state": "PROCESSING" if lip_status == "PROCESSING" else ("LIPSYNC_READY" if lip_status == "GENERATED" else lip_status),
                },
            )
            if lip_status != "GENERATED" or not lip_asset.url:
                return {
                    "status": lip_status,
                    "stage": "lipsync",
                    "message": str(lip.get("message") or lip_status),
                    "asset": lip_asset.as_dict(),
                }

        if not payload.captions:
            return {
                "status": "GENERATED",
                "stage": "lipsync",
                "message": "Full-body Genova narration and lip-sync are ready.",
                "asset": lip_asset.as_dict(),
                "url": lip_asset.url,
            }

        assets = service.store.list_assets(project_id, user.user_id)
        caption_asset = next((
            asset for asset in reversed(assets)
            if asset.kind == "presenter_video"
            and (asset.metadata or {}).get("cloud_stage") == "captioned"
            and (asset.metadata or {}).get("source_lipsync_asset_id") == lip_asset.id
            and str(asset.status or "").upper() in {"GENERATED", "PROCESSING"}
        ), None)

        if caption_asset is None or str(caption_asset.status or "").upper() != "GENERATED":
            resume = None
            if caption_asset is not None:
                resume = str((caption_asset.metadata or {}).get("provider_result", {}).get("task_id") or "").strip() or None
            captioned = processor.auto_subtitle(video_url=lip_asset.url, resume_task_id=resume)
            caption_status = str(captioned.get("status") or "ERROR").upper()
            caption_asset = service._save_text_asset(
                owner_id=user.user_id,
                project_id=project_id,
                kind="presenter_video",
                title="Full-body Genova presenter with captions",
                content=payload.script,
                status=caption_status,
                url=str(captioned.get("url") or "").strip() or None,
                metadata={
                    "cloud_stage": "captioned",
                    "presenter_mode": "full_body",
                    "motion_style": (source.metadata or {}).get("motion_style") or "friendly_explainer",
                    "framing": (source.metadata or {}).get("framing") or "full_frame",
                    "output_preset": (source.metadata or {}).get("output_preset") or "16:9",
                    "voice": payload.voice,
                    "source_presenter_asset_id": source.id,
                    "source_audio_asset_id": audio.id,
                    "source_lipsync_asset_id": lip_asset.id,
                    "captions_burned_in": caption_status == "GENERATED",
                    "provider_result": {k: v for k, v in captioned.items() if k != "url"},
                    "publish_ready": False,
                    "quality_state": "PROCESSING" if caption_status == "PROCESSING" else ("OWNER_REVIEW_READY" if caption_status == "GENERATED" else caption_status),
                },
            )
            if caption_status != "GENERATED" or not caption_asset.url:
                return {
                    "status": caption_status,
                    "stage": "captions",
                    "message": str(captioned.get("message") or caption_status),
                    "asset": caption_asset.as_dict(),
                }

        return {
            "status": "GENERATED",
            "stage": "complete",
            "message": "Full-body Genova has Coral narration, cloud lip-sync, and burned-in captions. Ready for owner review.",
            "asset": caption_asset.as_dict(),
            "url": caption_asset.url,
        }
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/presenter/preview")
def prepare_talking_presenter_preview(
    project_id: str,
    payload: PresenterIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    service = get_service(db)
    try:
        service._project_or_404(user.user_id, project_id)
        service.require_budget_confirmation_for_paid(user.user_id, project_id)
        presenter_meta = {
            "presenter_style": payload.presenter_style,
            "presenter_mode": payload.presenter_mode,
            "motion_style": payload.motion_style,
            "framing": {"half_body": "waist_up", "full_body": "full_frame"}.get(payload.presenter_mode, payload.framing),
            "output_preset": payload.output_preset,
            "talking_presenter": payload.presenter_mode == "head",
            "lip_sync": False,
            "body_motion_review_required": payload.presenter_mode != "head",
            "preview": True,
        }
        service._save_text_asset(
            owner_id=user.user_id,
            project_id=project_id,
            kind="presenter_script",
            title="Talking presenter preview script",
            content=payload.script,
            status="GENERATED",
            metadata=presenter_meta,
            url=None,
        )

        # Talking-head mode keeps the dedicated D-ID lip-sync path.
        if payload.presenter_mode == "head":
            provider_name = str(os.getenv("NOVA_TALKING_PRESENTER_PROVIDER") or "").strip()
            if not provider_name:
                return {
                    "status": "CONFIG_REQUIRED",
                    "message": "Presenter script is saved. Connect a lip-sync/talking-avatar provider before Nova generates a real talking face.",
                    "script": payload.script,
                    **presenter_meta,
                }
            images = [
                asset for asset in service.store.list_assets(project_id, user.user_id)
                if asset.kind == "image" and asset.url and str(asset.status or "").upper() == "GENERATED"
            ]
            if not images:
                return {
                    "status": "CONFIG_REQUIRED",
                    "message": "Generate or select a clean presenter image before creating the talking presenter preview.",
                    "script": payload.script,
                    **presenter_meta,
                }
            # Genova v2 uses a reviewed Black/African American female presenter image.
            # Do not silently reuse an older generic presenter asset (including the
            # previous D-ID sample face) because that makes the on-screen identity
            # inconsistent with the selected Genova profile.
            genova_images = [
                asset for asset in images
                if "genova presenter v2" in str(asset.content or "").lower()
                or (
                    ("black woman" in str(asset.content or "").lower()
                     or "african american woman" in str(asset.content or "").lower())
                    and "presenter" in str(asset.content or "").lower()
                )
            ]
            if not genova_images:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "Generate the Genova presenter image first. The presenter must be a young "
                        "Black/African American woman; Nova will not reuse the old generic D-ID face."
                    ),
                )
            presenter_image = genova_images[-1]
            # Reuse a reviewed Studio narration only when it matches the exact
            # current script. Changed scripts must not speak stale audio.
            narration = [
                asset for asset in service.store.list_assets(project_id, user.user_id)
                if asset.kind == "audio" and asset.url
                and str(asset.status or "").upper() == "GENERATED"
                and str(asset.content or "").strip() == payload.script.strip()
                and (not payload.captions or (
                    (asset.metadata or {}).get('provider_result', {}).get('voice') == payload.voice
                    and (asset.metadata or {}).get('provider_result', {}).get('caption_cues')
                    and (asset.metadata or {}).get('provider_result', {}).get('presenter_audio_version') == 2
                ))
            ]
            if payload.captions and not narration:
                raise HTTPException(status_code=422, detail="Generate Presenter Voice first for this script and voice. This prepares louder narration and timed captions before rendering.")
            presenter_args = {"presenter_image_url": str(presenter_image.url), "script": payload.script}
            if narration:
                presenter_args["audio_url"] = str(narration[-1].url)
                presenter_meta["source_audio_asset_id"] = narration[-1].id
            result = talking_presenter_provider().generate(**presenter_args)
            source_image_asset_id = presenter_image.id
            title = "Talking presenter preview"
        else:
            # Half/full-body motion uses the motion-video provider. Resume an
            # existing matching PROCESSING presenter task before creating any
            # new source image or provider job. This prevents duplicate paid
            # generations when the provider queue outlives a browser request.
            motion_provider = video_provider()
            motion_status = motion_provider.status()
            if motion_status.status != "AVAILABLE":
                return {
                    "status": motion_status.status,
                    "message": motion_status.message,
                    "script": payload.script,
                    **presenter_meta,
                    "publish_ready": False,
                }
            framing_text = {
                "half_body": "waist-up presenter with both hands visible and natural arm gestures",
                "full_body": "full-body standing presenter visible head-to-toe with room for natural body movement",
            }[payload.presenter_mode]
            motion_text = {
                "calm_professional": "calm professional gestures, subtle natural movement",
                "friendly_explainer": "friendly explanatory hand gestures and relaxed natural movement",
                "energetic_promo": "confident energetic promotional gestures while staying professional",
            }[payload.motion_style]
            motion_prompt = (
                f"{framing_text}; {motion_text}. The presenter addresses the camera naturally. "
                "Keep facial identity stable, preserve realistic hands and body proportions, avoid text and logos, "
                "and do not add watermarks. This is a clean business social-media presenter shot."
            )

            resume_task_id = None
            source_url = None
            source_image_asset_id = None
            result = None
            active_provider = str(getattr(motion_provider, "provider_id", "") or "").strip()
            assets = service.store.list_assets(project_id, user.user_id)

            for candidate in reversed(assets):
                if candidate.kind != "presenter_video":
                    continue
                metadata = candidate.metadata or {}
                provider_result = metadata.get("provider_result") or {}
                if str(candidate.status or "").upper() != "PROCESSING":
                    continue
                if metadata.get("presenter_mode") != payload.presenter_mode:
                    continue
                if metadata.get("motion_style") != payload.motion_style:
                    continue
                if metadata.get("output_preset") != payload.output_preset:
                    continue
                task_id = str(provider_result.get("task_id") or "").strip()
                provider_id = str(provider_result.get("provider") or "").strip()
                if not task_id or (provider_id and active_provider and provider_id != active_provider):
                    continue
                brief_meta = provider_result.get("brief") or {}
                source_url = str(brief_meta.get("prompt_image_url") or "").strip() or None
                source_image_asset_id = metadata.get("source_image_asset_id")
                resume_task_id = task_id
                break

            if not resume_task_id:
                reusable_motion = next((
                    candidate for candidate in reversed(assets)
                    if candidate.kind == "presenter_video"
                    and str(candidate.status or "").upper() == "GENERATED"
                    and candidate.url
                    and (candidate.metadata or {}).get("presenter_mode") == payload.presenter_mode
                    and (candidate.metadata or {}).get("motion_style") == payload.motion_style
                    and (candidate.metadata or {}).get("output_preset") == payload.output_preset
                    and not (candidate.metadata or {}).get("body_lipsync")
                    and str(((candidate.metadata or {}).get("provider_result") or {}).get("provider") or "") == active_provider
                ), None)
                if reusable_motion is not None:
                    reusable_meta = reusable_motion.metadata or {}
                    reusable_provider = reusable_meta.get("provider_result") or {}
                    source_image_asset_id = reusable_meta.get("source_image_asset_id")
                    result = {
                        **reusable_provider,
                        "status": "GENERATED",
                        "url": str(reusable_motion.url),
                        "asset_generated": True,
                        "provider": active_provider,
                        "message": "Reused existing presenter motion for narration/lip-sync.",
                        "reused_existing_motion": True,
                    }

            if result is None and not resume_task_id:
                source_prompt = (
                    "Genova presenter v2. Photorealistic young Black/African American woman, late twenties, "
                    "warm approachable expression, polished natural makeup, professional modern hairstyle, "
                    + framing_text + ". "
                    "Professional modern small-business setting, clean lighting, realistic anatomy, natural hands, "
                    "camera-ready wardrobe, no text, no logos, no watermarks, no provider marks. "
                    "Keep the presenter centered and leave safe space for captions and an official AMICOR logo overlay later. "
                    "Aspect ratio " + payload.output_preset + "."
                )
                reusable_source = next((
                    asset for asset in reversed(assets)
                    if asset.kind == "image"
                    and str(asset.status or "").upper() == "GENERATED"
                    and str(asset.content or "").strip() == source_prompt
                    and asset.url
                ), None)
                if reusable_source is not None:
                    source_url = str(reusable_source.url)
                    source_image_asset_id = reusable_source.id
                else:
                    image_result = service.request_image_generation(
                        user.user_id,
                        project_id,
                        aspect_ratio=payload.output_preset,
                        prompt=source_prompt,
                    )
                    source_url = str(image_result.get("url") or "").strip()
                    if not source_url:
                        provider_info = image_result.get("provider") or {}
                        return {
                            "status": str(provider_info.get("status") or "ERROR"),
                            "message": provider_info.get("message") or "Nova could not generate a clean presenter source image.",
                            "script": payload.script,
                            **presenter_meta,
                        }
                    source_asset = image_result.get("asset") or {}
                    source_image_asset_id = source_asset.get("id")

            if result is None:
                result = motion_provider.generate(
                    brief={
                        "project_id": project_id,
                        "title": "Nova presenter motion",
                        "objective": payload.script[:600],
                        "platform": "TikTok" if payload.output_preset == "9:16" else "YouTube",
                        "aspect_ratio": payload.output_preset,
                        "prompt_text": motion_prompt,
                        "prompt_image_url": source_url,
                        "resume_task_id": resume_task_id,
                    }
                )
            title = "Half-body presenter motion" if payload.presenter_mode == "half_body" else "Full-body presenter motion"

        status = str(result.get("status") or CONFIG_REQUIRED)
        generated_url = str(result.get("url") or "").strip() if result.get("asset_generated") else None
        body_lipsync_applied = False
        if generated_url and payload.presenter_mode in {"half_body", "full_body"} and payload.captions:
            narration_asset = next((
                asset for asset in reversed(service.store.list_assets(project_id, user.user_id))
                if asset.kind == "audio"
                and asset.url
                and str(asset.status or "").upper() == "GENERATED"
                and str(asset.content or "").strip() == payload.script.strip()
                and (asset.metadata or {}).get("provider_result", {}).get("voice") == payload.voice
            ), None)
            if narration_asset is None:
                voice_result = service.request_voice_generation(
                    user.user_id,
                    project_id,
                    script=payload.script,
                    voice=payload.voice,
                    presenter=True,
                )
                narration_url = str(voice_result.get("url") or "").strip()
                narration_asset_id = (voice_result.get("asset") or {}).get("id")
            else:
                narration_url = str(narration_asset.url)
                narration_asset_id = narration_asset.id

            if narration_url:
                from app.core.nova.creative_studio.kling import FalKlingLipSyncProvider
                base_motion_url = generated_url
                lipsync_resume_task_id = None
                for candidate in reversed(service.store.list_assets(project_id, user.user_id)):
                    if candidate.kind != "presenter_video":
                        continue
                    metadata = candidate.metadata or {}
                    provider_result = metadata.get("provider_result") or {}
                    if str(candidate.status or "").upper() != "PROCESSING":
                        continue
                    if str(candidate.content or "").strip() != payload.script.strip():
                        continue
                    if metadata.get("presenter_mode") != payload.presenter_mode:
                        continue
                    if metadata.get("motion_style") != payload.motion_style:
                        continue
                    if metadata.get("output_preset") != payload.output_preset:
                        continue
                    if str(provider_result.get("provider") or "") != "fal_kling_lipsync":
                        continue
                    task_id = str(provider_result.get("task_id") or "").strip()
                    if task_id:
                        lipsync_resume_task_id = task_id
                        break

                lipsync_result = FalKlingLipSyncProvider().generate_lipsync(
                    video_url=base_motion_url,
                    audio_url=narration_url,
                    resume_task_id=lipsync_resume_task_id,
                )
                presenter_meta.update({
                    "motion_video_url": base_motion_url,
                    "source_audio_asset_id": narration_asset_id,
                    "voice": payload.voice,
                })
                result = lipsync_result
                status = str(lipsync_result.get("status") or CONFIG_REQUIRED)
                if lipsync_result.get("asset_generated") and lipsync_result.get("url"):
                    presenter_meta["body_lipsync"] = True
                    generated_url = str(lipsync_result["url"])
                    body_lipsync_applied = True
                elif status == "PROCESSING":
                    presenter_meta["body_lipsync"] = False
                    generated_url = None
        if generated_url and payload.presenter_mode == 'head' and payload.captions:
            from app.core.nova.creative_studio.providers import _resolve_creative_media_url
            from app.core.nova.creative_studio.presenter_media import caption_presenter
            cues = narration[-1].metadata['provider_result']['caption_cues']
            original_generated_url = generated_url
            presenter_meta.update({
                'original_video_url': original_generated_url,
                'caption_cues': cues,
                'voice': payload.voice,
            })
            try:
                source_video = _resolve_creative_media_url(original_generated_url)
                if source_video is None:
                    raise RuntimeError("Presenter media path could not be resolved for caption rendering.")
                captioned, subtitles = caption_presenter(source_video, cues)
                presenter_meta.update({
                    'captions_burned_in': True,
                    'subtitle_url': original_generated_url.rsplit('/', 1)[0] + '/' + subtitles.name,
                })
                generated_url = original_generated_url.rsplit('/', 1)[0] + '/' + captioned.name
            except RuntimeError as exc:
                # D-ID has already produced and Nova has already downloaded the
                # new lip-synced presenter. If local FFmpeg caption rendering is
                # blocked by memory headroom, preserve that new video instead of
                # failing the request and leaving the UI on a stale older asset.
                #
                # caption_presenter writes the SRT before starting the encoder,
                # so website/demo playback can still expose timed captions as a
                # sidecar even when burn-in cannot run on the 512 MiB service.
                logger.warning("Presenter caption render skipped; preserving provider video: %s", exc)
                sidecar_subtitle_url = None
                try:
                    if source_video is not None:
                        subtitle_path = source_video.with_suffix('.srt')
                        if subtitle_path.is_file():
                            sidecar_subtitle_url = (
                                original_generated_url.rsplit('/', 1)[0] + '/' + subtitle_path.name
                            )
                except Exception:
                    sidecar_subtitle_url = None
                presenter_meta.update({
                    'captions_burned_in': False,
                    'captions_sidecar_ready': bool(sidecar_subtitle_url),
                    'subtitle_url': sidecar_subtitle_url,
                    'caption_render_error': str(exc),
                })
                generated_url = original_generated_url
        if (
            generated_url
            and payload.presenter_mode == "head"
            and str((result or {}).get("status") or "") == "GENERATED"
        ):
            presenter_meta["lip_sync"] = True
        provider_watermark_free = bool(result.get("watermark_free", False))
        provider_id = str(result.get("provider") or provider_name or "").strip().lower() if payload.presenter_mode == "head" else str(result.get("provider") or "").strip().lower()
        # Body-motion video has no narration/lip-sync adapter and still needs
        # visual review of actual head-to-toe movement before final delivery.
        captions_ready = (
            (not payload.captions)
            or presenter_meta.get('captions_burned_in') is True
            or bool(presenter_meta.get('subtitle_url'))
        )
        publish_ready = bool(generated_url and provider_watermark_free and payload.presenter_mode == "head" and captions_ready)
        # D-ID intentionally includes an AI disclosure watermark on non-Enterprise
        # tiers. For the AMICOR website demo, preserve that provider mark and allow
        # the existing narrated head presenter to be finalized without pretending
        # it is watermark-free or re-encoding it on the small web service.
        demo_ready = bool(
            generated_url
            and payload.presenter_mode == "head"
            and captions_ready
            and provider_id in {"d-id", "did"}
        )
        quality_state = (
            "PUBLISH_READY"
            if publish_ready
            else ("DEMO_READY_WITH_PROVIDER_WATERMARK" if demo_ready else ("PREVIEW_ONLY" if generated_url else status))
        )

        asset = service._save_text_asset(
            owner_id=user.user_id,
            project_id=project_id,
            kind="presenter_video",
            title=title,
            content=payload.script,
            status="PROVIDER_CONFIG_REQUIRED" if status == CONFIG_REQUIRED else status,
            metadata={
                **presenter_meta,
                "source_image_asset_id": source_image_asset_id,
                "provider_result": result,
                "quality_state": quality_state,
                "publish_ready": publish_ready,
                "demo_ready": demo_ready,
                "provider_watermark_preserved": bool(generated_url and not provider_watermark_free),
                "watermark_policy": (
                    "Nova preserves provider AI disclosure watermarks. Watermarked D-ID output may be used for owner-approved website/demo playback; "
                    "publish_ready remains reserved for provider-confirmed watermark-free output."
                ),
            },
            url=generated_url,
        )
        message = result.get("message")
        if generated_url and not publish_ready:
            message = (
                f"{message or 'Presenter render generated.'} " +
                (
                    (
                        "Saved as PREVIEW_ONLY: full-body motion and narration/lip-sync are generated; review the result before delivery. "
                        if body_lipsync_applied
                        else "Saved as PREVIEW_ONLY: review actual body movement; narration/lip-sync is still pending or unavailable. "
                    )
                    if payload.presenter_mode != "head"
                    else (
                        "Saved as DEMO_READY_WITH_PROVIDER_WATERMARK. Nova will preserve the D-ID AI disclosure watermark for website/demo playback. "
                        if demo_ready
                        else "Saved as PREVIEW_ONLY until provider requirements are satisfied. "
                    )
                )
            )
        return {
            "status": status,
            "message": message,
            "script": payload.script,
            **presenter_meta,
            "quality_state": quality_state,
            "publish_ready": publish_ready,
            "provider": result,
            "asset": asset.as_dict(),
            "url": generated_url,
        }
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/assets/browser-final-promo")
async def save_browser_final_promo(
    project_id: str,
    file: UploadFile = File(...),
    source: str = Form("browser_assembly"),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        payload = await file.read(150 * 1024 * 1024 + 1)
        return get_service(db).persist_browser_final_promo(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "amicor-nova-final-promo.webm",
            content_type=file.content_type or "video/webm",
            source=source,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/click-destinations")
def click_destinations(
    platform: str = "TikTok",
    verify: bool = False,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    return get_service().click_destinations(platform, verify=verify)


@router.post("/projects/{project_id}/click-destination")
def save_click_destination(
    project_id: str,
    platform: str = "TikTok",
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Probe the first-party Nova URL and store the result. verified is computed here."""
    _require_owner(user)
    try:
        return get_service(db).record_click_destination(user.user_id, project_id, platform)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/jobs/{job_id}")
def project_job(
    project_id: str,
    job_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Poll a saved job. This does not start a render or a paid provider."""
    _require_owner(user)
    try:
        service = get_service(db)
        _recover_presenter_jobs(service, user.user_id, project_id)
        _recover_cartoon_jobs(service, user.user_id, project_id)
        return service.get_generation_job(user.user_id, project_id, job_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/assets/{asset_id}/file")
def download_asset_file(
    project_id: str,
    asset_id: str,
    request: Request,
    part: str | None = Query(default=None),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    """Signed-in owner download. The bearer token is never accepted from the URL."""
    leaked = (
        request.query_params.get("token")
        or request.query_params.get("access_token")
        or request.query_params.get("authorization")
    )
    if leaked:
        raise HTTPException(
            status_code=400,
            detail="Send the bearer token in the Authorization header, not the URL.",
        )
    _require_owner(user)
    try:
        path, media_type, filename = get_service(db).open_asset_file(
            user.user_id, project_id, asset_id, part=part
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise
    return FileResponse(
        path,
        media_type=media_type,
        filename=filename,
        content_disposition_type="attachment",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


class WalkingPresenterIn(BaseModel):
    script: str | None = Field(default=None, max_length=280)
    voice: str | None = Field(default=None, max_length=80)


class StudioCheckoutIn(BaseModel):
    customer_email: str | None = Field(default=None, max_length=200)
    success_url: str = Field(default="/nova/creative?checkout=success", max_length=500)
    cancel_url: str = Field(default="/nova/creative?checkout=cancel", max_length=500)


class VoiceLicenseIn(BaseModel):
    accepted: bool = True
    note: str = Field(default="", max_length=500)


@router.get("/pricing")
def studio_commercial_pricing(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Public AMICOR Studio commercial price + internal cost ceiling. No charge."""
    _require_owner(user)
    return get_service(db).studio_pricing()


def _absolute_checkout_url(raw: str, request: Request) -> str:
    """Stripe requires absolute success/cancel URLs."""
    value = str(raw or "").strip()
    if value.startswith("http://") or value.startswith("https://"):
        return value
    if not value.startswith("/"):
        value = "/" + value
    base = str(request.base_url).rstrip("/")
    # Prefer the public Render host over internal proxy bases when forwarded.
    forwarded = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    if forwarded and host:
        base = f"{forwarded}://{host}"
    return base + value


@router.post("/projects/{project_id}/checkout")
def start_studio_checkout(
    project_id: str,
    payload: StudioCheckoutIn,
    request: Request,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """AMICOR-branded Stripe Checkout for a 30s commercial order (TEST, or gated LIVE)."""
    _require_owner(user)
    try:
        return get_service(db).start_studio_checkout(
            user.user_id,
            project_id,
            customer_email=payload.customer_email,
            success_url=_absolute_checkout_url(payload.success_url, request),
            cancel_url=_absolute_checkout_url(payload.cancel_url, request),
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/checkout/orders")
def list_studio_checkout_orders(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).list_studio_checkout_orders(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/checkout/orders/{order_id}")
def get_studio_checkout_order(
    project_id: str,
    order_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Job status + receipt for one Studio commercial order."""
    _require_owner(user)
    try:
        return get_service(db).get_studio_checkout_order(user.user_id, project_id, order_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/checkout/orders/{order_id}/complete-test")
def complete_studio_test_checkout(
    project_id: str,
    order_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Complete a TEST/fake checkout so receipts and job status can be verified without a live card."""
    _require_owner(user)
    try:
        return get_service(db).complete_studio_test_checkout(user.user_id, project_id, order_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/voice-license")
def accept_project_voice_license(
    project_id: str,
    payload: VoiceLicenseIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner accepts Studio neural voice for this commercial (license AMBER → GREEN)."""
    _require_owner(user)
    try:
        return get_service(db).accept_voice_license(
            user.user_id,
            project_id,
            accepted=payload.accepted,
            note=payload.note,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class ClickDestinationIn(BaseModel):
    platform: str = Field(default="TikTok", max_length=40)
    verify: bool = True
    destinations: dict[str, str] | None = None
    visit_website: str | None = Field(default=None, max_length=500)
    learn_more: str | None = Field(default=None, max_length=500)
    book_appointment: str | None = Field(default=None, max_length=500)
    buy_now: str | None = Field(default=None, max_length=500)

class ConversionEventIn(BaseModel):
    cta_intent: str = Field(..., max_length=40)
    destination: str = Field(..., max_length=500)
    consent_granted: bool = False
    asset_id: str | None = Field(default=None, max_length=80)
    platform: str | None = Field(default=None, max_length=40)

@router.post("/projects/{project_id}/click-destination")
def persist_project_click_destination(
    project_id: str,
    payload: ClickDestinationIn | None = None,
    platform: str = Query(default="TikTok"),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Persist verified interactive commercial destinations on the project."""
    _require_owner(user)
    body = payload or ClickDestinationIn()
    destinations = dict(body.destinations or {})
    for intent in ("visit_website", "learn_more", "book_appointment", "buy_now"):
        value = getattr(body, intent, None)
        if value:
            destinations[intent] = value
    try:
        return get_service(db).persist_click_destination(
            user.user_id,
            project_id,
            platform=body.platform or platform,
            destinations=destinations or None,
            verify=bool(body.verify),
            organization_id=getattr(user, "organization_id", None),
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise

@router.get("/projects/{project_id}/interactive-player")
def interactive_player(
    project_id: str,
    asset_id: str | None = Query(default=None),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """First-party interactive player config with clickable overlays."""
    _require_owner(user)
    try:
        return get_service(db).interactive_player_config(
            user.user_id, project_id, asset_id=asset_id
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise

@router.post("/projects/{project_id}/conversion-event")
def conversion_event(
    project_id: str,
    payload: ConversionEventIn,
    request: Request,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Consent-aware click/conversion tracking for Growth and Enterprise reporting."""
    _require_owner(user)
    try:
        return get_service(db).record_project_conversion(
            user.user_id,
            project_id,
            cta_intent=payload.cta_intent,
            destination=payload.destination,
            consent_granted=bool(payload.consent_granted),
            asset_id=payload.asset_id,
            platform=payload.platform,
            organization_id=getattr(user, "organization_id", None),
            user_agent=request.headers.get("user-agent"),
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise

@router.get("/projects/{project_id}/conversion-summary")
def conversion_summary_endpoint(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).project_conversion_summary(
            user.user_id,
            project_id,
            organization_id=getattr(user, "organization_id", None),
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise

@router.get("/genuine-motion/status")
def genuine_motion_status(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Readiness for Kling v3 genuine walking (no secrets, no spend)."""
    _require_owner(user)
    return get_service(db).genuine_motion_status()


class GenuineMotionEstimateIn(BaseModel):
    include_30s: bool = True


@router.post("/projects/{project_id}/genuine-motion/estimate")
def genuine_motion_estimate(
    project_id: str,
    payload: GenuineMotionEstimateIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Planning estimate for 5s proof (+ optional 30s). Never submits fal jobs."""
    _require_owner(user)
    body = payload or GenuineMotionEstimateIn()
    try:
        return get_service(db).genuine_motion_estimate(
            user.user_id, project_id, include_30s=body.include_30s
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class GenuineMotionProofIn(BaseModel):
    budget_ceiling_usd: float | None = Field(default=None, ge=0.01, le=500.0)
    script: str | None = Field(default=None, max_length=2000)
    resume_i2v_task_id: str | None = Field(default=None, max_length=4000)
    resume_lipsync_task_id: str | None = Field(default=None, max_length=4000)
    dry_run: bool = False
    allow_existing_credits: bool = False
    poll_seconds: int = Field(default=300, ge=60, le=900)


@router.post("/projects/{project_id}/assemble/genuine-walking-proof")
def assemble_genuine_walking_proof(
    project_id: str,
    payload: GenuineMotionProofIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """5s genuine Kling walk+lipsync. Requires dollar ceiling. No credit purchase."""
    _require_owner(user)
    body = payload or GenuineMotionProofIn()
    try:
        return get_service(db).assemble_genuine_walking_proof(
            user.user_id,
            project_id,
            budget_ceiling_usd=body.budget_ceiling_usd,
            script=body.script,
            resume_i2v_task_id=body.resume_i2v_task_id,
            resume_lipsync_task_id=body.resume_lipsync_task_id,
            dry_run=body.dry_run,
            allow_existing_credits=body.allow_existing_credits,
            poll_seconds=body.poll_seconds,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class GenuineMotionCommercial30sIn(BaseModel):
    budget_ceiling_usd: float | None = Field(default=None, ge=0.01, le=500.0)
    script: str | None = Field(default=None, max_length=4000)
    dry_run: bool = False
    allow_existing_credits: bool = False
    poll_seconds: int = Field(default=300, ge=60, le=900)
    resume_segments: list[dict[str, Any]] | None = None


@router.post("/projects/{project_id}/assemble/genuine-walking-commercial-30s")
def assemble_genuine_walking_commercial_30s(
    project_id: str,
    payload: GenuineMotionCommercial30sIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """30s genuine Kling walk+lipsync commercial (6×5s). Dollar ceiling required. No credit purchase."""
    _require_owner(user)
    body = payload or GenuineMotionCommercial30sIn()
    try:
        return get_service(db).assemble_genuine_walking_commercial_30s(
            user.user_id,
            project_id,
            budget_ceiling_usd=body.budget_ceiling_usd,
            script=body.script,
            dry_run=body.dry_run,
            allow_existing_credits=body.allow_existing_credits,
            poll_seconds=body.poll_seconds,
            resume_segments=body.resume_segments,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/programs/black-history-month-2027")
def seed_black_history_month_2027(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Attach BHM 2027 folder/script/storyboard skeleton to an existing durable project."""
    _require_owner(user)
    try:
        return get_service(db).seed_black_history_month_2027(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/assemble/walking-presenter-proof")
def assemble_walking_presenter_proof(
    project_id: str,
    payload: WalkingPresenterIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """5–6s full-body walking presenter proof. No paid provider charges."""
    _require_owner(user)
    body = payload or WalkingPresenterIn()
    try:
        return get_service(db).render_walking_presenter_proof(
            user.user_id,
            project_id,
            script=body.script,
            voice=body.voice,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class WalkingCommercialIn(BaseModel):
    duration_seconds: int = Field(default=30, description="Free local assemble: 15, 30, or 60.")


@router.post("/projects/{project_id}/assemble/walking-commercial-30s")
def assemble_walking_commercial_30s(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """30s walking talking commercial (H.264/AAC). No paid provider charges."""
    _require_owner(user)
    try:
        return get_service(db).render_walking_commercial(
            user.user_id,
            project_id,
            duration_seconds=30,
            organization_id=user.organization_id,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/assemble/walking-commercial")
def assemble_walking_commercial(
    project_id: str,
    payload: WalkingCommercialIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Free local 15 / 30 / 60s walking talking commercial. No paid provider charges."""
    _require_owner(user)
    body = payload or WalkingCommercialIn()
    try:
        return get_service(db).render_walking_commercial(
            user.user_id,
            project_id,
            duration_seconds=int(body.duration_seconds or 30),
            organization_id=user.organization_id,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/assets/{asset_id}/owner-preview")
def create_owner_preview(
    project_id: str,
    asset_id: str,
    ttl_seconds: int = Query(default=3600, ge=300, le=86400),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Mint a secure expiring owner-preview link (not public publishing)."""
    _require_owner(user)
    try:
        return get_service(db).create_owner_preview_link(
            user.user_id, project_id, asset_id, ttl_seconds=ttl_seconds
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/assemble/offline-commercial")
def assemble_offline_commercial(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Local 30s montage. Does not call fal, Kling, D-ID, or OpenAI."""
    _require_owner(user)
    try:
        return get_service(db).render_offline_commercial(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/assemble/final-promo")
def assemble_final_promo(
    project_id: str,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    # Validate ownership/project existence quickly before queueing.
    try:
        get_service(db)._project_or_404(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise

    key = (user.user_id, project_id)
    with _final_promo_lock:
        already_running = key in _final_promo_running
        if not already_running:
            _final_promo_running.add(key)

    queued_at = datetime.now(timezone.utc).isoformat()
    if not already_running:
        background_tasks.add_task(_run_final_promo_background, user.user_id, project_id)

    return {
        "status": "PROCESSING",
        "message": (
            "Final promo render is already running."
            if already_running
            else "Final promo render started in the background."
        ),
        "project_id": project_id,
        "queued_at": queued_at,
        "already_running": already_running,
    }


def _authorized_flag(value: str) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


@router.get("/movie-studio/formats")
def movie_studio_formats(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """List Movie Studio interface location and supported import formats."""
    _require_owner(user)
    from app.core.nova.creative_studio.movie_studio import public_formats

    return public_formats()


@router.get("/projects/{project_id}/movie-studio")
def get_movie_studio(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Reload saved Movie Studio imports, assignments, and missing assets."""
    _require_owner(user)
    try:
        return get_service(db).movie_studio_state(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/storyboard")
async def import_movie_storyboard(
    project_id: str,
    file: UploadFile = File(...),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Import a storyboard into Movie Studio. This does not generate scenes or render a movie."""
    _require_owner(user)
    try:
        payload = await file.read(1 * 1024 * 1024 + 1)
        return get_service(db).import_movie_storyboard(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "storyboard.json",
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/script")
async def import_movie_script(
    project_id: str,
    file: UploadFile = File(...),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Import a script and keep dialogue available for Character Library assignment."""
    _require_owner(user)
    try:
        payload = await file.read(1 * 1024 * 1024 + 1)
        return get_service(db).import_movie_script(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "script.txt",
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/characters/image")
async def import_movie_character_image(
    project_id: str,
    file: UploadFile = File(...),
    name: str = Form(...),
    authorized: str = Form("false"),
    role: str = Form(""),
    clothing: str = Form(""),
    profile: str = Form(""),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Import one character reference image and register it in the Character Library."""
    _require_owner(user)
    try:
        payload = await file.read(15 * 1024 * 1024 + 1)
        return get_service(db).import_movie_character_image(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "character.png",
            name=name,
            authorized=_authorized_flag(authorized),
            role=role,
            clothing=clothing,
            profile=profile,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class MovieCharacterUpdateIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    role: str = Field(default="main", max_length=40)
    clothing: str = Field(default="", max_length=80)
    profile: str = Field(default="", max_length=240)


class MovieCharacterRemoveIn(BaseModel):
    confirm: bool = False
    acknowledge_scene_usage: bool = False


@router.get("/projects/{project_id}/movie-studio/characters/{character_id}/usage")
def movie_character_usage(
    project_id: str,
    character_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List scene and dialogue usage before a Character Library removal."""
    _require_owner(user)
    try:
        return get_service(db).movie_character_usage(user.user_id, project_id, character_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/characters/{character_id}")
def update_movie_character(
    project_id: str,
    character_id: str,
    payload: MovieCharacterUpdateIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Edit a Character Library name, role, clothing note, and profile."""
    _require_owner(user)
    try:
        return get_service(db).update_movie_character(
            user.user_id,
            project_id,
            character_id,
            name=payload.name,
            role=payload.role,
            clothing=payload.clothing,
            profile=payload.profile,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/characters/{character_id}/image")
async def replace_movie_character_image(
    project_id: str,
    character_id: str,
    file: UploadFile = File(...),
    authorized: str = Form("false"),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Replace one reference image without dropping assignments, rigging, or voice."""
    _require_owner(user)
    try:
        payload = await file.read(15 * 1024 * 1024 + 1)
        return get_service(db).replace_movie_character_image(
            user.user_id,
            project_id,
            character_id,
            data=payload,
            filename=file.filename or "character.png",
            authorized=_authorized_flag(authorized),
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/characters/{character_id}/remove")
def remove_movie_character(
    project_id: str,
    character_id: str,
    payload: MovieCharacterRemoveIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Soft-remove one Character Library entry after confirmation and usage checks."""
    _require_owner(user)
    try:
        return get_service(db).remove_movie_character(
            user.user_id,
            project_id,
            character_id,
            confirm=payload.confirm,
            acknowledge_scene_usage=payload.acknowledge_scene_usage,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/characters/{character_id}/restore")
def restore_movie_character(
    project_id: str,
    character_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Restore a soft-removed Character Library entry and its saved assignments."""
    _require_owner(user)
    try:
        return get_service(db).restore_movie_character(user.user_id, project_id, character_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/environments")
async def import_movie_environment(
    project_id: str,
    file: UploadFile = File(...),
    name: str = Form(...),
    authorized: str = Form("false"),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Import one environment image for later scene assignment."""
    _require_owner(user)
    try:
        payload = await file.read(15 * 1024 * 1024 + 1)
        return get_service(db).import_movie_environment(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "environment.png",
            name=name,
            authorized=_authorized_flag(authorized),
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/voices")
async def import_movie_voice(
    project_id: str,
    file: UploadFile = File(...),
    name: str = Form(...),
    authorized: str = Form("false"),
    dialogue_line: int = Form(0),
    duration_seconds: float = Form(0),
    offscreen: str = Form("false"),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Import a character voice file. The character must already be in the Character Library."""
    _require_owner(user)
    try:
        payload = await file.read(12 * 1024 * 1024 + 1)
        return get_service(db).import_movie_audio(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "voice.wav",
            name=name,
            dialogue_line=dialogue_line,
            duration_seconds=duration_seconds,
            offscreen=_authorized_flag(offscreen),
            kind="voice",
            authorized=_authorized_flag(authorized),
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/soundtracks")
async def import_movie_soundtrack(
    project_id: str,
    file: UploadFile = File(...),
    name: str = Form(...),
    authorized: str = Form("false"),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Import a soundtrack file for scene assignment."""
    _require_owner(user)
    try:
        payload = await file.read(12 * 1024 * 1024 + 1)
        return get_service(db).import_movie_audio(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "soundtrack.wav",
            name=name,
            kind="soundtrack",
            authorized=_authorized_flag(authorized),
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/rigs")
async def import_movie_rig(
    project_id: str,
    file: UploadFile = File(...),
    name: str = Form(""),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Import a JSON rig manifest for an existing Character Library entry."""
    _require_owner(user)
    try:
        payload = await file.read(1 * 1024 * 1024 + 1)
        return get_service(db).import_movie_manifest(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "rig.json",
            kind="rig",
            name=name,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/movements")
async def import_movie_movement(
    project_id: str,
    file: UploadFile = File(...),
    name: str = Form(""),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Import a JSON movement manifest for scene assignment."""
    _require_owner(user)
    try:
        payload = await file.read(1 * 1024 * 1024 + 1)
        return get_service(db).import_movie_manifest(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "movement.json",
            kind="movement",
            name=name,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class MovieStudioAssignIn(BaseModel):
    scenes: list[dict[str, Any]] | None = None
    dialogue: list[dict[str, Any]] | None = None
    production_kind: str | None = None


@router.post("/projects/{project_id}/movie-studio/assign")
def assign_movie_studio(
    project_id: str,
    payload: MovieStudioAssignIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Save scene and dialogue assignments. Missing assets stay listed."""
    _require_owner(user)
    try:
        return get_service(db).assign_movie_studio(
            user.user_id,
            project_id,
            scenes=payload.scenes,
            dialogue=payload.dialogue,
            production_kind=payload.production_kind,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/save")
def save_movie_studio(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Persist the current Movie Studio package on the project."""
    _require_owner(user)
    try:
        return get_service(db).save_movie_studio(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


# Owner-validation jobs use existing owner-scoped job storage and a bounded local
# worker; no paid provider, new service, or production gate is involved.
_MOVIE_VALIDATION_KIND = "movie_validation_encode"
_movie_validation_lock = threading.Lock()
_movie_validation_workers: set[str] = set()
_movie_validation_capacity = threading.Semaphore(1)


def _latest_movie_validation_job(service, owner_id: str, project_id: str):
    service._project_or_404(owner_id, project_id)
    rows = [row for row in service.store.list_jobs(project_id, owner_id)
            if row.kind == _MOVIE_VALIDATION_KIND]
    job = max(rows, key=lambda row: (row.created_at, row.id), default=None)
    if job and job.status in {"QUEUED", "RUNNING"} and job.id not in _movie_validation_workers:
        if service._studio_job_is_stale(job):
            job = service._finish_job(
                job, status="ERROR",
                message="Owner validation was interrupted. Reload your saved movie or explicitly start a new encode.",
                asset_ids=list(job.result_asset_ids or []),
            )
    return job


def _run_movie_validation_background(owner_id: str, project_id: str, job_id: str) -> None:
    stop = threading.Event()
    heartbeat = threading.Thread(
        target=_heartbeat_presenter_job, args=(owner_id, project_id, job_id, stop), daemon=True,
    )
    db = None
    try:
        heartbeat.start()
        with _movie_validation_capacity:
            db = SessionLocal()
            service = get_service(db)
            job = next((row for row in service.store.list_jobs(project_id, owner_id)
                        if row.id == job_id and row.kind == _MOVIE_VALIDATION_KIND), None)
            if not job or job.status not in {"QUEUED", "RUNNING"}:
                return
            service._finish_job(job, status="RUNNING", message="Encoding private owner validation MP4.", asset_ids=[])
            state = service.validation_encode_movie_studio(owner_id, project_id, allow_long_form=True)
            asset_id = str((state.get("validation_encode") or {}).get("asset_id") or "")
            if not asset_id:
                raise RuntimeError("Validation result did not include an asset")
            service._finish_job(
                job, status="GENERATED",
                message="Owner validation MP4 ready. Release STOP stays active.",
                asset_ids=[asset_id], provider="nova_imported_character_engine",
            )
    except Exception as exc:
        logger.exception("Owner validation job failed: job=%s", job_id)
        if db is not None:
            db.rollback()
        failure_db = SessionLocal()
        try:
            service = get_service(failure_db)
            job = next((row for row in service.store.list_jobs(project_id, owner_id)
                        if row.id == job_id and row.kind == _MOVIE_VALIDATION_KIND), None)
            if job and job.status in {"QUEUED", "RUNNING"}:
                message = exc.message if isinstance(exc, CreativeStudioError) else "Owner validation failed. Saved project and prior MP4 are preserved."
                service._finish_job(job, status="ERROR", message=message, asset_ids=[])
        finally:
            failure_db.close()
    finally:
        stop.set()
        if db is not None:
            db.close()
        with _movie_validation_lock:
            _movie_validation_workers.discard(job_id)


@router.get("/projects/{project_id}/movie-studio/validation-encode/jobs")
def movie_validation_job_status(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read saved status; never launch work from a GET."""
    _require_owner(user)
    try:
        service = get_service(db)
        with _movie_validation_lock:
            job = _latest_movie_validation_job(service, user.user_id, project_id)
        return {"job": job.as_dict() if job else None, "release_stop": True, "production_allowed": False}
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/validation-encode/jobs", status_code=202)
def queue_movie_validation(
    project_id: str,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Persist the job before responding; render outside the HTTP request."""
    _require_owner(user)
    try:
        service = get_service(db)
        with _movie_validation_lock:
            job = _latest_movie_validation_job(service, user.user_id, project_id)
            if job and job.status in {"QUEUED", "RUNNING"}:
                return {"job": job.as_dict(), "already_running": True, "release_stop": True, "production_allowed": False}
            if not service.movie_studio_render_plan(user.user_id, project_id).get("ready"):
                raise CreativeStudioError("ASSETS_REQUIRED", "Import Character Library artwork and assign each scene before the owner validation encode.", http_status=422)
            job = service._start_job(user.user_id, project_id, _MOVIE_VALIDATION_KIND)
            job = service._finish_job(job, status="QUEUED", message="Private owner validation queued.", asset_ids=[])
            _movie_validation_workers.add(job.id)
            background_tasks.add_task(_run_movie_validation_background, user.user_id, project_id, job.id)
        return {"job": job.as_dict(), "already_running": False, "release_stop": True, "production_allowed": False}
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/validation-encode")
def validation_encode_movie_studio(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Encode a local owner validation MP4. Release STOP stays active."""
    _require_owner(user)
    try:
        return get_service(db).validation_encode_movie_studio(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/produce")
def produce_movie_studio(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Fail closed. Release STOP blocks production and no stand-in movie is rendered."""
    _require_owner(user)
    try:
        blocked = get_service(db).produce_movie_studio(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise
    raise HTTPException(
        status_code=409,
        detail={
            "code": blocked.get("code") or "RELEASE_STOP",
            "message": blocked.get("message"),
            "missing_assets": blocked.get("missing_assets") or [],
            "production_allowed": False,
            "render_started": False,
            "release_stop": True,
        },
    )



@router.post("/projects/{project_id}/movie-studio/sfx")
async def import_movie_sfx(
    project_id: str,
    file: UploadFile = File(...),
    name: str = Form(...),
    authorized: str = Form("false"),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Import a sound-effect file for scene assignment."""
    _require_owner(user)
    try:
        payload = await file.read(12 * 1024 * 1024 + 1)
        return get_service(db).import_movie_audio(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "sfx.wav",
            name=name,
            kind="sfx",
            authorized=_authorized_flag(authorized),
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/movie-studio/render-plan")
def movie_studio_render_plan(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Bind imported Character Library assets to the renderer without starting a render."""
    _require_owner(user)
    try:
        return get_service(db).movie_studio_render_plan(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/movie-studio/preview-frame")
def preview_movie_studio_frame(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> Response:
    """Render one imported-character frame inside Creative Studio. Does not encode a movie."""
    _require_owner(user)
    try:
        preview = get_service(db).preview_movie_studio_frame(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise
    return Response(
        content=preview["png"],
        media_type="image/png",
        headers={
            "X-Movie-Studio-Character-Count": str(preview["character_count"]),
            "X-Movie-Studio-Drawn-Count": str(preview.get("drawn_character_count") or preview["character_count"]),
            "X-Movie-Studio-Preset-Substituted": "false",
            "X-Movie-Studio-Movie-Encoded": "false",
            "X-Movie-Studio-Segmented": "true" if preview.get("segmented") else "false",
        },
    )


@router.post("/projects/{project_id}/export")
def export_project(
    project_id: str,
    payload: ExportIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).export_project(user.user_id, project_id, fmt=(payload.format if payload else "json"))
    except CreativeStudioError as exc:
        _raise(exc)
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


