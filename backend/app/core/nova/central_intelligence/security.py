"""Genuine server-side executive owner authorization for Central Intelligence.

Identity proof comes from authenticated JWT UserContext (role + tenant).
Client-supplied flags and fixed authorization headers are never treated as
proof of owner identity. Durable approvals live in GaAuditEvent storage.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.auth import ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT, UserContext
from app.core.nova.central_intelligence.flags import central_intelligence_enabled
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineSettings
from app.core.nova.growth_agent.service import GrowthAgentService, _id

OWNER_ROLES = frozenset({ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT})
APPROVAL_ACTION = "central_intelligence.owner_approval_granted"
APPROVAL_CONSUMED_ACTION = "central_intelligence.owner_approval_consumed"
DENIED_ACTION = "central_intelligence.authorization_denied"


def assert_ci_enabled() -> None:
    if not central_intelligence_enabled():
        raise HTTPException(status_code=404, detail="Central Intelligence is disabled")


def assert_executive_owner(user: UserContext) -> UserContext:
    """Server-side executive owner gate. JWT identity only — no client headers."""
    assert_ci_enabled()
    role = (user.role or "").strip()
    if role not in OWNER_ROLES:
        raise HTTPException(status_code=403, detail="Central Intelligence executive owner role required")
    if not user.user_id or not user.organization_id:
        raise HTTPException(status_code=403, detail="Central Intelligence tenant and owner identity required")
    return user


def tenant_matches(user: UserContext, organization_id: str) -> bool:
    return bool(user.organization_id) and user.organization_id == organization_id


def assert_same_tenant(user: UserContext, organization_id: str) -> None:
    if not tenant_matches(user, organization_id):
        raise HTTPException(status_code=403, detail="Cross-tenant Central Intelligence access denied")


def emergency_paused(db: Session, organization_id: str) -> bool:
    if not inspect(db.get_bind()).has_table("nova_ga_engine_settings"):
        return False
    row = (
        db.query(GaEngineSettings)
        .filter_by(organization_id=organization_id)
        .one_or_none()
    )
    return bool(row and row.emergency_paused)


def assert_not_paused(db: Session, organization_id: str) -> None:
    if emergency_paused(db, organization_id):
        raise HTTPException(status_code=423, detail="Emergency pause is active for this tenant")


def _audit_available(db: Session) -> bool:
    return inspect(db.get_bind()).has_table("nova_ga_audit_events")


def grant_owner_approval(
    db: Session,
    *,
    organization_id: str,
    actor: UserContext,
    prospect_id: str,
    purpose: str = "synthetic_fulfillment",
    summary: str | None = None,
) -> dict[str, Any]:
    """Create a durable owner approval bound to JWT actor + tenant + prospect."""
    assert_executive_owner(actor)
    assert_same_tenant(actor, organization_id)
    assert_not_paused(db, organization_id)
    if not _audit_available(db):
        raise HTTPException(status_code=503, detail="Approval storage unavailable")
    if not prospect_id or len(prospect_id) < 8:
        raise HTTPException(status_code=422, detail="prospect_id required")

    approval_id = f"ciapr-{uuid4().hex[:20]}"
    payload = {
        "approval_id": approval_id,
        "prospect_id": prospect_id,
        "purpose": purpose,
        "owner_user_id": actor.user_id,
        "owner_email": actor.email,
        "owner_role": actor.role,
        "organization_id": organization_id,
        "status": "granted",
        "consumed": False,
        "client_flag_ignored": True,
        "fixed_header_not_identity": True,
        "charge": False,
        "live_email": False,
        "is_synthetic": True,
        "granted_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    GrowthAgentService(db).audit(
        organization_id,
        action=APPROVAL_ACTION,
        entity_type=f"ci_owner_approval:{prospect_id}",
        entity_id=approval_id,
        actor_user_id=actor.user_id,
        summary=summary or f"Executive owner approved synthetic fulfillment for {prospect_id}",
        payload=payload,
    )
    db.commit()
    db.expire_all()
    return {
        "status": "granted",
        "approval_id": approval_id,
        "prospect_id": prospect_id,
        "organization_id": organization_id,
        "owner_user_id": actor.user_id,
        "durable": True,
        "charge": False,
        "live_email": False,
    }


def _payload(row: GaAuditEvent) -> dict[str, Any]:
    data = getattr(row, "payload_redacted_json", None)
    if not isinstance(data, dict):
        data = getattr(row, "payload_json", None)
    return dict(data or {}) if isinstance(data, dict) else {}


def _prospect_from_row(row: GaAuditEvent, data: dict[str, Any]) -> str | None:
    if data.get("prospect_id"):
        return str(data["prospect_id"])
    entity_type = row.entity_type or ""
    if entity_type.startswith("ci_owner_approval:"):
        return entity_type.split(":", 1)[1]
    summary = row.summary or ""
    marker = " for "
    if marker in summary:
        return summary.rsplit(marker, 1)[-1].strip() or None
    return None


def list_owner_approvals(db: Session, organization_id: str, *, limit: int = 40) -> list[dict[str, Any]]:
    if not _audit_available(db):
        return []
    rows = (
        db.query(GaAuditEvent)
        .filter_by(organization_id=organization_id, action=APPROVAL_ACTION)
        .order_by(GaAuditEvent.created_at.desc())
        .limit(limit)
        .all()
    )
    consumed_ids = {
        (_payload(row).get("approval_id") or row.entity_id)
        for row in db.query(GaAuditEvent)
        .filter_by(organization_id=organization_id, action=APPROVAL_CONSUMED_ACTION)
        .limit(200)
        .all()
    }
    out: list[dict[str, Any]] = []
    for row in rows:
        data = _payload(row)
        approval_id = data.get("approval_id") or row.entity_id
        out.append(
            {
                "approval_id": approval_id,
                "prospect_id": _prospect_from_row(row, data),
                "purpose": data.get("purpose") or "synthetic_fulfillment",
                "owner_user_id": data.get("owner_user_id") or row.actor_user_id,
                "status": "consumed" if approval_id in consumed_ids else "granted",
                "consumed": approval_id in consumed_ids,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "summary": row.summary,
            }
        )
    return out


def find_valid_approval(
    db: Session,
    *,
    organization_id: str,
    prospect_id: str,
    actor_user_id: str,
) -> dict[str, Any] | None:
    for item in list_owner_approvals(db, organization_id, limit=80):
        if item.get("consumed"):
            continue
        if item.get("prospect_id") != prospect_id:
            continue
        if item.get("owner_user_id") != actor_user_id:
            continue
        return item
    return None


def consume_approval(
    db: Session,
    *,
    organization_id: str,
    approval: dict[str, Any],
    actor_user_id: str,
    result_status: str,
) -> None:
    if not _audit_available(db):
        return
    GrowthAgentService(db).audit(
        organization_id,
        action=APPROVAL_CONSUMED_ACTION,
        entity_type="ci_owner_approval",
        entity_id=str(approval.get("approval_id") or _id()),
        actor_user_id=actor_user_id,
        summary=f"Consumed owner approval ({result_status})",
        payload={
            "approval_id": approval.get("approval_id"),
            "prospect_id": approval.get("prospect_id"),
            "result_status": result_status,
            "consumed": True,
            "charge": False,
        },
    )


def record_denial(
    db: Session,
    *,
    organization_id: str,
    actor_user_id: str | None,
    reason: str,
    detail: dict[str, Any] | None = None,
) -> None:
    if not _audit_available(db):
        return
    GrowthAgentService(db).audit(
        organization_id,
        action=DENIED_ACTION,
        entity_type="ci_security",
        entity_id=_id(),
        actor_user_id=actor_user_id,
        summary=reason,
        payload={"reason": reason, "charge": False, **(detail or {})},
    )


def authorize_mutation(
    db: Session,
    *,
    user: UserContext,
    organization_id: str,
    prospect_id: str,
    client_owner_approved: bool | None = None,
) -> dict[str, Any]:
    """Authorize a mutating CI action using JWT owner + durable approval only.

    ``client_owner_approved`` is ignored as identity proof.
    """
    _ = client_owner_approved  # never trusted
    assert_executive_owner(user)
    assert_same_tenant(user, organization_id)
    assert_not_paused(db, organization_id)
    approval = find_valid_approval(
        db,
        organization_id=organization_id,
        prospect_id=prospect_id,
        actor_user_id=user.user_id,
    )
    if approval is None:
        record_denial(
            db,
            organization_id=organization_id,
            actor_user_id=user.user_id,
            reason="durable_owner_approval_required",
            detail={"prospect_id": prospect_id},
        )
        db.commit()
        raise HTTPException(
            status_code=403,
            detail=(
                "Durable executive owner approval required. "
                "Create an approval via POST /api/nova/central-intelligence/approvals "
                "while authenticated as the AMICOR owner. Client flags are not identity proof."
            ),
        )
    return approval


def security_snapshot(db: Session, organization_id: str, *, actor_user_id: str | None) -> dict[str, Any]:
    return {
        "emergency_paused": emergency_paused(db, organization_id),
        "live_email": False,
        "real_email_send": False,
        "real_stripe_charges": False,
        "tenant_isolation": True,
        "dashboard_read_only": True,
        "identity_proof": "server_side_jwt_owner_role_and_organization",
        "client_approval_flag_trusted": False,
        "fixed_authorization_header_trusted": False,
        "durable_approvals": True,
        "owner_roles": sorted(OWNER_ROLES),
        "actor_user_id_present": bool(actor_user_id),
        "pending_or_granted_approvals": list_owner_approvals(db, organization_id, limit=20),
        "blocked_actions_without_approval": [
            "communications",
            "payments",
            "contracts",
            "purchases",
            "external_actions",
            "fulfillment_connect",
        ],
    }
