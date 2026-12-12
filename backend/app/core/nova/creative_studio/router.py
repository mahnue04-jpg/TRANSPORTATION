"""Nova Creative Studio HTTP API. Planning/script mode. No publishing."""

from __future__ import annotations

import os
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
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


def _recover_scene_jobs(service, owner_id: str, project_id: str, tasks: BackgroundTasks) -> None:
    """Reconnect only to persisted tasks; never create paid work from a GET."""
    with _scene_lock:
        assets = {row.id: row for row in service.store.list_assets(project_id, owner_id)}
        for job in service.store.list_jobs(project_id, owner_id):
            if job.kind == "first_shot_video" and job.status in {"QUEUED", "RUNNING"} and job.id not in _scene_workers:
                # A different web process may be checking a fresh job while the
                # actual worker is still running. Do not overwrite its state.
                try:
                    touched = datetime.fromisoformat(str(job.updated_at).replace("Z", "+00:00"))
                    if touched.tzinfo is None:
                        touched = touched.replace(tzinfo=timezone.utc)
                    age_seconds = (datetime.now(timezone.utc) - touched).total_seconds()
                except (TypeError, ValueError, OverflowError):
                    age_seconds = 1200
                if age_seconds < 1200:
                    continue
                # A restarted controlled paid-shot worker must never resubmit
                # without reconciling a persisted provider task identifier.
                # Keep a completed saved asset if present; otherwise report
                # ambiguity for owner review rather than claiming a safe retry.
                linked = [assets[asset_id] for asset_id in job.result_asset_ids
                          if asset_id in assets and assets[asset_id].kind == "video"]
                complete = [row for row in linked if row.status == "GENERATED" and row.url]
                if complete:
                    service._finish_job(
                        job, status="GENERATED",
                        message="Recovered a saved controlled five-second video; inspect playback and motion.",
                        asset_ids=[row.id for row in complete],
                    )
                else:
                    service._finish_job(
                        job, status="ERROR",
                        message="Controlled shot interrupted. Provider submission may have occurred. "
                                "Review saved task ID and provider usage manually; no automatic retry.",
                        asset_ids=job.result_asset_ids,
                    )
                continue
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


def _run_scene_background(owner_id: str, project_id: str, job_id: str, first_shot_reference_id: str | None = None) -> None:
    db = None
    job = None
    _scene_capacity.acquire()
    try:
        db = SessionLocal()
        service = get_service(db)
        job = next(row for row in service.store.list_jobs(project_id, owner_id) if row.id == job_id)
        deadline = time.monotonic() + 900
        while True:
            service._finish_job(job, status="RUNNING", message="Generating scene artwork and video.", asset_ids=job.result_asset_ids)
            if first_shot_reference_id is None:
                result = service.request_video_generation(owner_id, project_id, job=job)
            else:
                result = service.request_video_generation(
                    owner_id, project_id, job=job,
                    single_shot_reference_id=first_shot_reference_id,
                )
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
    email = str(getattr(user, "email", "") or "").strip().lower()
    if email and email in _owner_emails():
        return
    if os.getenv("PYTEST_CURRENT_TEST"):
        return
    # Fall back: authenticated Nova users may use planning studio in V1 lab mode.
    if getattr(user, "user_id", None):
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


class DramaCharacterIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=600)
    voice: str = Field(min_length=1, max_length=30)


class DramaIn(BaseModel):
    setting: str = Field(min_length=1, max_length=1000)
    characters: list[DramaCharacterIn] = Field(min_length=2, max_length=2)
    dialogue: str = Field(min_length=1, max_length=3500)


_drama_lock = threading.Lock()
_drama_workers: set[str] = set()


def _run_drama_background(owner_id: str, project_id: str, job_id: str, action: str):
    db = SessionLocal()
    try:
        service = get_service(db)
        job = next(row for row in service.store.list_jobs(project_id, owner_id) if row.id == job_id)
        service._finish_job(job, status="RUNNING", message=f"Short drama {action} in progress.", asset_ids=[])
        if action == "voices":
            service.generate_drama_voices(owner_id, project_id, job=job)
        else:
            service.assemble_drama(owner_id, project_id, job=job)
    except Exception:
        logger.exception("Short drama worker failed: %s", job_id)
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


@router.get("/professional-pipeline/audit")
def professional_pipeline_audit_endpoint(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Read-only pipeline honesty audit + gated provider matrix. No spend."""
    _require_owner(user)
    from app.core.nova.creative_studio.professional_pipeline import pipeline_audit_report

    return pipeline_audit_report()


@router.get("/cinematic/genova-5s-prepare")
def cinematic_genova_5s_prepare_endpoint(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Quote the 5s photoreal Genova Kling test. Pricing GET only — never submits."""
    _require_owner(user)
    from app.core.nova.creative_studio.cinematic_engine import prepare_genova_5s_photoreal_test

    return prepare_genova_5s_photoreal_test(probe_pricing=True)


@router.get("/cinematic/genova-30s-prepare")
def cinematic_genova_30s_prepare_endpoint(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Quote the reusable 30s Genova commercial (≤ $8). Pricing GET only — never submits."""
    _require_owner(user)
    from app.core.nova.creative_studio.cinematic_engine import prepare_genova_commercial_30s

    return prepare_genova_commercial_30s(probe_pricing=True)


@router.get("/cinematic/customer-workflow")
def cinematic_customer_workflow_endpoint(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.cinematic_engine import cinematic_customer_workflow

    return cinematic_customer_workflow()


@router.get("/professional-pipeline/capabilities")
def professional_pipeline_capabilities_endpoint(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Provider capability matrix without network spend or paid submit."""
    _require_owner(user)
    from app.core.nova.creative_studio.professional_pipeline import provider_capability_matrix

    return provider_capability_matrix()


@router.get("/workflow/customer-checklist")
def customer_workflow_checklist_endpoint(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.scene_revision import customer_workflow_checklist

    return customer_workflow_checklist()


class CharacterProfileIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    appearance: str = Field(default="", max_length=2000)
    skin_complexion: str = Field(default="", max_length=200)
    hair: str = Field(default="", max_length=200)
    body_proportions: str = Field(default="", max_length=200)
    clothing: str = Field(default="", max_length=500)
    voice: str = Field(default="alloy", max_length=40)
    speaking_style: str = Field(default="", max_length=500)
    personality: str = Field(default="", max_length=500)
    age_appearance: str = Field(default="", max_length=120)
    physical_characteristics: str = Field(default="", max_length=1000)
    reference_asset_ids: list[str] = Field(default_factory=list)
    project_ids: list[str] = Field(default_factory=list)
    palette_seed: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


@router.get("/characters")
def list_character_profiles(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.character_identity import character_identity_store

    rows = character_identity_store().list_for_owner(user.user_id)
    return {"characters": [row.as_dict() for row in rows], "paid_provider_charges": False}


@router.post("/characters")
def create_character_profile_endpoint(
    payload: CharacterProfileIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.character_identity import create_character_profile

    try:
        row = create_character_profile(user.user_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"character": row.as_dict()}


@router.post("/characters/{character_id}/attach/{project_id}")
def attach_character_to_project(
    character_id: str,
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    get_service(db)._project_or_404(user.user_id, project_id)
    from app.core.nova.creative_studio.character_identity import character_identity_store

    try:
        row = character_identity_store().attach_to_project(character_id, user.user_id, project_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc
    return {"character": row.as_dict()}


class SceneRevisionIn(BaseModel):
    scene_id: str = Field(..., min_length=1, max_length=80)
    patch: dict[str, Any] = Field(default_factory=dict)


class SceneReorderIn(BaseModel):
    ordered_ids: list[str] = Field(..., min_length=1)


class SelectiveRegenerateIn(BaseModel):
    regenerate_ids: list[str] = Field(default_factory=list)


@router.post("/projects/{project_id}/scenes/revise")
def revise_project_scene(
    project_id: str,
    payload: SceneRevisionIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Patch one scene without regenerating the whole production."""
    _require_owner(user)
    service = get_service(db)
    service._project_or_404(user.user_id, project_id)
    scenes = [s.as_dict() for s in service.store.list_scenes(project_id, user.user_id)]
    from app.core.nova.creative_studio.scene_revision import revise_scene

    target = next(
        (
            s
            for s in scenes
            if str(s.get("id") or s.get("scene_id")) == payload.scene_id
        ),
        None,
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Scene not found")
    updated = revise_scene(target, payload.patch)
    return {
        "scene": updated,
        "full_production_regenerate": False,
        "paid_provider_charges": False,
    }


@router.post("/projects/{project_id}/scenes/reorder")
def reorder_project_scenes(
    project_id: str,
    payload: SceneReorderIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    service = get_service(db)
    service._project_or_404(user.user_id, project_id)
    scenes = [s.as_dict() for s in service.store.list_scenes(project_id, user.user_id)]
    from app.core.nova.creative_studio.scene_revision import reorder_scenes

    try:
        reordered = reorder_scenes(scenes, payload.ordered_ids)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"scenes": reordered, "paid_provider_charges": False}


@router.post("/projects/{project_id}/scenes/selective-regenerate")
def selective_regenerate_scenes(
    project_id: str,
    payload: SelectiveRegenerateIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    service = get_service(db)
    service._project_or_404(user.user_id, project_id)
    scenes = [s.as_dict() for s in service.store.list_scenes(project_id, user.user_id)]
    from app.core.nova.creative_studio.scene_revision import selective_regenerate_plan

    return selective_regenerate_plan(scenes, regenerate_ids=payload.regenerate_ids)


class BudgetConfirmIn(BaseModel):
    confirmed: bool = True
    acknowledged_estimate_usd: float | None = None
    note: str = Field(default="", max_length=500)
    quote_fingerprint: str | None = Field(default=None, min_length=64, max_length=64)


@router.get("/fal-first-shot-diagnostic")
def fal_first_shot_diagnostic_endpoint(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Read-only account-pricing probe; no generation or financial mutation."""
    _require_owner(user)
    from app.core.nova.creative_studio.fal_diagnostic import fal_first_shot_diagnostic
    return fal_first_shot_diagnostic()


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


@router.get("/projects/{project_id}/first-shot-readiness")
def first_shot_preflight(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-scoped, non-billable first-shot report; never posts to providers."""
    from app.core.nova.creative_studio.first_shot_readiness import first_shot_readiness
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    _require_owner(user)
    try:
        service = get_service(db)
        project = service._project_or_404(user.user_id, project_id)
        quote = service.preflight_quote(user.user_id, project_id)
        report = first_shot_readiness(
            scenes=service.store.list_scenes(project_id, user.user_id),
            assets=service.store.list_assets(project_id, user.user_id),
            provider_status=video_provider().status(),
            budget_confirmed=quote.get("owner_budget_confirmed") is True,
            media_resolver=_resolve_creative_media_url,
            approved_presenter_image_asset_id=(project.metadata or {}).get("approved_genova_image_asset_id"),
        )
        # Actual paid submission refuses non-durable stores. Surface the same
        # gate in the FREE readiness report so owner cannot be misled by READY.
        from app.core.nova.creative_studio.store import DbCreativeStudioStore
        if not isinstance(service.store, DbCreativeStudioStore):
            report["blockers"].append("DURABLE_SHOT_CLAIM_REQUIRED")
            report["status"] = "BLOCKED"
        return report
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/commercial-acceptance-prepare")
def commercial_acceptance_prepare(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Prepare-only commercial acceptance package. Never submits paid generation."""
    from app.core.nova.creative_studio.commercial_acceptance import prepare_generation_acceptance
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    _require_owner(user)
    try:
        service = get_service(db)
        project = service._project_or_404(user.user_id, project_id)
        quote = service.preflight_quote(user.user_id, project_id)
        assets = service.store.list_assets(project_id, user.user_id)
        scenes = service.store.list_scenes(project_id, user.user_id)
        meta = dict(project.metadata or {})
        video_assets = [
            asset for asset in assets
            if str(getattr(asset, "kind", "") or "") in {"video", "presenter_video"}
        ]
        latest = video_assets[-1] if video_assets else None
        asset_meta = dict(getattr(latest, "metadata", None) or {}) if latest else {}
        private_ref = None
        sha256 = None
        if latest is not None:
            url = str(getattr(latest, "url", "") or "")
            if url.startswith("private-studio-s3://"):
                private_ref = url
            sha256 = asset_meta.get("sha256") or asset_meta.get("content_sha256")
        package = prepare_generation_acceptance(
            scenes=scenes,
            assets=assets,
            provider_status=video_provider().status(),
            budget_confirmed=quote.get("owner_budget_confirmed") is True,
            media_resolver=_resolve_creative_media_url,
            approved_presenter_image_asset_id=meta.get("approved_genova_image_asset_id"),
            asset_metadata=asset_meta,
            private_ref=private_ref,
            owner_id=user.user_id,
            project_id=project_id,
            sha256=sha256 if isinstance(sha256, str) else None,
        )
        package["project_id"] = project_id
        package["project_preflight"] = {
            "owner_budget_confirmed": quote.get("owner_budget_confirmed") is True,
            "estimated_total_usd": quote.get("estimated_total_usd"),
            "paid_render_allowed": quote.get("paid_render_allowed"),
        }
        return package
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/commercial-pipeline-prepare")
def commercial_pipeline_prepare(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Prepare-only end-to-end commercial pipeline. Never submits paid generation."""
    from app.core.nova.creative_studio.commercial_pipeline import prepare_commercial_pipeline
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    _require_owner(user)
    try:
        service = get_service(db)
        project = service._project_or_404(user.user_id, project_id)
        quote = service.preflight_quote(user.user_id, project_id)
        assets = service.store.list_assets(project_id, user.user_id)
        scenes = service.store.list_scenes(project_id, user.user_id)
        meta = dict(project.metadata or {})
        jobs = [
            {"id": j.id, "kind": j.kind, "status": j.status}
            for j in service.store.list_jobs(project_id, user.user_id)
        ]
        video_assets = [
            asset for asset in assets
            if str(getattr(asset, "kind", "") or "") in {"video", "presenter_video"}
        ]
        latest = video_assets[-1] if video_assets else None
        asset_meta = dict(getattr(latest, "metadata", None) or {}) if latest else {}
        project_state = {
            "brief": meta.get("brief") or True,
            "script": next((a.content for a in assets if a.kind == "script"), None),
            "storyboard": next((a.content for a in assets if a.kind == "storyboard"), None),
            "scenes": scenes,
            "scene_jobs": jobs,
            "narration": meta.get("approved_genova_narration") or meta.get("narration"),
            "voiceover": next((a.content for a in assets if a.kind == "voiceover"), None),
            "captions": next((a.content for a in assets if a.kind == "caption"), None),
            "captions_burned_in": asset_meta.get("captions_burned_in"),
            "subtitle_url": asset_meta.get("subtitle_url"),
            "captions_sidecar_ready": asset_meta.get("captions_sidecar_ready"),
            "master_export_ready": asset_meta.get("final_promo") is True,
            "asset_metadata": asset_meta,
            "private_ref": (
                str(getattr(latest, "url", "") or "")
                if latest and str(getattr(latest, "url", "") or "").startswith("private-studio-s3://")
                else None
            ),
            "sha256": asset_meta.get("sha256") or asset_meta.get("content_sha256"),
        }
        return prepare_commercial_pipeline(
            owner_id=user.user_id,
            project_id=project_id,
            project_state=project_state,
            scenes=scenes,
            assets=assets,
            provider_status=video_provider().status(),
            budget_confirmed=quote.get("owner_budget_confirmed") is True,
            media_resolver=_resolve_creative_media_url,
            asset_id=getattr(latest, "id", None),
            sha256=project_state.get("sha256") if isinstance(project_state.get("sha256"), str) else None,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/commercial-owner-release-bundle")
def commercial_owner_release_bundle(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Costed acceptance + deploy/rollback runbook. Never deploys or spends."""
    from app.core.nova.creative_studio.commercial_runbook import build_owner_release_bundle

    _require_owner(user)
    try:
        service = get_service(db)
        service._project_or_404(user.user_id, project_id)
        bundle = build_owner_release_bundle()
        bundle["project_id"] = project_id
        return bundle
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/short-real-video-acceptance")
def short_real_video_acceptance(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Prepare-only short real-video acceptance with exact pricing. Never pays providers."""
    from app.core.nova.creative_studio.short_real_video_acceptance import (
        prepare_short_real_video_acceptance,
    )

    _require_owner(user)
    try:
        service = get_service(db)
        service._project_or_404(user.user_id, project_id)
        assets = service.store.list_assets(project_id, user.user_id)
        video_assets = [
            asset for asset in assets
            if str(getattr(asset, "kind", "") or "") in {"video", "presenter_video"}
        ]
        latest = video_assets[-1] if video_assets else None
        asset_meta = dict(getattr(latest, "metadata", None) or {}) if latest else {}
        private_ref = None
        sha256 = None
        if latest is not None:
            url = str(getattr(latest, "url", "") or "")
            if url.startswith("private-studio-s3://"):
                private_ref = url
            sha256 = asset_meta.get("sha256") or asset_meta.get("content_sha256")
        package = prepare_short_real_video_acceptance(
            owner_id=user.user_id,
            project_id=project_id,
            asset_metadata=asset_meta,
            private_ref=private_ref,
            sha256=sha256 if isinstance(sha256, str) else None,
        )
        package["project_id"] = project_id
        return package
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/amicor-commercial-30s-prepare")
def amicor_commercial_30s_prepare(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Prepare-only complete 30s AMICOR commercial package. Never pays providers."""
    from app.core.nova.creative_studio.amicor_commercial_30s import prepare_amicor_commercial_30s

    _require_owner(user)
    try:
        service = get_service(db)
        service._project_or_404(user.user_id, project_id)
        assets = service.store.list_assets(project_id, user.user_id)
        video_assets = [
            asset for asset in assets
            if str(getattr(asset, "kind", "") or "") in {"video", "presenter_video"}
        ]
        latest = video_assets[-1] if video_assets else None
        asset_meta = dict(getattr(latest, "metadata", None) or {}) if latest else {}
        private_ref = None
        sha256 = None
        if latest is not None:
            url = str(getattr(latest, "url", "") or "")
            if url.startswith("private-studio-s3://"):
                private_ref = url
            sha256 = asset_meta.get("sha256") or asset_meta.get("content_sha256")
        package = prepare_amicor_commercial_30s(
            owner_id=user.user_id,
            project_id=project_id,
            asset_metadata=asset_meta,
            private_ref=private_ref,
            sha256=sha256 if isinstance(sha256, str) else None,
        )
        package["project_id"] = project_id
        return package
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/av-quality-gate")
def project_av_quality_gate(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run automatic AV quality checks. Failures block commercial approval."""
    from pathlib import Path

    from app.core.nova.creative_studio.media_evidence import run_media_backed_av_gate
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    _require_owner(user)
    try:
        service = get_service(db)
        project = service._project_or_404(user.user_id, project_id)
        assets = service.store.list_assets(project_id, user.user_id)
        video_assets = [
            asset for asset in assets
            if str(getattr(asset, "kind", "") or "") in {"video", "presenter_video"}
        ]
        latest = video_assets[-1] if video_assets else None
        asset_meta = dict(getattr(latest, "metadata", None) or {}) if latest else {}
        script = str(
            asset_meta.get("approved_genova_narration")
            or asset_meta.get("narration_script")
            or (asset_meta.get("narration") or {}).get("script")
            or getattr(project, "script", None)
            or ""
        )
        local_mp4 = None
        for candidate in (
            asset_meta.get("local_mp4"),
            asset_meta.get("video_path"),
            getattr(latest, "url", None),
        ):
            if not candidate:
                continue
            resolved = Path(str(candidate)) if Path(str(candidate)).is_file() else _resolve_creative_media_url(str(candidate))
            if resolved is not None and Path(resolved).is_file():
                local_mp4 = Path(resolved)
                break
        media_gate = run_media_backed_av_gate(
            script=script,
            local_mp4=local_mp4,
            metadata=asset_meta,
            scene_count=int(asset_meta.get("scene_count") or len(getattr(project, "scenes", []) or []) or 0),
        )
        gate = media_gate["gate"]
        stamped = media_gate["metadata"]
        return {
            "project_id": project_id,
            "av_quality_gate": gate,
            "media_hydrate": {
                "media_present": media_gate["hydrate"].get("media_present"),
                "evidence_source": media_gate["hydrate"].get("evidence_source"),
                "paths": media_gate["hydrate"].get("paths"),
                "blockers": media_gate["hydrate"].get("blockers"),
            },
            "commercial_approval_allowed": gate.get("commercial_approval_allowed") is True,
            "stamped_metadata_flags": {
                "av_quality_ok": stamped.get("av_quality_ok"),
                "caption_alignment_ok": stamped.get("caption_alignment_ok"),
                "lip_sync_verified": stamped.get("lip_sync_verified"),
                "commercial_approval_allowed": stamped.get("commercial_approval_allowed"),
                "lip_sync_evidence_source": stamped.get("lip_sync_evidence_source"),
            },
            "paid_execution_authorized": False,
            "note": (
                "AV quality gate re-probes on-disk MP4/WAV/SRT when available. "
                "Failures block commercial approval. Prepare-only."
            ),
        }
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/commercial-templates")
def commercial_templates_list(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    from app.core.nova.creative_studio.commercial_templates import list_commercial_templates

    _require_owner(user)
    return list_commercial_templates()


@router.get("/commercial-templates/{template_id}")
def commercial_template_prepare(
    template_id: str,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    from app.core.nova.creative_studio.commercial_templates import prepare_commercial_template

    _require_owner(user)
    return prepare_commercial_template(template_id)


@router.get("/platform-export-profiles")
def platform_export_profiles(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    from app.core.nova.creative_studio.platform_exports import list_platform_export_profiles

    _require_owner(user)
    return list_platform_export_profiles()


@router.post("/projects/{project_id}/platform-exports-prepare")
def platform_exports_prepare(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from pathlib import Path

    from app.core.nova.creative_studio.media_evidence import run_media_backed_av_gate
    from app.core.nova.creative_studio.platform_exports import prepare_platform_export_package
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    _require_owner(user)
    try:
        service = get_service(db)
        service._project_or_404(user.user_id, project_id)
        assets = service.store.list_assets(project_id, user.user_id)
        video_assets = [
            asset for asset in assets
            if str(getattr(asset, "kind", "") or "") in {"video", "presenter_video"}
        ]
        latest = video_assets[-1] if video_assets else None
        asset_meta = dict(getattr(latest, "metadata", None) or {}) if latest else {}
        script = str(
            asset_meta.get("approved_genova_narration")
            or asset_meta.get("narration_script")
            or (asset_meta.get("narration") or {}).get("script")
            or ""
        )
        local_mp4 = None
        for candidate in (
            asset_meta.get("local_mp4"),
            asset_meta.get("video_path"),
            getattr(latest, "url", None),
        ):
            if not candidate:
                continue
            resolved = Path(str(candidate)) if Path(str(candidate)).is_file() else _resolve_creative_media_url(str(candidate))
            if resolved is not None and Path(resolved).is_file():
                local_mp4 = Path(resolved)
                break
        media_gate = run_media_backed_av_gate(
            script=script,
            local_mp4=local_mp4,
            metadata=asset_meta,
        )
        gate = media_gate["gate"]
        package = prepare_platform_export_package(
            source_metadata=media_gate["metadata"],
            av_quality_ok=gate.get("ok") is True,
        )
        package["project_id"] = project_id
        package["av_quality_gate"] = gate
        package["media_hydrate"] = {
            "media_present": media_gate["hydrate"].get("media_present"),
            "evidence_source": media_gate["hydrate"].get("evidence_source"),
            "paths": media_gate["hydrate"].get("paths"),
        }
        return package
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class GrowthCreativeBridgeIn(BaseModel):
    growth_package: dict[str, Any] = Field(default_factory=dict)
    owner_approved: bool = False


@router.post("/projects/{project_id}/growth-creative-bridge")
def growth_creative_bridge(
    project_id: str,
    payload: GrowthCreativeBridgeIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Turn approved Growth strategies into Creative briefs. Prepare-only."""
    from app.core.nova.creative_studio.growth_creative_bridge import build_commercial_brief_from_growth

    _require_owner(user)
    try:
        service = get_service(db)
        service._project_or_404(user.user_id, project_id)
        result = build_commercial_brief_from_growth(
            growth_package=payload.growth_package,
            owner_approved=payload.owner_approved,
        )
        result["project_id"] = project_id
        return result
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/project-recovery-plan")
def project_recovery_plan(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Idempotent recovery plan for interrupted jobs. Never reposts paid work."""
    from app.core.nova.creative_studio.project_recovery import plan_project_recovery

    _require_owner(user)
    try:
        service = get_service(db)
        service._project_or_404(user.user_id, project_id)
        jobs = [
            {
                "id": getattr(job, "id", None),
                "kind": getattr(job, "kind", None),
                "status": getattr(job, "status", None),
            }
            for job in service.store.list_jobs(project_id, user.user_id)
        ]
        assets = [
            {"url": getattr(asset, "url", None)}
            for asset in service.store.list_assets(project_id, user.user_id)
        ]
        plan = plan_project_recovery(jobs=jobs, assets=assets)
        plan["project_id"] = project_id
        return plan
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
            quote_fingerprint=payload.quote_fingerprint,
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


@router.post("/projects/{project_id}/duplicate")
def duplicate_project(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).duplicate_project(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/soft-delete")
def soft_delete_project(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).soft_delete_project(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/restore")
def restore_project(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).restore_project(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects")
def list_projects(
    include_deleted: bool = Query(False),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    rows = get_service(db).list_projects(user.user_id, include_deleted=include_deleted)
    return {"count": len(rows), "projects": rows, "include_deleted": bool(include_deleted)}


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
        return get_service(db).generate_image_prompt(user.user_id, project_id, aspect_ratio=aspect)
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
        return service.request_image_generation(
            user.user_id,
            project_id,
            aspect_ratio=(payload.aspect_ratio if payload else "1:1"),
            prompt=(payload.prompt if payload else None),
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


class FirstShotSubmitIn(BaseModel):
    # Explicit action approval distinct from viewing a nonbillable quote.
    confirm_paid_generation: bool = False
    reference_image_asset_id: str = Field(min_length=1, max_length=160)
    # Required explicit per-shot limit, separate from the planning estimate.
    max_cost_usd: float = Field(gt=0, le=1, allow_inf_nan=False)


@router.post("/projects/{project_id}/generate/first-shot")
def generate_first_shot(
    project_id: str,
    payload: FirstShotSubmitIn,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Submit at most one five-second Kling shot for an approved one-scene project.

    Never enable providers, grant a budget, buy credits, or generate fallback
    image motion. Existing scene generation remains a separate workflow.
    """
    from app.core.nova.creative_studio.first_shot_readiness import first_shot_readiness
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    _require_owner(user)
    if payload.confirm_paid_generation is not True:
        raise HTTPException(status_code=422, detail={
            "code": "EXPLICIT_SHOT_APPROVAL_REQUIRED",
            "message": "Approve exactly one potentially billable five-second Kling shot.",
        })
    service = get_service(db)
    try:
        project = service._project_or_404(user.user_id, project_id)
        service.require_budget_confirmation_for_paid(user.user_id, project_id)
        if video_provider().provider_id != "fal_kling_video":
            raise CreativeStudioError(
                "KLING_FIVE_SECOND_PROVIDER_REQUIRED",
                "Select the guarded five-second Kling provider before starting this shot.",
                http_status=422,
            )
        quote = service.preflight_quote(user.user_id, project_id)
        report = first_shot_readiness(
            scenes=service.store.list_scenes(project_id, user.user_id),
            assets=service.store.list_assets(project_id, user.user_id),
            provider_status=video_provider().status(),
            budget_confirmed=quote.get("owner_budget_confirmed") is True,
            media_resolver=_resolve_creative_media_url,
            approved_presenter_image_asset_id=(project.metadata or {}).get("approved_genova_image_asset_id"),
        )
        if report["status"] != "READY_TO_REQUEST":
            raise CreativeStudioError(
                "FIRST_SHOT_NOT_READY",
                "The controlled five-second shot is blocked: " + ", ".join(report["blockers"]),
                http_status=422,
            )
        if report["reference_image_asset_id"] != payload.reference_image_asset_id:
            raise CreativeStudioError(
                "FIRST_SHOT_REFERENCE_CHANGED",
                "The reference image changed. Run the free readiness check again.",
                http_status=409,
            )
        # The existing queued worker processes one storyboard scene per job.
        # Refuse any prior scene video so a second paid post cannot be mistaken
        # for part of the first acceptance test.
        with _scene_lock:
            if any(row.kind in {"video", "first_shot_video"} for row in service.store.list_jobs(project_id, user.user_id)):
                raise CreativeStudioError(
                    "FIRST_SHOT_ALREADY_ATTEMPTED",
                    "A video job already exists. Review or reconcile it before another paid submission.",
                    http_status=409,
                )
            if any(row.kind == "video" for row in service.store.list_assets(project_id, user.user_id)):
                raise CreativeStudioError(
                    "FIRST_SHOT_VIDEO_EXISTS",
                    "This project already has video results. Use a fresh one-scene acceptance project.",
                    http_status=409,
                )
            # A database compare-and-swap is authoritative across web processes.
            # Refuse the in-memory fallback: it cannot guarantee one paid post.
            from app.core.nova.creative_studio.store import DbCreativeStudioStore
            if not isinstance(service.store, DbCreativeStudioStore):
                raise CreativeStudioError(
                    "DURABLE_SHOT_CLAIM_REQUIRED",
                    "A shared database is required for a controlled paid shot.",
                    http_status=503,
                )
            import uuid
            claim_id = uuid.uuid4().hex
            current_meta = dict(project.metadata or {})
            if current_meta.get("first_shot_paid_claim"):
                raise CreativeStudioError(
                    "FIRST_SHOT_ALREADY_RESERVED",
                    "This project already has a controlled shot reservation.",
                    http_status=409,
                )
            reserved_meta = dict(current_meta)
            reserved_meta["first_shot_paid_claim"] = {
                "id": claim_id,
                "reference_image_asset_id": payload.reference_image_asset_id,
                "state": "RESERVED",
                "max_cost_usd": payload.max_cost_usd,
            }
            if not service.store.compare_and_swap_project_metadata(
                project_id, user.user_id, current_meta, reserved_meta
            ):
                raise CreativeStudioError(
                    "FIRST_SHOT_CONCURRENT_REQUEST",
                    "Another request changed this project. No video was submitted.",
                    http_status=409,
                )
            job = service._start_job(user.user_id, project_id, "first_shot_video")
            service._finish_job(
                job, status="QUEUED",
                message="One explicitly authorized five-second Kling shot queued.",
                asset_ids=[],
            )
            _scene_workers.add(job.id)
            background_tasks.add_task(
                _run_scene_background, user.user_id, project_id, job.id, payload.reference_image_asset_id,
            )
        return {
            "status": "PROCESSING", "job": job.as_dict(),
            "scope": "ONE_FIVE_SECOND_KLING_SHOT",
            "already_running": False,
        }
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
        # A controlled paid first shot has a separate immutable job kind. Do
        # not allow the general storyboard route to start a second render.
        if any(row.kind == "first_shot_video" for row in service.store.list_jobs(project_id, user.user_id)):
            raise CreativeStudioError(
                "CONTROLLED_FIRST_SHOT_PROJECT",
                "A controlled first-shot job exists; review its saved result before more generation.",
                http_status=409,
            )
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
            "lip_sync": payload.presenter_mode == "head",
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
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        payload = await file.read()
        return get_service(db).persist_browser_final_promo(
            user.user_id,
            project_id,
            data=payload,
            filename=file.filename or "amicor-nova-final-promo.webm",
            content_type=file.content_type or "video/webm",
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
        return get_service(db).get_generation_job(user.user_id, project_id, job_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


def _verified_remote_video_chunks(stream, expected_size: int, sha256: str):
    """Stream bounded owner-authorized MP4 bytes with an end-to-end digest.

    A checksum or length mismatch fails before HTTP stream completion.
    The client must discard interrupted transfers; no new export is started.
    """
    import hashlib
    if not isinstance(sha256, str) or len(sha256) != 64 or expected_size <= 0:
        stream.close()
        raise ValueError("Invalid verified private MP4 metadata.")
    transferred = 0
    digest = hashlib.sha256()
    try:
        while transferred < expected_size:
            chunk = stream.read(min(256 * 1024, expected_size - transferred))
            if not chunk:
                raise OSError("Private MP4 stream ended before its verified size.")
            transferred += len(chunk)
            if transferred > expected_size:
                raise OSError("Private MP4 stream exceeded its verified size.")
            digest.update(chunk)
            yield chunk
        if stream.read(1):
            raise OSError("Private MP4 stream exceeds its verified size.")
        if digest.hexdigest() != sha256:
            raise OSError("Private MP4 content checksum mismatch.")
    finally:
        stream.close()


@router.get("/projects/{project_id}/assets/{asset_id}/browser-compatibility")
def inspect_saved_video_browser_compatibility(
    project_id: str,
    asset_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read-only, owner-scoped probe of an EXISTING local video, never a new render.

    A remote-only original is not downloaded into the web worker. No path, file
    bytes, access tokens or raw ffprobe errors are returned to the browser.
    """
    _require_owner(user)
    studio = get_service(db)
    try:
        path, media_type, _filename = studio.open_asset_file(
            user.user_id, project_id, asset_id, part="media"
        )
        if media_type != "video/mp4":
            raise HTTPException(status_code=422, detail="Selected asset is not an MP4.")
        from app.core.nova.creative_studio.video_import import inspect_existing_video
        return inspect_existing_video(path)
    except CreativeStudioError as exc:
        _raise(exc)
        raise
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=422,
            detail="Saved video could not be inspected safely. Original was not changed.",
        ) from exc


@router.get("/projects/{project_id}/assets/{asset_id}/file")
def download_asset_file(
    project_id: str,
    asset_id: str,
    request: Request,
    part: str = Query(default="media"),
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
    studio = get_service(db)
    try:
        remote = studio.open_private_remote_asset(user.user_id, project_id, asset_id, part=part)
        if remote is not None:
            stream, media_type, filename = remote
            expected_bytes = remote.expected_bytes
            expected_sha256 = remote.expected_sha256
            from urllib.parse import quote
            return StreamingResponse(
                _verified_remote_video_chunks(stream, expected_bytes, expected_sha256),
                media_type=media_type,
                headers={
                    "Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename),
                    "Content-Length": str(expected_bytes),
                    "Cache-Control": "private, no-store",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        path, media_type, filename = studio.open_asset_file(
            user.user_id, project_id, asset_id, part=part,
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


class GenovaImageApprovalIn(BaseModel):
    asset_id: str | None = None


@router.get("/projects/{project_id}/genova-narration")
def genova_narration_readiness(project_id: str, user: UserContext = Depends(get_current_user_context), db: Session = Depends(get_db)) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).genova_narration_readiness(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.put("/projects/{project_id}/genova-narration-approval")
def approve_genova_narration(project_id: str, payload: GenovaImageApprovalIn, user: UserContext = Depends(get_current_user_context), db: Session = Depends(get_db)) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).set_genova_narration_approval(user.user_id, project_id, payload.asset_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/genova-narration-upload")
async def upload_genova_narration(
    project_id: str,
    file: UploadFile = File(...),
    script: str = Form(..., min_length=1, max_length=10000),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        content_type = str(file.content_type or "").split(";", 1)[0].strip().lower()
        data = await file.read(32 * 1024 * 1024 + 1)
        return get_service(db).upload_genova_narration(user.user_id, project_id, data, script, content_type=content_type)
    except CreativeStudioError as exc:
        _raise(exc)
        raise
    finally:
        await file.close()


@router.post("/projects/{project_id}/finished-video-upload")
async def import_finished_video(
    project_id: str,
    file: UploadFile = File(...),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.video_import import MAX_VIDEO_BYTES
    from starlette.concurrency import run_in_threadpool
    try:
        content_type = str(file.content_type or "").split(";", 1)[0].strip().lower()
        data = await file.read(MAX_VIDEO_BYTES + 1)
        return await run_in_threadpool(get_service(db).import_finished_video,
            user.user_id, project_id, data, content_type=content_type)
    except CreativeStudioError as exc:
        _raise(exc)
        raise
    finally:
        await file.close()


@router.post("/projects/{project_id}/genova-image-upload")
async def upload_genova_image(
    project_id: str,
    file: UploadFile = File(...),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        content_type = str(file.content_type or "").split(";", 1)[0].strip().lower()
        if content_type not in {"image/png", "image/jpeg", "image/webp"}:
            raise CreativeStudioError("INVALID_IMAGE", "Declare a PNG, JPEG, or WebP image type.", http_status=422)
        data = await file.read(8 * 1024 * 1024 + 1)
        return get_service(db).upload_genova_presenter_image(
            user.user_id, project_id, data, file.filename or "presenter.png", content_type=content_type)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.put("/projects/{project_id}/genova-image-approval")
def approve_genova_image(
    project_id: str,
    payload: GenovaImageApprovalIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return get_service(db).set_genova_presenter_approval(user.user_id, project_id, payload.asset_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/genova-avatar-readiness")
def genova_avatar_readiness(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-only Genova provider preflight, no generation or billing."""
    _require_owner(user)
    try:
        return get_service(db).genova_avatar_readiness(user.user_id, project_id)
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


@router.post("/projects/{project_id}/assemble/walking-commercial-30s")
def assemble_walking_commercial_30s(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Labeled offline 30s demo. Does not submit Fal, Kling, D-ID, or OpenAI."""
    _require_owner(user)
    try:
        return get_service(db).render_walking_commercial_30s(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


class ProviderCommercial30sIn(BaseModel):
    authorize_provider_submit: bool = False
    price_card: dict[str, Any] | None = None


@router.get("/projects/{project_id}/provider-commercial-30s")
def provider_commercial_30s_plan(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Non-billable 30s provider plan. Credentials are booleans and no job is submitted."""
    _require_owner(user)
    try:
        return get_service(db).plan_provider_commercial_30s(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/provider-commercial-30s/reserve")
def provider_commercial_30s_reserve(
    project_id: str,
    payload: ProviderCommercial30sIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Durable idempotent cost hold at or under the internal ceiling. No provider post."""
    _require_owner(user)
    try:
        return get_service(db).reserve_provider_commercial_30s(
            user.user_id,
            project_id,
            payload.price_card,
        )
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/provider-commercial-30s/assemble-offline")
def provider_commercial_30s_assemble_offline(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Assemble existing saved scenes only; no paid provider submission."""
    _require_owner(user)
    try:
        return get_service(db).assemble_provider_commercial_30s_offline(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/provider-commercial-30s/resume")
def provider_commercial_30s_resume(
    project_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Validate a saved reservation and download. Does not contact a provider."""
    _require_owner(user)
    try:
        return get_service(db).validate_provider_commercial_30s_resume(user.user_id, project_id)
    except CreativeStudioError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/provider-commercial-30s/submit")
def provider_commercial_30s_submit(
    project_id: str,
    payload: ProviderCommercial30sIn | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Provider motion plus lip-sync. Refuses unless this body explicitly authorizes submit."""
    _require_owner(user)
    body = payload or ProviderCommercial30sIn()
    try:
        return get_service(db).render_walking_commercial_30s(
            user.user_id,
            project_id,
            authorize_provider_submit=body.authorize_provider_submit is True,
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


# ---------------------------------------------------------------------------
# Professional voice / pronunciation / narration / timeline (owner tools)
# Paid synthesis and paid lipsync remain gated. LIVE Stripe stays blocked.
# ---------------------------------------------------------------------------


@router.get("/voice/catalog")
def voice_catalog(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.voice_engine import list_voices, provider_evaluation

    return {"voices": list_voices(include_gated=True), "evaluation": provider_evaluation()}


@router.get("/brand-pronunciation")
def brand_pronunciation_dictionary(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.brand_pronunciation import (
        approval_state,
        brand_dictionary,
        pronunciation_variants,
        recovered_settings,
    )

    return {
        "dictionary": brand_dictionary(),
        "variants": pronunciation_variants(),
        "approval": approval_state(),
        "recovered_settings": recovered_settings(),
    }


class PronunciationApproveIn(BaseModel):
    variant_id: str
    notes: str = ""
    audition_asset_ids: list[str] = Field(default_factory=list)


@router.post("/brand-pronunciation/approve")
def brand_pronunciation_approve(
    payload: PronunciationApproveIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.brand_pronunciation import approve_variant

    try:
        return approve_variant(
            payload.variant_id,
            approved_by=str(user.user_id),
            notes=payload.notes,
            audition_asset_ids=payload.audition_asset_ids,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class VoicePreviewIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    voice_catalog_id: str = "edge_jenny"
    speaking_rate: str = "+8%"
    pitch: str = "+0Hz"
    pronunciation_variant_id: str | None = None


@router.post("/voice/preview")
def voice_preview(
    payload: VoicePreviewIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Free edge-tts audition only. Paid providers refuse without LIVE approval."""
    _require_owner(user)
    from pathlib import Path

    from app.core.nova.creative_studio.voice_engine import synthesize_preview

    out_dir = Path("/tmp/nova_creative_voice_previews") / str(user.user_id)
    try:
        return synthesize_preview(
            text=payload.text,
            voice_catalog_id=payload.voice_catalog_id,
            speaking_rate=payload.speaking_rate,
            pitch=payload.pitch,
            pronunciation_variant_id=payload.pronunciation_variant_id,
            out_dir=out_dir,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class MasterNarrationIn(BaseModel):
    job_id: str = Field(..., min_length=1, max_length=80)
    display_script: str | None = None
    voice_catalog_id: str = "edge_jenny"
    speaking_rate: str = "+8%"
    pitch: str = "+0Hz"
    pronunciation_variant_id: str


@router.post("/narration/master")
def create_narration_master(
    payload: MasterNarrationIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from pathlib import Path

    from app.core.nova.creative_studio.master_narration import create_master_narration

    out_dir = Path("/tmp/nova_creative_master_narration") / str(user.user_id)
    try:
        return create_master_narration(
            job_id=payload.job_id,
            display_script=payload.display_script,
            voice_catalog_id=payload.voice_catalog_id,
            speaking_rate=payload.speaking_rate,
            pitch=payload.pitch,
            pronunciation_variant_id=payload.pronunciation_variant_id,
            out_dir=out_dir,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class NarrationApproveIn(BaseModel):
    notes: str = ""


@router.post("/narration/master/{job_id}/approve")
def approve_narration_master(
    job_id: str,
    payload: NarrationApproveIn | None = None,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.master_narration import approve_narration

    try:
        return approve_narration(job_id, notes=(payload.notes if payload else ""))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/lipsync/strategy")
def lipsync_strategy(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.lipsync_strategy import strategy_report

    return strategy_report()


@router.post("/timeline")
def create_av_timeline(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.av_timeline import create_timeline

    return create_timeline()


@router.get("/timeline/{timeline_id}")
def get_av_timeline(
    timeline_id: str,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.av_timeline import get_timeline

    data = get_timeline(timeline_id)
    if not data:
        raise HTTPException(status_code=404, detail="timeline not found")
    return data


@router.get("/timeline/{timeline_id}/scrub")
def scrub_av_timeline(
    timeline_id: str,
    t: float = Query(0.0),
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.av_timeline import scrub

    try:
        return scrub(timeline_id, t)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc



# ---------------------------------------------------------------------------
# Durable production pipeline + image / photo / video studio surfaces
# Paid providers remain gated. LIVE Stripe stays blocked.
# ---------------------------------------------------------------------------


class ProductionPipelineIn(BaseModel):
    display_script: str = Field(..., min_length=1, max_length=8000)
    voice_catalog_id: str = "edge_jenny"
    speaking_rate: str = "+8%"
    pronunciation_variant_id: str | None = None
    project_id: str | None = None
    job_id: str | None = None


@router.post("/production/jobs")
def create_production_pipeline_job(
    payload: ProductionPipelineIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from pathlib import Path

    from app.core.nova.creative_studio.production_pipeline import (
        create_production_job,
        run_through_audio_gate,
    )

    job = create_production_job(
        project_id=payload.project_id,
        display_script=payload.display_script,
        voice_catalog_id=payload.voice_catalog_id,
        speaking_rate=payload.speaking_rate,
        pronunciation_variant_id=payload.pronunciation_variant_id,
        job_id=payload.job_id,
    )
    out = Path("/tmp/nova_creative_pipeline") / str(user.user_id) / job["job_id"]
    return run_through_audio_gate(job["job_id"], out_dir=out)


@router.get("/production/jobs/{job_id}")
def get_production_pipeline_job(
    job_id: str,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.production_pipeline import get_production_job

    data = get_production_job(job_id)
    if not data:
        raise HTTPException(status_code=404, detail="production job not found")
    return data


@router.post("/production/jobs/{job_id}/resume")
def resume_production_pipeline_job(
    job_id: str,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from pathlib import Path

    from app.core.nova.creative_studio.production_pipeline import resume_production_job

    out = Path("/tmp/nova_creative_pipeline") / str(user.user_id) / job_id
    try:
        return resume_production_job(job_id, out_dir=out)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/providers/registry")
def providers_registry(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.provider_registry import registry_report

    return registry_report()


@router.get("/image-studio/status")
def image_studio_status_route(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.image_studio import studio_status

    return studio_status()


@router.get("/video-studio/status")
def video_studio_status_route(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.video_studio import video_studio_status

    return video_studio_status()


class PhotoRestoreIn(BaseModel):
    # Multipart preferred; JSON path used for server-local test assets only.
    source_path: str = Field(..., min_length=1, max_length=500)
    upscale: int = Field(default=2, ge=1, le=4)
    colorize_bw: bool = False
    optional_colorization_permission: bool = False


@router.post("/photo-restore/preservation")
def photo_restore_preservation(
    payload: PhotoRestoreIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Original Preservation Mode — local only, no generative face rebuild."""
    _require_owner(user)
    from pathlib import Path

    from app.core.nova.creative_studio.photo_restore import restore_photograph

    out = Path("/tmp/nova_creative_photo_restore") / str(user.user_id)
    try:
        return restore_photograph(
            payload.source_path,
            out_dir=out,
            upscale=payload.upscale,
            colorize_bw=payload.colorize_bw,
            customer_permission_flags={
                "optional_colorization": payload.optional_colorization_permission,
            },
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/projects/{project_id}/photo-restore/upload")
async def photo_restore_upload(
    project_id: str,
    file: UploadFile = File(...),
    upscale: int = Form(2),
    strength: float = Form(0.55),
    colorize_bw: bool = Form(False),
    optional_colorization_permission: bool = Form(False),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    from pathlib import Path

    from app.core.nova.creative_studio.photo_restore import restore_photograph

    # Ensure project exists for the owner
    get_service(db).get_project(user.user_id, project_id)
    raw = await file.read()
    if len(raw) > 12 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Photo exceeds 12 MB upload limit")
    dest_dir = Path("/tmp/nova_creative_photo_restore") / str(user.user_id) / project_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "photo.jpg").suffix.lower() or ".jpg"
    if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}:
        raise HTTPException(status_code=400, detail="Unsupported image type")
    src_path = dest_dir / f"upload{suffix}"
    src_path.write_bytes(raw)
    try:
        result = restore_photograph(
            src_path,
            out_dir=dest_dir / "out",
            upscale=max(1, min(4, int(upscale))),
            strength=max(0.0, min(1.0, float(strength))),
            colorize_bw=bool(colorize_bw),
            customer_permission_flags={
                "optional_colorization": bool(optional_colorization_permission),
            },
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    result["project_id"] = project_id
    return result


class LocalPosterIn(BaseModel):
    title: str = Field(default="Creative Studio", max_length=120)
    subtitle: str = Field(default="Professional images and video", max_length=200)


@router.post("/image-studio/local-poster")
def image_studio_local_poster(
    payload: LocalPosterIn | None = None,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from pathlib import Path

    from app.core.nova.creative_studio.image_studio import local_brand_poster

    body = payload or LocalPosterIn()
    out = Path("/tmp/nova_creative_image_studio") / str(user.user_id)
    return local_brand_poster(title=body.title, subtitle=body.subtitle, out_dir=out)


class SyncProofPrepareIn(BaseModel):
    pronunciation_variant_id: str = "am_ih_core"
    speaking_rate: str = "+8%"
    voice_catalog_id: str = "edge_jenny"


@router.post("/sync-proof/prepare")
def sync_proof_prepare(
    payload: SyncProofPrepareIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Prepare still + 8s sync proof packages. Never submits paid jobs."""
    _require_owner(user)
    from pathlib import Path

    from app.core.nova.creative_studio.sync_proof_package import prepare_sync_proof_packages

    out = Path("/tmp/nova_creative_sync_proof") / str(user.user_id)
    return prepare_sync_proof_packages(
        out_dir=out,
        pronunciation_variant_id=payload.pronunciation_variant_id,
        voice_catalog_id=payload.voice_catalog_id,
        speaking_rate=payload.speaking_rate,
    )


@router.get("/enterprise/bridge")
def enterprise_studio_bridge(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.production_acceptance import enterprise_dashboard_payload

    return enterprise_dashboard_payload()


@router.get("/image-studio/capabilities")
def image_studio_capabilities(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.image_studio import capability_matrix_for_ui

    return capability_matrix_for_ui()


@router.get("/lipsync/phoneme-evaluation")
def lipsync_phoneme_evaluation(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.phoneme_approx import lipsync_engine_evaluation

    return lipsync_engine_evaluation()


class OwnerPronunciationReferenceIn(BaseModel):
    term: str = Field(..., min_length=1, max_length=120)
    audio_path: str = Field(..., min_length=1, max_length=500)
    notes: str = ""


@router.post("/brand-pronunciation/owner-reference")
def brand_pronunciation_owner_reference(
    payload: OwnerPronunciationReferenceIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Register an owner-recorded pronunciation reference (path already stored server-side)."""
    _require_owner(user)
    from app.core.nova.creative_studio.brand_pronunciation import register_owner_pronunciation_reference

    try:
        return register_owner_pronunciation_reference(
            payload.term,
            audio_path=payload.audio_path,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/projects/{project_id}/brand-pronunciation/owner-reference/upload")
async def brand_pronunciation_owner_reference_upload(
    project_id: str,
    term: str = Form(...),
    notes: str = Form(""),
    file: UploadFile = File(...),
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    from pathlib import Path

    from app.core.nova.creative_studio.brand_pronunciation import register_owner_pronunciation_reference

    get_service(db).get_project(user.user_id, project_id)
    raw = await file.read()
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Reference audio exceeds 8 MB")
    dest = Path("/tmp/nova_creative_pronunciation_refs") / str(user.user_id) / project_id
    dest.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "ref.wav").suffix.lower() or ".wav"
    if suffix not in {".wav", ".mp3", ".m4a"}:
        raise HTTPException(status_code=400, detail="Unsupported audio type")
    path = dest / f"{term.replace(' ', '_')[:40]}{suffix}"
    path.write_bytes(raw)
    return register_owner_pronunciation_reference(term, audio_path=str(path), notes=notes)


@router.get("/voice/corrective-auditions/status")
def voice_corrective_auditions_status(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_owner(user)
    from app.core.nova.creative_studio.voice_audition_pack import PAID_VIDEO_BLOCKED, SIMPLIFIED_COMMERCIAL_SCRIPT
    from app.core.nova.creative_studio.brand_pronunciation import PREFERRED_VARIANT_ID, approval_state
    from app.core.nova.creative_studio.script_alignment import false_positive_root_cause

    return {
        "preferred_variant": PREFERRED_VARIANT_ID,
        "rejected_variant": "ah_mih_kor",
        "display_script": SIMPLIFIED_COMMERCIAL_SCRIPT,
        "paid_generation_block": PAID_VIDEO_BLOCKED,
        "approval": approval_state(),
        "false_positive_root_cause": false_positive_root_cause(),
        "automated_acceptance_forbidden": True,
    }


@router.get("/voice/grok/status")
def voice_grok_status(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Grok Voice integration status — never submits paid requests."""
    _require_owner(user)
    from app.core.nova.voice.studio_bridge import creative_studio_voice_integration_report

    return creative_studio_voice_integration_report()


@router.get("/presenter/engine-comparison")
def presenter_engine_comparison(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Zero-cost presenter engine comparison + proposed short speaking proof."""
    _require_owner(user)
    from app.core.nova.creative_studio.presenter_engine import engine_comparison_report

    return engine_comparison_report()


class FacialQcIn(BaseModel):
    video_path: str = Field(min_length=1, max_length=500)


@router.post("/presenter/facial-qc")
def presenter_facial_qc(
    payload: FacialQcIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Local facial/silence QC for a presenter clip. Never paid."""
    _require_owner(user)
    from pathlib import Path

    from app.core.nova.creative_studio.facial_qc import inspect_presenter_video

    path = Path(payload.video_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Video not found")
    # Restrict to creative evidence / media roots
    allowed = ("/evidence/creative_studio/", "/nova_creative", "/creative_media", "/tmp/")
    resolved = str(path.resolve())
    if not any(tok in resolved for tok in allowed):
        raise HTTPException(status_code=400, detail="Video path not in allowed media roots")
    return inspect_presenter_video(path)


class GrokTTSPrepareBody(BaseModel):
    text: str = Field(min_length=1, max_length=15000)
    voice_id: str = Field(default="eve", min_length=1, max_length=64)
    language: str = Field(default="en", min_length=2, max_length=16)
    speed: float = Field(default=1.08, ge=0.7, le=1.5)
    with_timestamps: bool = True


@router.post("/voice/grok/tts/prepare")
def voice_grok_tts_prepare(
    payload: GrokTTSPrepareBody,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Prepare a Grok TTS request + cost estimate without submitting."""
    _require_owner(user)
    from app.core.nova.voice.grok.tts import GrokTTSProvider, brand_replace_map_for_amicor

    return GrokTTSProvider().prepare_request(
        text=payload.text,
        voice_id=payload.voice_id,
        language=payload.language,
        speed=payload.speed,
        replace=brand_replace_map_for_amicor(),
        with_timestamps=payload.with_timestamps,
    )


@router.post("/voice/grok/realtime/ephemeral-secret")
def voice_grok_ephemeral_secret(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    """Mint a short-lived STS client secret when spend is authorized; else blocked."""
    _require_owner(user)
    from app.core.nova.voice.grok.realtime import GrokRealtimeSessionFactory

    result = GrokRealtimeSessionFactory().create_ephemeral_client_secret()
    # Never return the long-lived key; ephemeral secret only when authorized.
    return result
