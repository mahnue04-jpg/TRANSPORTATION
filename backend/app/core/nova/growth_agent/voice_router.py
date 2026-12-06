"""Controlled voice receptionist routes — simulator + Twilio webhook boundary.

Live voice/SMS/calendar remain hard-off. Tenant is resolved only from a
server-controlled called-number map; webhook-supplied organization IDs are never trusted.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import UserContext
from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import REAL_VOICE, voice_simulator_enabled
from app.core.nova.growth_agent.tenant import require_growth_owner, resolve_org
from app.db.session import get_db

router = APIRouter(tags=["nova-growth-voice"])


def _org(user: UserContext, organization_id: str | None) -> str:
    try:
        return resolve_org(user, organization_id)
    except GrowthAgentError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message) from exc


class VoiceSimulatorIn(BaseModel):
    organization_id: str | None = None
    called_number: str = Field(min_length=3, max_length=40)
    caller_number: str = Field(min_length=3, max_length=40)
    intent: str | None = Field(default=None, max_length=64)
    utterance: str | None = Field(default=None, max_length=2000)
    script: list[dict[str, Any]] = Field(default_factory=list)
    simulated: bool = True
    appointment_id: str | None = None
    service_code: str | None = None
    slot_start: str | None = None


@router.post("/voice/simulator/run")
def voice_simulator_run(
    body: VoiceSimulatorIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-only SIMULATED voice path — never hits Twilio or places calls."""
    if not voice_simulator_enabled():
        raise HTTPException(
            status_code=404,
            detail="Voice simulator disabled (set NOVA_GROWTH_AGENT_VOICE_SIMULATOR=true)",
        )
    org = _org(user, body.organization_id)

    from app.core.nova.growth_agent.models import GaVoiceAgentMapping
    from app.core.nova.growth_agent.voice import simulator as sim
    from app.core.nova.growth_agent.voice.inbound import normalize_e164
    from app.core.nova.growth_agent.voice.ops import (
        ServiceBackedGrowthVoiceOps,
        intent_to_event_type,
    )

    called = normalize_e164(body.called_number)
    mapping = (
        db.query(GaVoiceAgentMapping)
        .filter_by(provider="twilio", external_number=called)
        .one_or_none()
    )
    if mapping is None:
        mapping = GaVoiceAgentMapping(
            id=uuid4().hex,
            organization_id=org,
            provider="twilio",
            external_number=called,
            agent_label="receptionist-simulator",
            active=True,
            kill_switch=False,
            daily_call_limit=100,
            meta_json={"simulated": True},
        )
        db.add(mapping)
        db.flush()
    elif mapping.organization_id != org:
        raise HTTPException(status_code=403, detail="Called number mapped to another tenant")

    steps = list(body.script or [])
    if not steps:
        event_type = intent_to_event_type(body.intent, body.utterance)
        step: dict[str, Any] = {
            "event_type": event_type,
            "from_number": body.caller_number,
            "question": body.utterance or body.intent or "",
            "SpeechResult": body.utterance or "",
        }
        if body.appointment_id:
            step["appointment_id"] = body.appointment_id
        if body.service_code:
            step["service_code"] = body.service_code
        if body.slot_start:
            step["slot_start"] = body.slot_start
        if event_type == "book":
            steps = [
                {
                    "event_type": "capture_lead",
                    "from_number": body.caller_number,
                    "caller_name": "Simulator caller",
                },
                step,
            ]
        else:
            steps = [step]

    for step in steps:
        step.setdefault("from_number", body.caller_number)

    ops = ServiceBackedGrowthVoiceOps(db, actor_user_id=user.user_id)
    outcomes = sim.run_labeled_simulator_journey(
        db,
        url="https://example.invalid/api/nova/growth-agent/voice/twilio/webhook",
        to_number=body.called_number,
        growth_ops=ops,  # type: ignore[arg-type]
        steps=steps,
    )
    db.commit()
    return {
        "simulated": True,
        "live_phone": False,
        "label": "SIMULATED — not proof of live phone operation",
        "organization_id": org,
        "intent": body.intent,
        "utterance": body.utterance,
        "outcomes": outcomes,
    }


@router.post("/voice/twilio/webhook")
async def twilio_voice_webhook(request: Request, db: Session = Depends(get_db)) -> PlainTextResponse:
    """Twilio inbound webhook. Live voice hard-off; signature + replay + number map enforced."""
    import os

    from app.core.nova.growth_agent.voice.inbound import receive_inbound_webhook
    from app.core.nova.growth_agent.voice.twilio_signature import public_request_url

    form = {str(k): str(v) for k, v in (await request.form()).items()}
    signature = request.headers.get("X-Twilio-Signature", "")
    url = public_request_url(
        request_url=str(request.url),
        headers={k: v for k, v in request.headers.items()},
    )
    auth_token = str(os.getenv("TWILIO_AUTH_TOKEN") or "").strip() or None
    wants_sim = str(form.get("simulated") or "").lower() in {"1", "true", "yes"}
    simulator_mode = bool(wants_sim and voice_simulator_enabled() and signature)
    if wants_sim and not voice_simulator_enabled():
        return PlainTextResponse(
            '<?xml version="1.0" encoding="UTF-8"?><Response><Reject/></Response>',
            media_type="application/xml",
            status_code=403,
        )

    if REAL_VOICE:
        return PlainTextResponse(
            '<?xml version="1.0" encoding="UTF-8"?><Response><Say>Live voice is disabled.</Say></Response>',
            media_type="application/xml",
            status_code=503,
        )

    class _RejectOps:
        """Public webhook never executes live mutations while REAL_VOICE is False."""

        def faq_answer(self, *, organization_id: str, question: str) -> dict[str, Any]:
            return {
                "answer": "Receptionist is in simulation-only mode.",
                "organization_id": organization_id,
                "question": question,
                "live": False,
            }

        def capture_lead(self, **kwargs: Any) -> dict[str, Any]:
            raise GrowthAgentError(
                "VOICE_LIVE_DISABLED", "Live lead capture via phone is disabled", http_status=503
            )

        def check_availability(self, **kwargs: Any) -> dict[str, Any]:
            raise GrowthAgentError(
                "VOICE_LIVE_DISABLED", "Live availability via phone is disabled", http_status=503
            )

        def book(self, **kwargs: Any) -> dict[str, Any]:
            raise GrowthAgentError(
                "VOICE_LIVE_DISABLED", "Live booking via phone is disabled", http_status=503
            )

        def reschedule(self, **kwargs: Any) -> dict[str, Any]:
            raise GrowthAgentError(
                "VOICE_LIVE_DISABLED", "Live reschedule via phone is disabled", http_status=503
            )

        def cancel(self, **kwargs: Any) -> dict[str, Any]:
            raise GrowthAgentError(
                "VOICE_LIVE_DISABLED", "Live cancel via phone is disabled", http_status=503
            )

        def create_handoff(self, **kwargs: Any) -> dict[str, Any]:
            raise GrowthAgentError(
                "VOICE_LIVE_DISABLED", "Live voice handoff is disabled", http_status=503
            )

    try:
        result = receive_inbound_webhook(
            db,
            url=url,
            params=form,
            signature_header=signature,
            auth_token=auth_token,
            growth_ops=_RejectOps(),  # type: ignore[arg-type]
            simulator_mode=simulator_mode and voice_simulator_enabled(),
        )
        db.commit()
    except GrowthAgentError as exc:
        return PlainTextResponse(
            f'<?xml version="1.0" encoding="UTF-8"?><Response><Say>{exc.message}</Say><Reject/></Response>',
            media_type="application/xml",
            status_code=int(exc.http_status or 403),
        )
    except Exception:
        return PlainTextResponse(
            '<?xml version="1.0" encoding="UTF-8"?><Response><Reject/></Response>',
            media_type="application/xml",
            status_code=403,
        )

    say = "Receptionist request recorded."
    if result.get("status") == "duplicate":
        say = "Duplicate event ignored."
    return PlainTextResponse(
        f'<?xml version="1.0" encoding="UTF-8"?><Response><Say>{say}</Say></Response>',
        media_type="application/xml",
    )
