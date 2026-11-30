"""Reply monitoring and mock-email follow-up. Live send and charges stay off."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.core.nova.growth_agent.models import GaEngineOutreach, GaEngineProspect


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or "America/Chicago")
    except Exception:
        return ZoneInfo("America/Chicago")


def collect_replies(engine, org_id: str, *, now: datetime, actor_user_id: str | None) -> dict[str, Any]:
    settings = engine.settings_for(org_id)
    if settings.emergency_paused or not (settings.controls_json or {}).get("monitoring"):
        return {
            "status": "paused" if settings.emergency_paused else "monitoring_off",
            "replies": 0,
            "messages_sent": 0,
            "live_send": False,
            "cost_usd": 0,
            "charge": False,
        }
    applied = 0
    for message in engine.mailbox.poll(org_id):
        prospect = engine._prospect_for_reply(org_id, message)
        if prospect is None or prospect.actions_applied:
            continue
        engine.record_reply(
            org_id,
            prospect_id=prospect.id,
            text=str(message.get("text") or ""),
            now=now,
            actor_user_id=actor_user_id,
        )
        applied += 1
    return {
        "status": "monitored",
        "replies": applied,
        "messages_sent": 0,
        "live_send": False,
        "cost_usd": 0,
        "charge": False,
    }


def dispatch_ready(engine, org_id: str, *, now: datetime, actor_user_id: str | None) -> dict[str, Any]:
    settings = engine.settings_for(org_id)
    result: dict[str, Any] = {
        "status": "reviewed",
        "dispatched": 0,
        "deferred": 0,
        "suppressed": 0,
        "messages_sent": 0,
        "live_send": False,
        "cost_usd": 0,
        "charge": False,
        "provider": getattr(engine.mailer, "name", "mock_email"),
    }
    if settings.emergency_paused or not (settings.controls_json or {}).get("outreach"):
        result["status"] = "paused" if settings.emergency_paused else "outreach_off"
        return result
    profile = engine.svc._profile(org_id)
    timezone_name = profile.timezone if profile is not None else "America/Chicago"
    moment = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    local = moment.astimezone(_zone(timezone_name))
    day_start = datetime.combine(local.date(), datetime.min.time()).replace(tzinfo=_zone(timezone_name))
    day_start_utc = day_start.astimezone(timezone.utc).replace(tzinfo=None)
    already = (
        engine.db.query(GaEngineOutreach)
        .filter(
            GaEngineOutreach.organization_id == org_id,
            GaEngineOutreach.status.in_(("sent_mock", "sent_authorized")),
            GaEngineOutreach.created_at >= day_start_utc,
        )
        .count()
    )
    rows = (
        engine.db.query(GaEngineOutreach)
        .filter(
            GaEngineOutreach.organization_id == org_id,
            GaEngineOutreach.status.in_(("ready_unsent", "held_consent", "draft_quiet_hours", "delivery_retry")),
        )
        .all()
    )
    suppressed = {str(item).casefold() for item in (settings.suppression_json or [])}
    for row in rows:
        prospect = (
            engine.db.query(GaEngineProspect)
            .filter_by(organization_id=org_id, id=row.prospect_id)
            .one_or_none()
        )
        if prospect is None:
            continue
        if prospect.company_name.casefold() in suppressed or prospect.status == "suppressed":
            row.status = "suppressed"
            row.messages_sent = False
            result["suppressed"] += 1
            continue
        if already >= int(settings.daily_cap):
            row.status = "capped"
            row.messages_sent = False
            result["deferred"] += 1
            continue
        work = engine.directory.lookup(
            organization_id=org_id,
            company=prospect.company_name,
            title=prospect.title,
            source_url=prospect.source_url,
        )
        if work == "duplicate":
            row.status = "duplicate_work_revenue"
            row.messages_sent = False
            result["deferred"] += 1
            continue
        status, scheduled = engine._outreach_status(
            org_id, settings, prospect, row.channel, moment, timezone_name
        )
        row.status = status
        row.scheduled_for = scheduled.replace(tzinfo=None) if scheduled is not None else None
        row.messages_sent = False
        if status != "ready_unsent":
            result["deferred"] += 1
            continue
        delivery = engine.mailer.send(
            channel=row.channel,
            payload={
                "subject": f"AMICOR — {prospect.company_name}"[:120],
                "body": row.body,
                "to": prospect.email,
                "marketing_consent": True,
                "organization_id": org_id,
            },
        )
        row.attempt_number = int(row.attempt_number or 0) + 1
        authorized = delivery.provider == "amicor_smtp" and delivery.status == "sent"
        if delivery.status in {"sent_mock", "sent"} and not delivery.error_code:
            row.status = "sent_authorized" if authorized else "sent_mock"
            row.messages_sent = authorized
            already += 1
            result["dispatched"] += 1
            if authorized:
                result["messages_sent"] += 1
        else:
            if int(row.attempt_number) < int(row.max_attempts or 3):
                row.status = "delivery_retry"
            else:
                row.status = "delivery_exhausted"
            row.messages_sent = False
            result["deferred"] += 1
    engine.svc.audit(
        org_id,
        action="engine.dispatch",
        entity_type="engine_outreach",
        actor_user_id=actor_user_id,
        summary="Outreach drafts reviewed",
        payload={
            "dispatched": result["dispatched"],
            "messages_sent": result["messages_sent"],
            "live_send": result["messages_sent"] > 0,
            "cost_usd": 0,
        },
    )
    result["live_send"] = result["messages_sent"] > 0
    engine.db.commit()
    return result


def daily_report(org_id: str, discovery: dict[str, Any]) -> dict[str, Any]:
    report = dict(discovery or {})
    report["organization_id"] = org_id
    report["report_kind"] = "owner_daily"
    report["messages_sent"] = 0
    report["live_send"] = False
    report["cost_usd"] = 0
    report["charge"] = False
    report["status"] = "reported"
    return report


def prepare_reply_and_delivery(engine, org_id: str) -> dict[str, Any]:
    """Prepared automatic reply monitoring and compliant delivery. Send stays off."""
    from app.core.nova.growth_agent.authorized_mail import (
        compliant_delivery_prep,
        reply_monitoring_status,
    )

    settings = engine.settings_for(org_id)
    return {
        "status": "prepared",
        "organization_id": org_id,
        "emergency_paused": bool(settings.emergency_paused),
        "monitoring_control": bool((settings.controls_json or {}).get("monitoring")),
        "outreach_control": bool((settings.controls_json or {}).get("outreach")),
        "reply_monitoring": reply_monitoring_status(),
        "compliant_delivery": compliant_delivery_prep(),
        "live_send": False,
        "messages_sent": 0,
        "charge": False,
    }
