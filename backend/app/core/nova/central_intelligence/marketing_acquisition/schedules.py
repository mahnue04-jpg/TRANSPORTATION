"""Durable marketing sync windows — browser-independent, publish-gated."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.marketing_acquisition.buyer_leads import (
    persist_buyer_leads_from_research,
)
from app.core.nova.central_intelligence.marketing_acquisition.connectors import audit_all_connectors
from app.core.nova.central_intelligence.opportunity_research import opportunity_research_history
from app.core.nova.growth_agent.models import GaEngineRun, GaEngineSettings

_LEASE = timedelta(minutes=15)


def _zone() -> ZoneInfo:
    try:
        return ZoneInfo("America/Chicago")
    except Exception:
        return ZoneInfo("UTC")


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def marketing_sync_window_key(moment: datetime | None = None) -> str:
    """Two-hour buckets aligned with Growth correspondence windows."""
    local = _aware(moment or datetime.now(timezone.utc)).astimezone(_zone())
    hour = local.hour - (local.hour % 2)
    return f"mkt-sync:{local.date().isoformat()}T{hour:02d}"


def next_marketing_window_label(moment: datetime | None = None) -> str:
    local = _aware(moment or datetime.now(timezone.utc)).astimezone(_zone())
    hour = local.hour - (local.hour % 2)
    nxt = local.replace(minute=0, second=0, microsecond=0)
    if local.hour % 2 == 0 and local.minute == 0 and local.second == 0:
        return f"Marketing sync window {nxt.date().isoformat()}T{hour:02d} (America/Chicago)"
    add = 2 - (local.hour % 2)
    nxt = nxt + timedelta(hours=add)
    return f"Marketing sync window {nxt.date().isoformat()}T{nxt.hour:02d} (America/Chicago)"


def _claim_window(db: Session, organization_id: str, window_key: str, moment: datetime) -> tuple[GaEngineRun | None, str]:
    settings = db.query(GaEngineSettings).filter_by(organization_id=organization_id).one_or_none()
    if settings and settings.emergency_paused:
        return None, "paused"
    run = db.query(GaEngineRun).filter_by(organization_id=organization_id, window_key=window_key).one_or_none()
    if run is None:
        run = GaEngineRun(
            id=str(uuid4()),
            organization_id=organization_id,
            window_key=window_key,
            status="running",
            attempt_number=1,
            max_attempts=3,
            result_json={},
            error_code="",
        )
        db.add(run)
        db.commit()
        return run, "execute"
    if run.status == "completed" and run.result_json:
        return run, "replay"
    if run.status == "running":
        updated = run.updated_at or run.created_at
        if updated is not None and _aware(updated) > moment - _LEASE:
            return run, "busy"
    if int(run.attempt_number or 0) >= int(run.max_attempts or 3) and run.status in {"failed", "exhausted", "running"}:
        return run, "exhausted"
    run.status = "running"
    run.attempt_number = int(run.attempt_number or 0) + 1
    run.error_code = ""
    db.commit()
    return run, "execute"


def run_marketing_sync_tick(
    db: Session,
    organization_id: str,
    *,
    actor_user_id: str | None = "ci-marketing-background",
) -> dict[str, Any]:
    """Live connector retrieval tick. Never publishes, sends mail, or charges."""
    moment = datetime.now(timezone.utc)
    window_key = marketing_sync_window_key(moment)
    run, action = _claim_window(db, organization_id, window_key, moment)
    if action == "paused":
        return {
            "status": "paused",
            "window_key": window_key,
            "browser_required": False,
            "publish": False,
            "live_email": False,
            "charge": False,
        }
    if action == "busy":
        return {
            "status": "busy",
            "window_key": window_key,
            "duplicate_prevention": True,
            "browser_required": False,
            "publish": False,
            "live_email": False,
            "charge": False,
        }
    if action == "exhausted":
        return {
            "status": "exhausted",
            "window_key": window_key,
            "browser_required": False,
            "publish": False,
            "live_email": False,
            "charge": False,
        }
    if action == "replay" and run is not None:
        payload = dict(run.result_json or {})
        payload["status"] = "replay"
        payload["duplicate"] = True
        payload["window_key"] = window_key
        return payload

    audit = audit_all_connectors(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        attempt_live=True,
    )
    research = opportunity_research_history(db, organization_id, page=1, page_size=40)
    buyer = persist_buyer_leads_from_research(db, organization_id, research)

    successful = []
    failed = []
    for row in (audit.get("social") or []) + (audit.get("google") or []):
        entry = {
            "platform": row.get("platform"),
            "status": row.get("status"),
            "last_successful_sync_utc": row.get("last_successful_sync_utc"),
        }
        if row.get("operational") is True:
            successful.append(entry)
        elif row.get("status") != "permitted_public_research_via_existing_discovery":
            failed.append({**entry, "failure": row.get("failure")})

    metricool = audit.get("metricool") or {}
    result = {
        "status": "completed",
        "window_key": window_key,
        "organization_id": organization_id,
        "actor_user_id": actor_user_id,
        "generated_at_utc": moment.isoformat(),
        "connector_audit": {
            "audited_count": audit.get("audited_count"),
            "connected_count": audit.get("connected_count"),
            "metricool_integrated": bool(audit.get("metricool_integrated")),
            "external_publishing_enabled": False,
        },
        "retrievals": {
            "successful": successful,
            "failed": failed,
            "successful_count": len(successful),
            "failed_count": len(failed),
            "unconfigured_not_marked_operational": True,
        },
        "metricool": {
            "operational": bool(metricool.get("operational")),
            "status": metricool.get("status"),
            "brands_count": len(metricool.get("brands") or []),
            "networks": metricool.get("connected_networks") or [],
            "analytics_available": bool(metricool.get("analytics")),
            "last_successful_sync_utc": metricool.get("last_successful_sync_utc"),
            "failure": metricool.get("failure"),
        },
        "buyer_leads": buyer,
        "authorization_requirements": audit.get("owner_actions") or [],
        "owner_authorization_workflow": audit.get("owner_authorization_workflow"),
        "rate_limit": {
            "provider_aware": True,
            "max_attempts": 3,
            "lease_minutes": int(_LEASE.total_seconds() // 60),
        },
        "missed_window_recovery": "retry_up_to_max_attempts_on_next_tick",
        "duplicate_prevention": True,
        "persistent_execution_log": True,
        "browser_required": False,
        "publish": False,
        "authorized_scheduled_publishing": False,
        "live_email": False,
        "charge": False,
        "auto_submit": False,
        "next_scheduled_operation": next_marketing_window_label(moment),
        "last_synchronization_utc": moment.isoformat(),
        "failures": [
            row for row in (audit.get("missing_or_incomplete") or []) if row.get("status") in {"absent", "unconfigured", "auth_or_api_failed", "auth_failed", "api_failed"}
        ][:15],
        "required_owner_actions": audit.get("owner_actions") or [],
    }
    if run is not None:
        run.status = "completed"
        run.result_json = result
        run.error_code = ""
        db.commit()
    return result
