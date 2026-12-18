"""SIMULATED inbound voice helpers — never proof of live telephony.

All payloads include ``meta.simulated=true`` and ``simulated=true`` at the
top level where applicable. These utilities craft signed webhook bodies for
tests and local demos only; they do not place or receive real phone calls.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.nova.growth_agent.flags import REAL_VOICE, voice_simulator_enabled
from app.core.nova.growth_agent.voice.inbound import GrowthVoiceOps, receive_inbound_webhook
from app.core.nova.growth_agent.voice.twilio_signature import SIMULATOR_AUTH, compute_twilio_signature

SIMULATOR_LABEL = "SIMULATED_VOICE_WEBHOOK"
CONTINUOUS_LABEL = "SIMULATED_CONTINUOUS_VOICE"


def _require_simulator() -> None:
    # Offline labeled helpers remain available for unit tests on a change-controlled
    # REAL_VOICE tip. Public live telephony never uses these helpers.
    if not voice_simulator_enabled():
        raise RuntimeError("NOVA_GROWTH_AGENT_VOICE_SIMULATOR must be enabled for simulator helpers")
    _ = REAL_VOICE  # tip may be True during the owner-approved live window


def craft_signed_simulator_webhook(
    *,
    url: str,
    to_number: str,
    from_number: str = "+15555550100",
    event_type: str = "faq_answer",
    extra: dict[str, Any] | None = None,
    auth_token: str = SIMULATOR_AUTH,
) -> dict[str, Any]:
    """Build a Twilio-shaped POST body and matching ``X-Twilio-Signature``."""
    _require_simulator()
    params: dict[str, Any] = {
        "To": to_number,
        "From": from_number,
        "CallSid": f"SIM{event_type[:8]}-{uuid4().hex[:10]}",
        "CallStatus": "in-progress",
        "event_type": event_type,
        "event_id": None,
        "simulated": True,
        "meta": {"simulated": True, "label": SIMULATOR_LABEL},
    }
    if extra:
        params.update(extra)
    if not params.get("event_id"):
        params["event_id"] = f"sim:{params['CallSid']}:{event_type}:{params.get('SequenceNumber', '0')}:{uuid4().hex[:8]}"
    signature = compute_twilio_signature(url=url, params=params, auth_token=auth_token)
    return {
        "params": params,
        "signature": signature,
        "auth_token": auth_token,
        "meta": {"simulated": True, "label": SIMULATOR_LABEL},
    }


def run_labeled_simulator_journey(
    db: Session,
    *,
    url: str,
    to_number: str,
    growth_ops: GrowthVoiceOps,
    steps: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Drive a scripted multi-step SIMULATED call flow (no live phone)."""
    _require_simulator()
    outcomes: list[dict[str, Any]] = []
    for step in steps:
        event_type = str(step.get("event_type") or "faq_answer")
        crafted = craft_signed_simulator_webhook(
            url=url,
            to_number=to_number,
            from_number=str(step.get("from_number") or "+15555550100"),
            event_type=event_type,
            extra={**step, "meta": {"simulated": True, "label": SIMULATOR_LABEL}},
        )
        params = crafted["params"]
        for key, val in step.items():
            if key not in {"event_type", "from_number"}:
                params[key] = val
        params["meta"] = {"simulated": True, "label": SIMULATOR_LABEL}
        params["simulated"] = True

        result = receive_inbound_webhook(
            db,
            url=url,
            params=params,
            signature_header=crafted["signature"],
            auth_token=crafted["auth_token"],
            growth_ops=growth_ops,
            simulator_mode=True,
        )
        result["meta"] = {"simulated": True, "label": SIMULATOR_LABEL}
        outcomes.append(result)
    return outcomes


def run_continuous_conversation(
    db: Session,
    *,
    url: str,
    to_number: str,
    growth_ops: GrowthVoiceOps,
    turns: list[dict[str, Any]],
    from_number: str = "+15555550199",
    call_sid: str | None = None,
) -> dict[str, Any]:
    """Drive a multi-turn SIMULATED continuous call with shared CallSid.

    Each turn is a ``conversation_turn`` webhook. Set ``interrupted: true`` on a
    turn to exercise barge-in handling. Never places a live call.
    """
    _require_simulator()
    sid = call_sid or f"SIMCONT-{uuid4().hex[:12]}"
    outcomes: list[dict[str, Any]] = []
    for index, turn in enumerate(turns):
        utterance = str(turn.get("utterance") or turn.get("question") or "")
        extra = {
            "event_type": "conversation_turn",
            "utterance": utterance,
            "SpeechResult": utterance,
            "question": utterance,
            "CallSid": sid,
            "SequenceNumber": str(index + 1),
            "interrupted": bool(turn.get("interrupted") or turn.get("barge_in")),
            "intent": turn.get("intent"),
            "meta": {"simulated": True, "label": CONTINUOUS_LABEL, "continuous": True},
        }
        for key in ("service_code", "slot_start", "appointment_id", "caller_name", "notes"):
            if turn.get(key) is not None:
                extra[key] = turn[key]
        crafted = craft_signed_simulator_webhook(
            url=url,
            to_number=to_number,
            from_number=str(turn.get("from_number") or from_number),
            event_type="conversation_turn",
            extra=extra,
        )
        params = crafted["params"]
        params.update(extra)
        params["CallSid"] = sid
        params["simulated"] = True
        result = receive_inbound_webhook(
            db,
            url=url,
            params=params,
            signature_header=crafted["signature"],
            auth_token=crafted["auth_token"],
            growth_ops=growth_ops,
            simulator_mode=True,
        )
        result["meta"] = {"simulated": True, "label": CONTINUOUS_LABEL, "continuous": True}
        outcomes.append(result)
    return {
        "simulated": True,
        "live_phone": False,
        "label": CONTINUOUS_LABEL,
        "call_sid": sid,
        "turns": outcomes,
    }


def simulate_missed_call(
    db: Session,
    *,
    url: str,
    to_number: str,
    growth_ops: GrowthVoiceOps,
    from_number: str = "+15555550188",
    call_status: str = "no-answer",
    notes: str | None = None,
) -> dict[str, Any]:
    """SIMULATED missed-call recovery — no outbound callback while live voice is off."""
    _require_simulator()
    sid = f"SIMMISS-{uuid4().hex[:12]}"
    crafted = craft_signed_simulator_webhook(
        url=url,
        to_number=to_number,
        from_number=from_number,
        event_type="missed_call",
        extra={
            "CallSid": sid,
            "CallStatus": call_status,
            "notes": notes or f"Synthetic missed call ({call_status})",
            "meta": {"simulated": True, "label": CONTINUOUS_LABEL, "missed_call": True},
        },
    )
    params = crafted["params"]
    params["CallSid"] = sid
    params["CallStatus"] = call_status
    params["simulated"] = True
    result = receive_inbound_webhook(
        db,
        url=url,
        params=params,
        signature_header=crafted["signature"],
        auth_token=crafted["auth_token"],
        growth_ops=growth_ops,
        simulator_mode=True,
    )
    result["meta"] = {"simulated": True, "label": CONTINUOUS_LABEL, "missed_call": True}
    return result