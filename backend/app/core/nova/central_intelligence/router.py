"""HTTP API for Nova Central Intelligence Master Workspace (issue #542)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import (
    ROLE_ADMIN,
    ROLE_SUPER_ADMIN_SUPPORT,
    UserContext,
    get_current_user_context,
    require_any_role,
)
from app.core.nova.central_intelligence.flags import central_intelligence_enabled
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
