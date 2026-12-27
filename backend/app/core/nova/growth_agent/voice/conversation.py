"""Simulated continuous two-way voice conversation (Twilio boundary, live hard-off).

Turns stay inside an existing ``GaVoiceSession``. Natural-language utterances are
classified into the same FAQ / lead / availability / book / handoff ops already
used by the discrete webhook path. Interruption (barge-in) cancels the in-flight
agent reply and processes the new caller utterance. Cost and turn ceilings are
enforced before any CRM mutation. Transcripts are stored redacted only.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.models import GaUsageEvent, GaVoiceAgentMapping, GaVoiceSession
from app.core.nova.growth_agent.redact import redact_mapping, redact_text
from app.core.nova.growth_agent.voice.conversational_ai import get_conversational_ai_provider
from app.core.nova.growth_agent.voice.inbound import GrowthVoiceOps, process_inbound_event
from app.core.nova.growth_agent.voice.ops import intent_to_event_type
from app.helpers import now, uuid4

DEFAULT_MAX_TURNS = 20
DEFAULT_MAX_COST_USD = 2.0  # per-call soft ceiling aligned with live-test reserve
COST_PER_TURN_USD = 0.02
COST_PER_BARGE_IN_USD = 0.005
DISCLOSURE = "I am an AI receptionist. This call is simulated and not live telephony."


def _limits_from_mapping(mapping: GaVoiceAgentMapping) -> dict[str, float | int]:
    meta = dict(mapping.meta_json or {})
    return {
        "max_turns": int(meta.get("max_conversation_turns") or DEFAULT_MAX_TURNS),
        "max_cost_usd": float(meta.get("max_call_cost_usd") or DEFAULT_MAX_COST_USD),
    }


def _conversation_state(session: GaVoiceSession) -> dict[str, Any]:
    meta = dict(session.meta_json or {})
    conv = dict(meta.get("conversation") or {})
    conv.setdefault("turns", [])
    conv.setdefault("estimated_cost_usd", 0.0)
    conv.setdefault("interrupted_count", 0)
    conv.setdefault("agent_speaking", False)
    conv.setdefault("last_agent_reply", None)
    return conv


def _save_conversation_state(session: GaVoiceSession, conv: dict[str, Any]) -> None:
    meta = dict(session.meta_json or {})
    meta["conversation"] = conv
    meta["simulated"] = True
    meta["live_phone"] = False
    session.meta_json = meta


def _record_usage(
    db: Session,
    *,
    organization_id: str,
    quantity: float,
    unit_cost_usd: float,
    call_sid: str,
    reason: str,
) -> None:
    db.add(
        GaUsageEvent(
            id=uuid4(),
            organization_id=organization_id,
            meter="voice_turns",
            quantity=float(quantity),
            unit_cost_usd=float(unit_cost_usd),
            provider="simulator",
            billed=False,
            meta_json={
                "simulated": True,
                "live_phone": False,
                "call_sid": call_sid,
                "reason": reason,
            },
        )
    )


def assert_conversation_allowed(
    mapping: GaVoiceAgentMapping,
    session: GaVoiceSession,
) -> dict[str, float | int]:
    """Fail closed on kill switch, completed/killed sessions, turn/cost ceilings."""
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
    if session.status in {"killed", "completed"}:
        raise GrowthAgentError(
            "VOICE_SESSION_CLOSED",
            f"Voice session is {session.status}",
            http_status=409,
        )
    limits = _limits_from_mapping(mapping)
    conv = _conversation_state(session)
    turns = len(conv.get("turns") or [])
    if turns >= int(limits["max_turns"]):
        raise GrowthAgentError(
            "VOICE_TURN_LIMIT",
            "Conversation turn limit reached for this call",
            http_status=429,
        )
    cost = float(conv.get("estimated_cost_usd") or 0.0)
    if cost >= float(limits["max_cost_usd"]):
        raise GrowthAgentError(
            "VOICE_COST_LIMIT",
            "Estimated call cost ceiling reached",
            http_status=429,
        )
    return limits


def build_simulated_twiml(*, say: str, gather: bool = True) -> str:
    """Produce Twilio-shaped XML for offline inspection — never sent live."""
    safe = (
        (say or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    if gather:
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            f"<Say>{safe}</Say>"
            '<Gather input="speech" timeout="4" bargeIn="true">'
            "<Say>I'm listening.</Say>"
            "</Gather>"
            "</Response>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<Response><Say>{safe}</Say><Hangup/></Response>"
    )


def _reply_for_outcome(event_type: str, result: dict[str, Any]) -> str:
    if event_type == "faq_answer":
        answer = str(result.get("answer") or "I do not have an approved answer for that.")
        disclosure = str(result.get("disclosure") or DISCLOSURE)
        return f"{disclosure} {answer}".strip()
    if event_type == "capture_lead":
        return "Thanks — I captured your inquiry and our team can follow up."
    if event_type == "check_availability":
        if result.get("callback_offered") and result.get("answer"):
            return str(result["answer"])
        slots = result.get("slots") or []
        if not slots:
            return "I do not see open slots right now. I can take a message or escalate to a person."
        first = slots[0]
        label = first.get("starts_at_utc") if isinstance(first, dict) else first
        return f"I see availability starting around {label}. Would you like to book?"
    if event_type == "book":
        when = result.get("starts_at_utc") or "the requested time"
        return f"Booked for {when}. A confirmation will appear for the owner after sync."
    if event_type == "reschedule":
        return "Your appointment has been rescheduled."
    if event_type == "cancel":
        return "Your appointment has been cancelled."
    if event_type == "create_handoff":
        return "Connecting you with a human teammate. An owner handoff was queued."
    return "How else can I help?"


def handle_conversation_turn(
    db: Session,
    *,
    mapping: GaVoiceAgentMapping,
    session: GaVoiceSession,
    utterance: str,
    growth_ops: GrowthVoiceOps,
    interrupted: bool = False,
    intent: str | None = None,
    extra_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Process one natural caller turn with optional barge-in interruption."""
    limits = assert_conversation_allowed(mapping, session)
    conv = _conversation_state(session)

    barge_in_cancelled: str | None = None
    if interrupted and conv.get("agent_speaking") and conv.get("last_agent_reply"):
        barge_in_cancelled = str(conv["last_agent_reply"])
        conv["interrupted_count"] = int(conv.get("interrupted_count") or 0) + 1
        conv["estimated_cost_usd"] = float(conv.get("estimated_cost_usd") or 0.0) + COST_PER_BARGE_IN_USD
        _record_usage(
            db,
            organization_id=mapping.organization_id,
            quantity=1.0,
            unit_cost_usd=COST_PER_BARGE_IN_USD,
            call_sid=session.call_sid,
            reason="barge_in",
        )

    conv["agent_speaking"] = False
    # Local mock conversational AI classifies / grounds FAQ; HTTP provider fail-closes.
    ai = get_conversational_ai_provider()
    ai_turn = ai.complete_turn(
        utterance=utterance,
        faqs=list((mapping.meta_json or {}).get("faqs_json") or []),
        business_name=str((mapping.meta_json or {}).get("business_name") or "this business"),
        transcript_tail=list(conv.get("turns") or [])[-6:],
    )
    event_type = (intent or "").strip() or ai_turn.intent or intent_to_event_type(intent, utterance)
    if event_type not in {
        "faq_answer",
        "capture_lead",
        "check_availability",
        "book",
        "reschedule",
        "cancel",
        "create_handoff",
    }:
        event_type = intent_to_event_type(intent, utterance)
    payload: dict[str, Any] = {
        "question": utterance,
        "SpeechResult": utterance,
        "notes": utterance,
        "meta": {
            "simulated": True,
            "continuous": True,
            "ai_provider": ai_turn.provider,
        },
        **(extra_payload or {}),
    }
    # Auto-capture inquiry contact on first substantive turn if still unknown.
    if not session.contact_id and event_type in {
        "faq_answer",
        "check_availability",
        "book",
        "create_handoff",
    }:
        lead = growth_ops.capture_lead(
            organization_id=mapping.organization_id,
            phone=None,
            name="Voice caller",
            notes=f"continuous_turn:{redact_text(utterance)[:240]}",
        )
        contact_id = lead.get("contact_id")
        if contact_id:
            session.contact_id = str(contact_id)

    outcome = process_inbound_event(
        db,
        mapping=mapping,
        session=session,
        event_type=event_type,
        payload=payload,
        growth_ops=growth_ops,
    )
    result = dict(outcome.get("result") or {})
    if ai_turn.escalate or result.get("escalate") or result.get("blocked_prompt_injection"):
        handoff = growth_ops.create_handoff(
            organization_id=mapping.organization_id,
            contact_id=session.contact_id,
            reason="policy_or_unknown",
            summary=redact_text(utterance)[:500],
        )
        session.status = "handed_off"
        result["handoff"] = handoff
        event_type = "create_handoff"

    reply = _reply_for_outcome(event_type, result)
    if event_type == "faq_answer" and ai_turn.reply_text:
        # Prefer grounded AI reply text when FAQ provider returned content.
        disclosure = str((ai_turn.meta or {}).get("disclosure") or DISCLOSURE)
        reply = f"{disclosure} {ai_turn.reply_text}".strip()
    result["ai_provider"] = ai_turn.provider
    result["ai_grounded"] = ai_turn.grounded
    turn_cost = COST_PER_TURN_USD
    conv["estimated_cost_usd"] = float(conv.get("estimated_cost_usd") or 0.0) + turn_cost
    if float(conv["estimated_cost_usd"]) > float(limits["max_cost_usd"]):
        raise GrowthAgentError(
            "VOICE_COST_LIMIT",
            "Estimated call cost ceiling reached",
            http_status=429,
        )

    _record_usage(
        db,
        organization_id=mapping.organization_id,
        quantity=1.0,
        unit_cost_usd=turn_cost,
        call_sid=session.call_sid,
        reason="conversation_turn",
    )

    turn_record = redact_mapping(
        {
            "role_caller": redact_text(utterance)[:500],
            "role_agent": redact_text(reply)[:500],
            "event_type": event_type,
            "interrupted": bool(interrupted),
            "barge_in_cancelled": redact_text(barge_in_cancelled)[:240] if barge_in_cancelled else None,
            "at": now().isoformat(),
        }
    )
    turns = list(conv.get("turns") or [])
    turns.append(turn_record)
    conv["turns"] = turns
    conv["agent_speaking"] = True
    conv["last_agent_reply"] = reply
    _save_conversation_state(session, conv)
    session.updated_at = now()
    db.flush()

    hangup = session.status in {"handed_off", "killed", "completed"}
    twiml = build_simulated_twiml(say=reply, gather=not hangup)
    return {
        "event_type": "conversation_turn",
        "resolved_intent": event_type,
        "reply": reply,
        "twiml_simulated": twiml,
        "interrupted": bool(interrupted),
        "barge_in_cancelled": bool(barge_in_cancelled),
        "turn_index": len(turns),
        "estimated_cost_usd": round(float(conv["estimated_cost_usd"]), 4),
        "max_cost_usd": float(limits["max_cost_usd"]),
        "max_turns": int(limits["max_turns"]),
        "session_id": session.id,
        "contact_id": session.contact_id,
        "session_status": session.status,
        "result": result,
        "meta": {"simulated": True, "live_phone": False, "continuous": True},
    }


def emergency_shutdown_session(
    db: Session,
    *,
    mapping: GaVoiceAgentMapping,
    session: GaVoiceSession,
    reason: str = "owner_emergency_shutdown",
) -> dict[str, Any]:
    """Immediate per-call kill — companion to mapping.kill_switch."""
    mapping.kill_switch = True
    session.status = "killed"
    conv = _conversation_state(session)
    conv["agent_speaking"] = False
    conv["shutdown_reason"] = redact_text(reason)[:200]
    _save_conversation_state(session, conv)
    session.updated_at = now()
    mapping.updated_at = now()
    db.flush()
    say = "This line is paused by the business owner. Goodbye."
    return {
        "event_type": "emergency_shutdown",
        "shutdown_status": "killed",
        "session_id": session.id,
        "mapping_id": mapping.id,
        "kill_switch": True,
        "twiml_simulated": build_simulated_twiml(say=say, gather=False),
        "meta": {"simulated": True, "live_phone": False},
    }
