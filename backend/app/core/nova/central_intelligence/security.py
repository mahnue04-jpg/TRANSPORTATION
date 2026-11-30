"""Genuine server-side AMICOR executive owner authorization for Central Intelligence.

Identity proof requires authenticated JWT UserContext whose email matches the
persistent executive owner allowlist — not merely a generic admin/support role.
Durable approvals are purpose-bound; consumption is atomic via GaIdempotencyKey.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT, UserContext
from app.core.nova.central_intelligence.flags import central_intelligence_enabled
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineSettings, GaIdempotencyKey
from app.core.nova.growth_agent.service import GrowthAgentService, _id

OWNER_ROLES = frozenset({ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT})
APPROVAL_ACTION = "central_intelligence.owner_approval_granted"
APPROVAL_CONSUMED_ACTION = "central_intelligence.owner_approval_consumed"
DENIED_ACTION = "central_intelligence.authorization_denied"
APPROVAL_CONSUME_SCOPE = "ci_approval_consume"
OPS_FULFILL_SCOPE = "ci_ops_fulfill"
DEFAULT_EXECUTIVE_EMAILS = ("admin@amicor.local",)


def authorized_executive_emails() -> set[str]:
    """Persistent authorized AMICOR executive owner identities."""
    raw = (os.getenv("NOVA_CI_EXECUTIVE_OWNER_EMAILS") or ",".join(DEFAULT_EXECUTIVE_EMAILS)).strip()
    emails = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return emails or set(DEFAULT_EXECUTIVE_EMAILS)


def assert_ci_enabled() -> None:
    if not central_intelligence_enabled():
        raise HTTPException(status_code=404, detail="Central Intelligence is disabled")


def assert_executive_owner(user: UserContext) -> UserContext:
    """Server-side AMICOR executive owner gate.

    Requires JWT identity, privileged role, tenant, and email membership in the
    persistent executive owner allowlist. Generic admin/support roles alone fail.
    """
    assert_ci_enabled()
    role = (user.role or "").strip()
    if role not in OWNER_ROLES:
        raise HTTPException(status_code=403, detail="Central Intelligence executive owner role required")
    if not user.user_id or not user.organization_id:
        raise HTTPException(status_code=403, detail="Central Intelligence tenant and owner identity required")
    email = (user.email or "").strip().lower()
    if email not in authorized_executive_emails():
        raise HTTPException(
            status_code=403,
            detail=(
                "AMICOR executive owner identity required. "
                "Authenticated role alone is insufficient; email must match "
                "NOVA_CI_EXECUTIVE_OWNER_EMAILS."
            ),
        )
    return user


def tenant_matches(user: UserContext, organization_id: str) -> bool:
    return bool(user.organization_id) and user.organization_id == organization_id


def assert_same_tenant(user: UserContext, organization_id: str) -> None:
    if not tenant_matches(user, organization_id):
        raise HTTPException(status_code=403, detail="Cross-tenant Central Intelligence access denied")


def _has_table(db: Session, name: str) -> bool:
    try:
        return inspect(db.get_bind()).has_table(name)
    except Exception:
        return False


def _audit_available(db: Session) -> bool:
    return _has_table(db, "nova_ga_audit_events")


def _settings_available(db: Session) -> bool:
    return _has_table(db, "nova_ga_engine_settings")


def _idempotency_available(db: Session) -> bool:
    return _has_table(db, "nova_ga_idempotency_keys")


def assert_security_storage_ready(db: Session) -> None:
    """Mutations fail closed when required security storage is unavailable."""
    missing = []
    if not _audit_available(db):
        missing.append("nova_ga_audit_events")
    if not _settings_available(db):
        missing.append("nova_ga_engine_settings")
    if not _idempotency_available(db):
        missing.append("nova_ga_idempotency_keys")
    if missing:
        raise HTTPException(
            status_code=503,
            detail=f"Central Intelligence security storage unavailable: {', '.join(missing)}",
        )


def emergency_paused(db: Session, organization_id: str) -> bool:
    """Fail closed: missing settings storage is treated as paused."""
    if not _settings_available(db):
        return True
    row = (
        db.query(GaEngineSettings)
        .filter_by(organization_id=organization_id)
        .one_or_none()
    )
    return bool(row and row.emergency_paused)


def assert_not_paused(db: Session, organization_id: str) -> None:
    if not _settings_available(db):
        raise HTTPException(
            status_code=503,
            detail="Emergency control storage unavailable; mutations fail closed",
        )
    if emergency_paused(db, organization_id):
        raise HTTPException(status_code=423, detail="Emergency pause is active for this tenant")


def grant_owner_approval(
    db: Session,
    *,
    organization_id: str,
    actor: UserContext,
    prospect_id: str,
    purpose: str = "synthetic_fulfillment",
    summary: str | None = None,
) -> dict[str, Any]:
    """Create a durable purpose-bound owner approval bound to executive JWT identity."""
    assert_executive_owner(actor)
    assert_same_tenant(actor, organization_id)
    assert_security_storage_ready(db)
    assert_not_paused(db, organization_id)
    if not prospect_id or len(prospect_id) < 8:
        raise HTTPException(status_code=422, detail="prospect_id required")
    purpose_norm = (purpose or "synthetic_fulfillment").strip() or "synthetic_fulfillment"

    approval_id = f"ciapr-{uuid4().hex[:20]}"
    payload = {
        "approval_id": approval_id,
        "prospect_id": prospect_id,
        "purpose": purpose_norm,
        "owner_user_id": actor.user_id,
        "owner_email": actor.email,
        "owner_role": actor.role,
        "organization_id": organization_id,
        "status": "granted",
        "consumed": False,
        "client_flag_ignored": True,
        "fixed_header_not_identity": True,
        "executive_identity_verified": True,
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
        summary=summary or f"Executive owner approved {purpose_norm} for {prospect_id}",
        payload=payload,
    )
    db.commit()
    db.expire_all()
    return {
        "status": "granted",
        "approval_id": approval_id,
        "prospect_id": prospect_id,
        "purpose": purpose_norm,
        "organization_id": organization_id,
        "owner_user_id": actor.user_id,
        "owner_email": actor.email,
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
    # Prefer unredacted entity_type binding over payload strings that may have
    # been pattern-redacted (hex IDs can false-match phone regexes).
    entity_type = row.entity_type or ""
    if entity_type.startswith("ci_owner_approval:"):
        bound = entity_type.split(":", 1)[1].strip()
        if bound and "[REDACTED" not in bound:
            return bound
    prospect = data.get("prospect_id")
    if prospect and "[REDACTED" not in str(prospect):
        return str(prospect)
    summary = row.summary or ""
    marker = " for "
    if marker in summary:
        tail = summary.rsplit(marker, 1)[-1].strip()
        if tail and "[REDACTED" not in tail:
            return tail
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
    if _idempotency_available(db):
        for row in (
            db.query(GaIdempotencyKey)
            .filter_by(organization_id=organization_id, scope=APPROVAL_CONSUME_SCOPE)
            .limit(200)
            .all()
        ):
            consumed_ids.add(row.key)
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
    purpose: str = "synthetic_fulfillment",
) -> dict[str, Any] | None:
    purpose_norm = (purpose or "synthetic_fulfillment").strip() or "synthetic_fulfillment"
    for item in list_owner_approvals(db, organization_id, limit=80):
        if item.get("consumed"):
            continue
        if item.get("prospect_id") != prospect_id:
            continue
        if item.get("owner_user_id") != actor_user_id:
            continue
        if (item.get("purpose") or "synthetic_fulfillment") != purpose_norm:
            continue
        return item
    return None


def _claim_idempotency(
    db: Session,
    *,
    organization_id: str,
    scope: str,
    key: str,
    response: dict[str, Any],
) -> dict[str, Any]:
    """Atomically claim a unique idempotency key. Raises 409 on replay conflict."""
    assert_security_storage_ready(db)
    existing = (
        db.query(GaIdempotencyKey)
        .filter_by(organization_id=organization_id, scope=scope, key=key)
        .one_or_none()
    )
    if existing is not None:
        return {"claimed": False, "replay": True, "response": dict(existing.response_json or {})}
    try:
        with db.begin_nested():
            db.add(
                GaIdempotencyKey(
                    id=_id(),
                    organization_id=organization_id,
                    scope=scope,
                    key=key,
                    response_json=response,
                )
            )
            db.flush()
        return {"claimed": True, "replay": False, "response": response}
    except IntegrityError:
        existing = (
            db.query(GaIdempotencyKey)
            .filter_by(organization_id=organization_id, scope=scope, key=key)
            .one_or_none()
        )
        return {
            "claimed": False,
            "replay": True,
            "response": dict((existing.response_json if existing else {}) or {}),
        }


def consume_approval_atomic(
    db: Session,
    *,
    organization_id: str,
    approval: dict[str, Any],
    actor_user_id: str,
    purpose: str,
    result_status: str = "reserved",
) -> dict[str, Any]:
    """Purpose-bound, replay-resistant, concurrency-safe approval consumption."""
    assert_security_storage_ready(db)
    approval_id = str(approval.get("approval_id") or "")
    if not approval_id:
        raise HTTPException(status_code=403, detail="Approval identifier missing")
    purpose_norm = (purpose or "synthetic_fulfillment").strip() or "synthetic_fulfillment"
    if (approval.get("purpose") or "synthetic_fulfillment") != purpose_norm:
        raise HTTPException(status_code=403, detail="Approval purpose mismatch")

    claim = _claim_idempotency(
        db,
        organization_id=organization_id,
        scope=APPROVAL_CONSUME_SCOPE,
        key=approval_id,
        response={
            "approval_id": approval_id,
            "prospect_id": approval.get("prospect_id"),
            "purpose": purpose_norm,
            "consumed_by": actor_user_id,
            "result_status": result_status,
        },
    )
    if claim["replay"]:
        raise HTTPException(
            status_code=409,
            detail="Approval already consumed (replay or concurrent use blocked)",
        )

    GrowthAgentService(db).audit(
        organization_id,
        action=APPROVAL_CONSUMED_ACTION,
        entity_type=f"ci_owner_approval:{approval.get('prospect_id')}",
        entity_id=approval_id,
        actor_user_id=actor_user_id,
        summary=f"Consumed owner approval ({result_status})",
        payload={
            "approval_id": approval_id,
            "prospect_id": approval.get("prospect_id"),
            "purpose": purpose_norm,
            "result_status": result_status,
            "consumed": True,
            "atomic": True,
            "charge": False,
        },
    )
    db.commit()
    return {"status": "consumed", "approval_id": approval_id, "purpose": purpose_norm, "atomic": True}


def claim_ops_fulfillment_lock(
    db: Session,
    *,
    organization_id: str,
    opportunity_id: str,
    prospect_id: str,
) -> dict[str, Any]:
    """Concurrency-safe lock preventing duplicate Ops task creation for one opportunity."""
    claim = _claim_idempotency(
        db,
        organization_id=organization_id,
        scope=OPS_FULFILL_SCOPE,
        key=opportunity_id,
        response={"opportunity_id": opportunity_id, "prospect_id": prospect_id, "status": "creating"},
    )
    if claim["replay"]:
        return {"acquired": False, "opportunity_id": opportunity_id, "existing": claim["response"]}
    db.commit()
    return {"acquired": True, "opportunity_id": opportunity_id}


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
    purpose: str = "synthetic_fulfillment",
    client_owner_approved: bool | None = None,
) -> dict[str, Any]:
    """Authorize and atomically consume a durable executive approval.

    ``client_owner_approved`` is ignored as identity proof.
    """
    _ = client_owner_approved
    assert_executive_owner(user)
    assert_same_tenant(user, organization_id)
    assert_security_storage_ready(db)
    assert_not_paused(db, organization_id)
    purpose_norm = (purpose or "synthetic_fulfillment").strip() or "synthetic_fulfillment"
    approval = find_valid_approval(
        db,
        organization_id=organization_id,
        prospect_id=prospect_id,
        actor_user_id=user.user_id,
        purpose=purpose_norm,
    )
    if approval is None:
        record_denial(
            db,
            organization_id=organization_id,
            actor_user_id=user.user_id,
            reason="durable_owner_approval_required",
            detail={"prospect_id": prospect_id, "purpose": purpose_norm},
        )
        db.commit()
        raise HTTPException(
            status_code=403,
            detail=(
                "Durable AMICOR executive owner approval required. "
                "Create an approval via POST /api/nova/central-intelligence/approvals "
                "while authenticated as the authorized executive owner. "
                "Client flags are not identity proof."
            ),
        )
    consume_approval_atomic(
        db,
        organization_id=organization_id,
        approval=approval,
        actor_user_id=user.user_id,
        purpose=purpose_norm,
        result_status="authorized_for_fulfillment",
    )
    return approval


# Backward-compatible alias used by older call sites/tests.
def consume_approval(
    db: Session,
    *,
    organization_id: str,
    approval: dict[str, Any],
    actor_user_id: str,
    result_status: str,
) -> None:
    consume_approval_atomic(
        db,
        organization_id=organization_id,
        approval=approval,
        actor_user_id=actor_user_id,
        purpose=str(approval.get("purpose") or "synthetic_fulfillment"),
        result_status=result_status,
    )


def security_snapshot(db: Session, organization_id: str, *, actor_user_id: str | None) -> dict[str, Any]:
    storage = {
        "audit": _audit_available(db),
        "settings": _settings_available(db),
        "idempotency": _idempotency_available(db),
    }
    return {
        "emergency_paused": emergency_paused(db, organization_id),
        "fail_closed_when_security_storage_unavailable": True,
        "security_storage": storage,
        "live_email": False,
        "real_email_send": False,
        "real_stripe_charges": False,
        "tenant_isolation": True,
        "dashboard_read_only": True,
        "identity_proof": "persistent_executive_owner_email_plus_jwt_role_and_organization",
        "executive_owner_emails_configured": sorted(authorized_executive_emails()),
        "client_approval_flag_trusted": False,
        "fixed_authorization_header_trusted": False,
        "durable_approvals": True,
        "approval_consumption": "atomic_purpose_bound_replay_resistant",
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
