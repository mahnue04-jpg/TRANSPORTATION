"""HTTP API for AMICOR AI Creative Director V2. Feature-flagged, default OFF."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.auth import UserContext, get_current_user_context
from app.core.nova.router import require_nova_access
from app.core.nova.creative_studio.director import CreativeDirector, DirectorError, public_status, seed_beginner_demo
from app.core.nova.creative_studio.director_enterprise import build_director_enterprise_report
from app.core.nova.creative_studio.director_isolated import isolated_director
from app.core.nova.creative_studio.director_protect import IsolatedReviewError, ProtectedProjectError
from app.core.nova.creative_studio.flags import director_v2_enabled

router = APIRouter(
    prefix="/api/nova/creative/director/v2",
    tags=["nova-creative-director-v2"],
    dependencies=[Depends(require_nova_access)],
)


class SessionIn(BaseModel):
    prompt: str = Field(default="", max_length=2000)
    category: str | None = Field(default=None, max_length=80)
    mode: str = Field(default="guided", max_length=32)


class ModeIn(BaseModel):
    mode: str = Field(min_length=1, max_length=32)


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ActionIn(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)
    approval_id: str | None = Field(default=None, max_length=80)
    request_id: str | None = Field(default=None, max_length=80)


class ApproveIn(BaseModel):
    action: str = Field(min_length=1, max_length=80)
    plan_version: int
    effect: str = Field(default="local_preview", max_length=200)


def _raise(exc: DirectorError | IsolatedReviewError) -> None:
    raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message})


def _require_principal(user: UserContext) -> None:
    """Authenticated Nova identity. Tenant/user_id scoped. Not an owner-privilege bypass."""
    if not str(getattr(user, "user_id", "") or "").strip():
        raise HTTPException(status_code=401, detail="Authentication required")


def _require_enabled_flag() -> None:
    """Flag default OFF. Check before opening isolated SQLite so legacy disable stays FEATURE_DISABLED."""
    if not director_v2_enabled():
        raise HTTPException(
            status_code=409,
            detail={
                "code": "FEATURE_DISABLED",
                "message": "Creative Director V2 is disabled. Existing Studio behavior is unchanged.",
            },
        )


def _director() -> CreativeDirector:
    """Isolated review Director only. Never the shared Studio service or hosted DB session."""
    try:
        return isolated_director()
    except IsolatedReviewError as exc:
        _raise(exc)
        raise
    except ProtectedProjectError as exc:
        raise HTTPException(status_code=403, detail={"code": exc.code, "message": exc.message}) from exc


@router.get("/status")
def director_status(user: UserContext = Depends(get_current_user_context)) -> dict[str, Any]:
    _require_principal(user)
    return public_status()


@router.get("/categories")
def director_categories(user: UserContext = Depends(get_current_user_context)) -> dict[str, Any]:
    _require_principal(user)
    status = public_status()
    return {"categories": status["categories"], "enabled": status["enabled"]}


@router.get("/onboarding")
def director_onboarding(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_principal(user)
    _require_enabled_flag()
    try:
        demo = seed_beginner_demo(_director(), user.user_id)
    except IsolatedReviewError as exc:
        _raise(exc)
        raise
    except DirectorError as exc:
        _raise(exc)
        raise
    return {
        "demo": demo,
        "billing": False,
        "public_registration": False,
        "message": "Private no-billing beginner example using fictional Harbor Lamp Co assets.",
    }


@router.post("/sessions")
def create_director_session(
    payload: SessionIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_principal(user)
    _require_enabled_flag()
    try:
        return _director().create_session(
            user.user_id,
            prompt=payload.prompt,
            category=payload.category,
            mode=payload.mode,
            tenant_id=user.organization_id,
        )
    except IsolatedReviewError as exc:
        _raise(exc)
        raise
    except (DirectorError, ProtectedProjectError) as exc:
        if isinstance(exc, ProtectedProjectError):
            raise HTTPException(status_code=403, detail={"code": exc.code, "message": exc.message}) from exc
        _raise(exc)
        raise


@router.get("/sessions")
def list_director_sessions(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_principal(user)
    _require_enabled_flag()
    try:
        return {"sessions": _director().list_sessions(user.user_id)}
    except IsolatedReviewError as exc:
        _raise(exc)
        raise
    except DirectorError as exc:
        _raise(exc)
        raise


@router.get("/sessions/{session_id}")
def get_director_session(
    session_id: str,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_principal(user)
    _require_enabled_flag()
    try:
        return _director().get_session(user.user_id, session_id)
    except IsolatedReviewError as exc:
        _raise(exc)
        raise
    except DirectorError as exc:
        _raise(exc)
        raise


@router.post("/sessions/{session_id}/mode")
def set_director_mode(
    session_id: str,
    payload: ModeIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_principal(user)
    _require_enabled_flag()
    try:
        return _director().set_mode(user.user_id, session_id, payload.mode)
    except IsolatedReviewError as exc:
        _raise(exc)
        raise
    except DirectorError as exc:
        _raise(exc)
        raise


@router.post("/sessions/{session_id}/message")
def director_message(
    session_id: str,
    payload: MessageIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_principal(user)
    _require_enabled_flag()
    try:
        return _director().message(user.user_id, session_id, payload.text)
    except IsolatedReviewError as exc:
        _raise(exc)
        raise
    except (DirectorError, ProtectedProjectError) as exc:
        if isinstance(exc, ProtectedProjectError):
            raise HTTPException(status_code=403, detail={"code": exc.code, "message": exc.message}) from exc
        _raise(exc)
        raise


@router.post("/sessions/{session_id}/actions/{action}")
def director_action(
    session_id: str,
    action: str,
    payload: ActionIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_principal(user)
    _require_enabled_flag()
    try:
        return _director().apply_action(
            user.user_id,
            session_id,
            action,
            payload.payload,
            approval_id=payload.approval_id,
            request_id=payload.request_id,
        )
    except IsolatedReviewError as exc:
        _raise(exc)
        raise
    except (DirectorError, ProtectedProjectError) as exc:
        if isinstance(exc, ProtectedProjectError):
            raise HTTPException(status_code=403, detail={"code": exc.code, "message": exc.message}) from exc
        _raise(exc)
        raise


@router.get("/sessions/{session_id}/artifacts/{artifact_name}")
def download_director_artifact(
    session_id: str,
    artifact_name: str,
    user: UserContext = Depends(get_current_user_context),
) -> FileResponse:
    _require_principal(user)
    _require_enabled_flag()
    try:
        path = _director().artifact_file(user.user_id, session_id, artifact_name)
    except IsolatedReviewError as exc:
        _raise(exc)
        raise
    except DirectorError as exc:
        _raise(exc)
        raise
    media = {
        ".mp4": "video/mp4",
        ".wav": "audio/wav",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".zip": "application/zip",
        ".srt": "application/x-subrip",
        ".json": "application/json",
        ".txt": "text/plain",
    }.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=media, filename=path.name)


@router.post("/sessions/{session_id}/approve")
def director_approve(
    session_id: str,
    payload: ApproveIn,
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_principal(user)
    _require_enabled_flag()
    try:
        return _director().approve(
            user.user_id,
            session_id,
            action=payload.action,
            plan_version=payload.plan_version,
            effect=payload.effect,
        )
    except IsolatedReviewError as exc:
        _raise(exc)
        raise
    except DirectorError as exc:
        _raise(exc)
        raise


@router.get("/enterprise-report")
def director_enterprise_report(
    user: UserContext = Depends(get_current_user_context),
) -> dict[str, Any]:
    _require_principal(user)
    _require_enabled_flag()
    return build_director_enterprise_report(
        user.user_id,
        organization_id=user.organization_id,
        live_round_trip=False,
    )
