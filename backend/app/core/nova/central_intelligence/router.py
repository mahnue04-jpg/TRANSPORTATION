"""HTTP API for Nova Central Intelligence Master Workspace (issue #542)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import (
    ROLE_ADMIN,
    ROLE_SUPER_ADMIN_SUPPORT,
    UserContext,
    get_current_user_context,
    require_any_role,
)
from app.core.nova.central_intelligence.contract_execution import (
    contract_execution_snapshot,
    get_artifact_path,
    list_artifacts,
    run_demonstration,
)
from app.core.nova.central_intelligence.flags import central_intelligence_enabled
from app.core.nova.central_intelligence.marketing_acquisition.serialize import json_safe_marketing_payload
from app.core.nova.central_intelligence.security import assert_executive_owner
from app.core.nova.central_intelligence.service import CentralIntelligenceService
from app.core.nova.growth_agent.engine_central_intelligence import coordination_status
from app.core.nova.growth_agent.tenant import resolve_org
from app.db.session import get_db

router = APIRouter(
    prefix="/api/nova/central-intelligence",
    tags=["nova-central-intelligence"],
)


class ConnectFulfillmentIn(BaseModel):
    prospect_id: str = Field(min_length=8, max_length=64)
    # Deprecated client hint — never treated as identity proof.
    owner_approved: bool = False


class OwnerApprovalIn(BaseModel):
    prospect_id: str = Field(min_length=8, max_length=64)
    purpose: str = Field(default="synthetic_fulfillment", max_length=80)


class AssistantIn(BaseModel):
    # Empty message is the authenticated welcome prompt for Conversational Nova.
    message: str = Field(default="", max_length=2000)


def require_ci_owner(
    user: UserContext = Depends(get_current_user_context),
    _role_gate=Depends(require_any_role(ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT)),
) -> UserContext:
    """Server-side executive owner gate. JWT identity only."""
    return assert_executive_owner(user)


def _org(user: UserContext) -> str:
    return resolve_org(user, None)


@router.get("/status")
def ci_status(
    user: UserContext = Depends(require_ci_owner),
) -> dict[str, Any]:
    _ = user
    return {
        **coordination_status(),
        "enabled": central_intelligence_enabled(),
        "workspace": "/nova/central-intelligence",
        "dashboard_mode": "read_only",
        "identity_proof": "server_side_jwt_owner_role_and_organization",
        "client_approval_flag_trusted": False,
        "fixed_authorization_header_trusted": False,
        "charge": False,
        "live_email": False,
    }


@router.get("/workspace")
def ci_workspace(
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
    research_status: str | None = None,
    research_search: str | None = None,
    research_sort: str = "qualified_first",
    research_page: int = 1,
    research_page_size: int = 20,
) -> dict[str, Any]:
    """Read-only tenant-scoped Master Workspace snapshot."""
    snapshot = CentralIntelligenceService(db).workspace_snapshot(
        _org(user),
        actor_user_id=user.user_id,
        research_status=research_status,
        research_search=research_search,
        research_sort=research_sort,
        research_page=research_page,
        research_page_size=research_page_size,
    )
    snapshot["dashboard_mode"] = "read_only"
    snapshot["request_tenant"] = user.organization_id
    return snapshot


@router.post("/approvals")
def ci_grant_approval(
    body: OwnerApprovalIn,
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a durable executive owner approval bound to JWT identity + tenant."""
    return CentralIntelligenceService(db).grant_approval(
        _org(user),
        actor=user,
        prospect_id=body.prospect_id,
        purpose=body.purpose,
    )


@router.post("/fulfillment/connect")
def ci_connect_fulfillment(
    body: ConnectFulfillmentIn,
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Authorized synthetic fulfillment mutation.

    Requires authenticated executive owner JWT and a durable approval record.
    The client ``owner_approved`` flag is ignored as identity proof.
    """
    _ = body.owner_approved
    return CentralIntelligenceService(db).connect_fulfillment(
        _org(user),
        prospect_id=body.prospect_id,
        actor=user,
        client_owner_approved=body.owner_approved,
    )


@router.post("/assistant")
def ci_assistant(
    body: AssistantIn,
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Master Intelligence assistant over the read-only workspace snapshot."""
    return CentralIntelligenceService(db).assistant_reply(
        _org(user),
        message=body.message,
        actor_user_id=user.user_id,
    )


@router.get("/contract-execution")
def ci_contract_execution(
    user: UserContext = Depends(require_ci_owner),
) -> dict[str, Any]:
    """Contract preparation/demonstration status. No live tender submission."""
    _ = user
    return contract_execution_snapshot(ensure=True)


@router.get("/marketing-acquisition")
def ci_marketing_acquisition(
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Marketing connector audit and acquisition intelligence. No publish/send/charge."""
    org = _org(user)
    try:
        payload = CentralIntelligenceService(db).marketing_acquisition_for_org(
            org,
            actor_user_id=user.user_id,
        )
    except Exception as exc:  # noqa: BLE001 - convert to explicit API failure
        raise HTTPException(status_code=500, detail=f"marketing_acquisition_failed:{type(exc).__name__}") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=500, detail="marketing_acquisition_invalid_payload")
    # Defensive copy + safety pins; never echo secrets.
    safe = json_safe_marketing_payload(payload)
    safe["live_email"] = False
    safe["charge"] = False
    safe["auto_submit"] = False
    safe["external_publishing_enabled"] = False
    safe["request_tenant"] = user.organization_id
    return safe


@router.post("/marketing-acquisition/sync")
def ci_marketing_sync(
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-triggered marketing sync tick. Read-only retrieval; no publish/send/charge."""
    from app.core.nova.central_intelligence.marketing_acquisition import run_marketing_sync_tick

    org = _org(user)
    result = run_marketing_sync_tick(db, org, actor_user_id=user.user_id)
    result["live_email"] = False
    result["charge"] = False
    result["publish"] = False
    result["auto_submit"] = False
    return result


class GoogleOAuthStartIn(BaseModel):
    connectors: list[str] = Field(
        default_factory=lambda: ["gmail", "drive", "calendar", "ga4", "search_console"]
    )


@router.post("/google-oauth/start")
def ci_google_oauth_start(
    body: GoogleOAuthStartIn,
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Begin read-only Google OAuth for the executive organization."""
    from app.core.nova.central_intelligence.marketing_acquisition.google_oauth import (
        start_google_oauth,
    )

    return start_google_oauth(
        db,
        organization_id=_org(user),
        user_id=user.user_id,
        connectors=list(body.connectors or []),
    )


@router.get("/google-oauth/status")
def ci_google_oauth_status(
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Connection status without exposing tokens."""
    from app.core.nova.central_intelligence.marketing_acquisition.google_oauth import (
        google_oauth_status,
        owner_oauth_controls_payload,
    )

    org = _org(user)
    status = google_oauth_status(db, organization_id=org, user_id=user.user_id)
    controls = owner_oauth_controls_payload(db, organization_id=org, user_id=user.user_id)
    return {
        **status,
        "controls": {
            "authorized_redirect_uri": controls.get("authorized_redirect_uri"),
            "start_endpoint": controls.get("start_endpoint"),
            "disconnect_endpoint": controls.get("disconnect_endpoint"),
            "publishing": controls.get("publishing"),
            "security": controls.get("security"),
        },
        "live_email": False,
        "charge": False,
        "maps_enabled": False,
    }


@router.post("/google-oauth/disconnect")
def ci_google_oauth_disconnect(
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Revoke and clear org-bound Google OAuth tokens for this owner."""
    from app.core.nova.central_intelligence.marketing_acquisition.google_oauth import (
        revoke_google_oauth,
    )

    return revoke_google_oauth(db, organization_id=_org(user), user_id=user.user_id)


@router.post("/contract-execution/demonstrations/{demo_id}/run")
def ci_run_contract_demo(
    demo_id: str,
    user: UserContext = Depends(require_ci_owner),
) -> dict[str, Any]:
    """Regenerate a demonstration package with genuine artifacts (local only)."""
    _ = user
    try:
        result = run_demonstration(demo_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    result["artifacts"] = list_artifacts(demo_id)
    result["live_tender_submission"] = False
    result["contract_acceptance"] = False
    result["charge"] = False
    result["live_email"] = False
    return result


@router.get("/contract-execution/artifacts/{demo_id}/{filename}")
def ci_download_contract_artifact(
    demo_id: str,
    filename: str,
    user: UserContext = Depends(require_ci_owner),
) -> FileResponse:
    """Download a demonstration artifact. Not a live customer delivery."""
    _ = user
    try:
        path = get_artifact_path(demo_id, filename)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, filename=path.name)
