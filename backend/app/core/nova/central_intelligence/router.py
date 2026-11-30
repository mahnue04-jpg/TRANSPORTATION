"""HTTP API for Nova Central Intelligence Master Workspace (issue #542)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import (
    ROLE_ADMIN,
    ROLE_SUPER_ADMIN_SUPPORT,
    UserContext,
    get_current_user_context,
    require_any_role,
)
from app.core.nova.central_intelligence.flags import (
    OWNER_AUTHORIZATION_HEADER,
    OWNER_AUTHORIZATION_VALUE,
    central_intelligence_enabled,
    owner_authorization_header_required,
)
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
    owner_approved: bool = False


class AssistantIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


def require_ci_owner(
    user: UserContext = Depends(get_current_user_context),
    _role_gate=Depends(require_any_role(ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT)),
) -> UserContext:
    """Owner gate for Central Intelligence. Independent of Growth surface flag."""
    if not central_intelligence_enabled():
        raise HTTPException(status_code=404, detail="Central Intelligence is disabled")
    if user.role not in {ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT}:
        raise HTTPException(status_code=403, detail="Central Intelligence owner role required")
    if not user.user_id or not user.organization_id:
        raise HTTPException(status_code=403, detail="Central Intelligence tenant and owner required")
    return user


def require_explicit_owner_authorization(
    request: Request,
    x_amicor_ci_owner_authorization: str | None = Header(default=None, alias=OWNER_AUTHORIZATION_HEADER),
) -> None:
    """Mutating endpoints require explicit AMICOR owner authorization header."""
    if not owner_authorization_header_required():
        return
    value = (x_amicor_ci_owner_authorization or request.headers.get(OWNER_AUTHORIZATION_HEADER) or "").strip()
    if value != OWNER_AUTHORIZATION_VALUE:
        raise HTTPException(
            status_code=403,
            detail=(
                "Explicit AMICOR owner authorization required "
                f"via {OWNER_AUTHORIZATION_HEADER}: {OWNER_AUTHORIZATION_VALUE}"
            ),
        )


def _org(user: UserContext) -> str:
    return resolve_org(user, None)


@router.get("/status")
def ci_status(
    user: UserContext = Depends(require_ci_owner),
) -> dict[str, Any]:
    _ = user
    return {
        **coordination_status(),
        "enabled": True,
        "workspace": "/nova/central-intelligence",
        "dashboard_mode": "read_only",
        "charge": False,
        "live_email": False,
    }


@router.get("/workspace")
def ci_workspace(
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read-only tenant-scoped Master Workspace snapshot."""
    snapshot = CentralIntelligenceService(db).workspace_snapshot(
        _org(user),
        actor_user_id=user.user_id,
    )
    snapshot["dashboard_mode"] = "read_only"
    snapshot["request_tenant"] = user.organization_id
    return snapshot


@router.post("/fulfillment/connect")
def ci_connect_fulfillment(
    body: ConnectFulfillmentIn,
    request: Request,
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
    _owner_auth: None = Depends(require_explicit_owner_authorization),
) -> dict[str, Any]:
    """Authorized synthetic fulfillment mutation. Not part of the read-only dashboard."""
    _ = request
    if not body.owner_approved:
        raise HTTPException(status_code=403, detail="owner_approved must be true")
    return CentralIntelligenceService(db).connect_fulfillment(
        _org(user),
        prospect_id=body.prospect_id,
        actor_user_id=user.user_id,
        owner_approved=True,
    )


@router.post("/assistant")
def ci_assistant(
    body: AssistantIn,
    user: UserContext = Depends(require_ci_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Conversational guide over the read-only workspace snapshot. No paid model."""
    return CentralIntelligenceService(db).assistant_reply(
        _org(user),
        message=body.message,
        actor_user_id=user.user_id,
    )
