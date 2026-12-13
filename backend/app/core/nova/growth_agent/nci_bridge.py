"""Bridge verified Growth Agent activity into Nova Central Intelligence.

Uses the existing ``nova_event_bus`` / ``NovaOperationalEvent`` interface only.
Never enables live payments, telephony, or outreach. Payloads are redacted.
"""
from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.core.nova.event_bus import nova_event_bus
from app.core.nova.event_models import NovaOperationalEvent, utc_now_iso
from app.core.nova.growth_agent.redact import redact_mapping, redact_text

# Audit / handoff actions that represent verified commercial signal for NCI.
# Names match GrowthAgentService.audit() and handoff_queue call sites.
NCI_ACTIONS = frozenset(
    {
        "profile.upsert",
        "profile.activate",
        "lead.website_inquiry_consent",
        "lead.update",
        "lead.upsert",
        "lead.state",
        "consent.record",
        "appointment.book",
        "appointment.rebook",
        "appointment.cancel",
        "appointment.reschedule",
        "conversation.handoff",
        "handoff.create",
        "handoff.acknowledge",
        "handoff.resolve",
        "workflow.execute",
        "workflow.approve_execute",
        "workflow.suppressed",
        "voice.missed_call",
        "voice.session",
        "commercial.readiness",
        "pilot.lead_discovery",
        "pilot.two_hour_run",
        "pilot.feedback",
        "pilot.acceptance_executed",
    }
)

SOURCE = "nova.growth_agent"


def _severity_for(action: str) -> str:
    if action.startswith("handoff") or action == "voice.missed_call":
        return "medium"
    if action.startswith("appointment.cancel"):
        return "low"
    if action == "commercial.readiness":
        return "info"
    return "info"


def publish_growth_activity(
    organization_id: str,
    *,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    summary: str = "",
    payload: dict[str, Any] | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any] | None:
    """Publish one verified Growth event into Nova operational memory (NCI)."""
    if action not in NCI_ACTIONS and not action.startswith("voice."):
        return None
    event = NovaOperationalEvent(
        event_id=f"ga-{uuid4().hex[:16]}",
        event_type=f"growth.{action}",
        severity=_severity_for(action),  # type: ignore[arg-type]
        source=SOURCE,
        timestamp=utc_now_iso(),
        correlation_id=correlation_id or entity_id,
        operational_context={
            "product": "growth_agent",
            "organization_id": organization_id,
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "summary": redact_text(summary)[:400],
            "payload": redact_mapping(payload or {}),
            "live_payments": False,
            "live_telephony": False,
            "verified": True,
        },
        recommended_action="Review in Growth owner dashboard; no auto outreach.",
        recovery_hint="Use Growth audit + export; replay-safe via event_id dedupe.",
        replay_safe=True,
        websocket_compatible=True,
    )
    return nova_event_bus.publish_events(organization_id, [event])


def publish_commercial_readiness(
    organization_id: str,
    report: dict[str, Any],
) -> dict[str, Any]:
    """Push a staging commercial-readiness snapshot into NCI."""
    return publish_growth_activity(
        organization_id,
        action="commercial.readiness",
        entity_type="readiness",
        entity_id=organization_id,
        summary="Growth commercial readiness snapshot",
        payload=report,
        correlation_id=f"readiness:{organization_id}",
    ) or {"published_count": 0, "events": []}


def publish_revenue_reporting_stub(
    organization_id: str,
    analytics: dict[str, Any],
) -> dict[str, Any]:
    """Forward org analytics as non-attribution revenue readiness signal (not billed)."""
    safe = {
        "window_days": analytics.get("window_days"),
        "inquiries": analytics.get("inquiries"),
        "consented_leads": analytics.get("consented_leads"),
        "booked_appointments": analytics.get("booked_appointments"),
        "opt_outs": analytics.get("opt_outs"),
        "billed": False,
        "is_attribution": False,
        "live_payments": False,
    }
    event = NovaOperationalEvent(
        event_id=f"ga-rev-{uuid4().hex[:16]}",
        event_type="growth.revenue_reporting",
        severity="info",
        source=SOURCE,
        timestamp=utc_now_iso(),
        correlation_id=f"analytics:{organization_id}",
        operational_context={
            "product": "growth_agent",
            "organization_id": organization_id,
            "analytics": safe,
            "verified": True,
        },
        recommended_action="Owner review analytics; do not treat as billed revenue.",
        recovery_hint=None,
        replay_safe=True,
        websocket_compatible=True,
    )
    return nova_event_bus.publish_events(organization_id, [event])
