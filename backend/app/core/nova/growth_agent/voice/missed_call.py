"""Missed-call recovery — capture inquiry + owner notification (simulated path).

Twilio statuses treated as missed: no-answer, busy, failed, canceled.
Never places outbound recovery calls while REAL_VOICE is hard-off.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.models import GaVoiceAgentMapping, GaVoiceSession
from app.core.nova.growth_agent.owner_notifications import enqueue_owner_notification
from app.core.nova.growth_agent.redact import redact_mapping, redact_text
from app.core.nova.growth_agent.voice.inbound import GrowthVoiceOps
from app.helpers import now

MISSED_CALL_STATUSES = frozenset(
    {
        "no-answer",
        "no_answer",
        "busy",
        "failed",
        "canceled",
        "cancelled",
    }
)


def is_missed_call_status(status: str | None) -> bool:
    return str(status or "").strip().lower() in MISSED_CALL_STATUSES


def recover_missed_call(
    db: Session,
    *,
    mapping: GaVoiceAgentMapping,
    session: GaVoiceSession,
    growth_ops: GrowthVoiceOps,
    caller_phone: str | None,
    call_status: str,
    notes: str | None = None,
) -> dict[str, Any]:
    """Capture CRM inquiry and queue a transactional owner notification."""
    if mapping.kill_switch:
        raise GrowthAgentError(
            "VOICE_KILL_SWITCH",
            "Voice receptionist kill switch is on",
            http_status=503,
        )
    if not mapping.active:
        raise GrowthAgentError(
            "VOICE_MAPPING_INACTIVE",
            "Voice line is inactive",
            http_status=403,
        )
    if not is_missed_call_status(call_status):
        raise GrowthAgentError(
            "VOICE_NOT_MISSED",
            f"Call status is not a missed-call condition: {call_status}",
            http_status=400,
        )

    meta = dict(session.meta_json or {})
    prior = meta.get("missed_call_recovery")
    if prior and prior.get("status") == "recovered":
        return {
            "status": "duplicate_recovery",
            "session_id": session.id,
            "recovery": prior,
            "meta": {"simulated": True, "live_phone": False},
        }

    lead = growth_ops.capture_lead(
        organization_id=mapping.organization_id,
        phone=caller_phone,
        name="Missed-call caller",
        notes=redact_text(notes or f"Missed call ({call_status})")[:500],
    )
    contact_id = lead.get("contact_id")
    if contact_id:
        session.contact_id = str(contact_id)

    notify = enqueue_owner_notification(
        db,
        org_id=mapping.organization_id,
        event_type="voice.missed_call",
        idempotency_key=f"missed-call:{session.call_sid}",
        channel="email",
        payload_redacted=redact_mapping(
            {
                "call_sid": session.call_sid,
                "call_status": call_status,
                "contact_id": contact_id,
                "caller_fingerprint": session.caller_fingerprint,
                "notes": redact_text(notes)[:240] if notes else None,
                "simulated": True,
                "live_callback": False,
            }
        ),
        purpose="transactional",
    )

    recovery = {
        "status": "recovered",
        "call_status": call_status,
        "contact_id": contact_id,
        "owner_notification_id": notify.get("id"),
        "owner_notification_status": notify.get("status"),
        "outbound_callback_placed": False,
        "at": now().isoformat(),
    }
    meta["missed_call_recovery"] = recovery
    meta["simulated"] = True
    meta["live_phone"] = False
    session.meta_json = meta
    session.status = "completed"
    session.usage_count = int(session.usage_count or 0) + 1
    session.updated_at = now()
    db.flush()

    return {
        "event_type": "missed_call",
        "recovery_status": "recovered",
        "session_id": session.id,
        "organization_id": mapping.organization_id,
        "lead": lead,
        "owner_notification": notify,
        "recovery": recovery,
        "meta": {"simulated": True, "live_phone": False, "outbound_callback": False},
    }
