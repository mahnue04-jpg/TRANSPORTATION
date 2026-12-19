"""Receptionist pilot HTTP routes — calendar OAuth, sync status, notifications, voice.

Live Google/Twilio transports remain default-off. Missing credentials show Not connected.
"""

from __future__ import annotations

import hashlib
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import UserContext
from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import (
    live_flags,
    voice_simulator_enabled,
)
from app.core.nova.growth_agent.models import (
    GaCalendarSyncJob,
    GaHandoffRequest,
    GaOwnerNotification,
)
from app.core.nova.growth_agent.tenant import require_growth_agent_http, require_growth_owner, resolve_org
from app.db.session import get_db

router = APIRouter(
    prefix="/api/nova/growth-agent",
    tags=["nova-growth-receptionist"],
    dependencies=[Depends(require_growth_agent_http)],
)


def _org(user: UserContext, organization_id: str | None) -> str:
    try:
        return resolve_org(user, organization_id)
    except GrowthAgentError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message) from exc


def _session_fingerprint(user: UserContext, authorization: str | None) -> str:
    raw = f"{user.user_id}|{(authorization or '')[-32:]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class OAuthStartIn(BaseModel):
    organization_id: str | None = None
    redirect_uri: str | None = None


class OAuthCallbackIn(BaseModel):
    organization_id: str | None = None
    state: str
    code: str


class OrgIn(BaseModel):
    organization_id: str | None = None


class HandoffAckIn(BaseModel):
    organization_id: str | None = None


class SelectCalendarIn(BaseModel):
    organization_id: str | None = None
    calendar_id: str = Field(min_length=1, max_length=320)
    calendar_summary: str | None = Field(default=None, max_length=200)


class VoiceSimulatorIn(BaseModel):
    """UI and API agree: called_number/caller_number required; intent/utterance or script."""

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


class VoiceContinuousIn(BaseModel):
    """Owner-only continuous conversation simulator (shared CallSid, optional barge-in)."""

    organization_id: str | None = None
    called_number: str = Field(min_length=3, max_length=40)
    caller_number: str = Field(min_length=3, max_length=40)
    turns: list[dict[str, Any]] = Field(default_factory=list, max_length=40)
    simulated: bool = True
    emergency_shutdown: bool = False


class VoiceMissedCallIn(BaseModel):
    """Owner-only missed-call recovery simulator — never places outbound callbacks."""

    organization_id: str | None = None
    called_number: str = Field(min_length=3, max_length=40)
    caller_number: str = Field(min_length=3, max_length=40)
    call_status: str = Field(default="no-answer", max_length=40)
    notes: str | None = Field(default=None, max_length=500)
    simulated: bool = True


@router.get("/receptionist/status")
def receptionist_status(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    org = _org(user, organization_id)
    from app.core.nova.growth_agent.readiness import build_readiness

    from app.core.nova.growth_agent import calendar_oauth

    calendar = calendar_oauth.get_calendar_connection_status(db, org_id=org)
    readiness = build_readiness(db, org_id=org)
    sync_rows = (
        db.query(GaCalendarSyncJob)
        .filter(
            GaCalendarSyncJob.organization_id == org,
            GaCalendarSyncJob.status.in_(("pending", "failed", "running", "stale")),
        )
        .order_by(GaCalendarSyncJob.created_at.desc())
        .limit(25)
        .all()
    )
    notifications = (
        db.query(GaOwnerNotification)
        .filter(GaOwnerNotification.organization_id == org)
        .order_by(GaOwnerNotification.created_at.desc())
        .limit(25)
        .all()
    )
    handoffs = (
        db.query(GaHandoffRequest)
        .filter(GaHandoffRequest.organization_id == org)
        .order_by(GaHandoffRequest.created_at.desc())
        .limit(25)
        .all()
    )
    return {
        "flags": live_flags(),
        "calendar": calendar,
        "sync_errors": [
            {
                "id": row.id,
                "appointment_id": row.appointment_id,
                "action": row.action,
                "status": row.status,
                "operation_version": row.operation_version,
                "last_error_code": row.last_error_code,
                "event_id": row.event_id,
            }
            for row in sync_rows
        ],
        "notifications": [
            {
                "id": row.id,
                "event_type": row.event_type,
                "status": row.status,
                "purpose": row.purpose,
                "error_code": row.error_code,
                "provider_message_id": row.provider_message_id,
            }
            for row in notifications
        ],
        "handoffs": [
            {
                "id": row.id,
                "status": row.status,
                "reason": row.reason,
                "summary": row.summary,
                "channel": row.channel,
                "priority": row.priority,
            }
            for row in handoffs
        ],
        "readiness": readiness,
        "honesty": {
            "internal_booking_is_not_google_confirmation": True,
            "provider_accepted_is_not_inbox_receipt": True,
            "voice_simulator_is_not_live_phone": True,
        },
    }


@router.get("/receptionist/readiness")
def receptionist_readiness(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-only readiness snapshot — no secrets; honest simulated/unverified labels."""
    from app.core.nova.growth_agent.readiness import build_readiness

    org = _org(user, organization_id)
    return build_readiness(db, org_id=org)


@router.post("/calendar/oauth/start")
def calendar_oauth_start(
    body: OAuthStartIn,
    request: Request,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    redirect = body.redirect_uri or str(request.url_for("calendar_oauth_callback_get"))
    # Prefer configured redirect; start_oauth validates exact match.
    import os

    configured = str(os.getenv("NOVA_GA_GOOGLE_OAUTH_REDIRECT_URI") or "").strip()
    from app.core.nova.growth_agent import calendar_oauth

    result = calendar_oauth.start_oauth(
        db,
        org_id=org,
        owner_user_id=user.user_id,
        session_fingerprint=_session_fingerprint(user, authorization),
        redirect_uri=configured or redirect,
    )
    if result.get("error_code") == "OAUTH_NOT_CONFIGURED":
        return result
    if result.get("error_code"):
        raise HTTPException(status_code=400, detail=result)
    return result


@router.get("/calendar/oauth/callback", name="calendar_oauth_callback_get")
def calendar_oauth_callback_get(
    state: str = "",
    code: str = "",
    error: str | None = None,
) -> RedirectResponse:
    """Browser return after Google redirect — never expose tokens in the body.

    Redirects to the owner SPA with ``code`` + ``state`` (or ``oauth_error``) so the
    authenticated page can POST completion. Single-use state remains server-bound;
    the SPA strips query params after the authenticated exchange.
    """
    from urllib.parse import urlencode

    base = "/nova/growth"
    params: dict[str, str] = {"calendar_oauth": "1"}
    if error:
        params["oauth_error"] = str(error)[:200]
        return RedirectResponse(url=f"{base}?{urlencode(params)}", status_code=302)
    if not state or not code:
        params["oauth_error"] = "missing_code_or_state"
        return RedirectResponse(url=f"{base}?{urlencode(params)}", status_code=302)
    params["state"] = state
    params["code"] = code
    return RedirectResponse(url=f"{base}?{urlencode(params)}", status_code=302)


@router.post("/calendar/oauth/callback")
def calendar_oauth_callback_post(
    body: OAuthCallbackIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    from app.core.nova.growth_agent import calendar_oauth

    result = calendar_oauth.complete_oauth(
        db,
        org_id=org,
        owner_user_id=user.user_id,
        session_fingerprint=_session_fingerprint(user, authorization),
        state=body.state,
        code=body.code,
    )
    if result.get("error_code") and result.get("status") == "Not connected":
        raise HTTPException(status_code=400, detail=result)
    return result


@router.post("/calendar/disconnect")
def calendar_disconnect(
    body: OrgIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    from app.core.nova.growth_agent import calendar_oauth

    return calendar_oauth.disconnect_calendar(db, org_id=org, owner_user_id=user.user_id)


@router.get("/calendar/list")
def calendar_list(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List calendars for the connected org (injectable/live-gated; no tokens returned)."""
    from app.core.nova.growth_agent import calendar_credentials as creds

    org = _org(user, organization_id)
    return creds.list_calendars_for_org(db, org_id=org)


@router.post("/calendar/select")
def calendar_select(
    body: SelectCalendarIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Persist selected calendar id after OAuth. Does not enable live Google writes."""
    from app.core.nova.growth_agent import calendar_credentials as creds

    org = _org(user, body.organization_id)
    result = creds.select_calendar(
        db,
        org_id=org,
        owner_user_id=user.user_id,
        calendar_id=body.calendar_id,
        calendar_summary=body.calendar_summary,
    )
    if result.get("error_code") in {"CALENDAR_NOT_CONNECTED", "OWNER_MISMATCH", "INVALID_CALENDAR_ID"}:
        raise HTTPException(status_code=400, detail=result)
    return result


@router.get("/calendar/sync-errors")
def calendar_sync_errors(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    org = _org(user, organization_id)
    rows = (
        db.query(GaCalendarSyncJob)
        .filter(
            GaCalendarSyncJob.organization_id == org,
            GaCalendarSyncJob.status.in_(("pending", "failed", "stale", "running")),
        )
        .order_by(GaCalendarSyncJob.updated_at.desc())
        .limit(50)
        .all()
    )
    from app.core.nova.growth_agent import calendar_sync

    return {"jobs": [calendar_sync._job_dict(row) for row in rows]}


@router.post("/calendar/sync/tick")
def calendar_sync_tick(
    body: OrgIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Process pending sync jobs with injected/mock transport. Live writes hard-off."""
    from app.core.nova.growth_agent.flags import calendar_sync_worker_enabled
    from app.core.nova.growth_agent.providers.google_calendar_transport import (
        GoogleCalendarTransport,
    )

    if not calendar_sync_worker_enabled():
        raise HTTPException(status_code=404, detail="Calendar sync worker disabled")
    org = _org(user, body.organization_id)
    from app.core.nova.growth_agent.calendar_credentials import access_token_provider_for

    # Token provider is wired so injected http clients can authorize; live writes stay hard-off.
    transport = GoogleCalendarTransport(get_access_token=access_token_provider_for(db))
    from app.core.nova.growth_agent import calendar_sync

    results = calendar_sync.process_sync_batch(
        db,
        worker_id=f"owner-tick-{user.user_id[:8]}",
        limit=20,
        transport=transport,
        organization_id=org,
    )
    return {"processed": results, "live": False}


@router.post("/notifications/tick")
def notifications_tick(
    body: OrgIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Process transactional owner notifications via mock adapter. Live email hard-off."""
    from app.core.nova.growth_agent import owner_notifications as on
    from app.core.nova.growth_agent.flags import owner_notification_worker_enabled
    from app.core.nova.growth_agent.providers.mock_email import MockEmailAdapter

    if not owner_notification_worker_enabled():
        raise HTTPException(status_code=404, detail="Owner notification worker disabled")
    _org(user, body.organization_id)
    result = on.process_owner_notifications(
        db,
        worker_id=f"owner-notify-{user.user_id[:8]}",
        limit=20,
        email_adapter=MockEmailAdapter(),
    )
    db.commit()
    result["honesty"] = {"provider_accepted_is_not_inbox_receipt": True}
    result["live"] = False
    return result


@router.get("/notifications")
def list_notifications(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent import owner_notifications as on

    org = _org(user, organization_id)
    return {
        "notifications": on.list_owner_notifications(db, org),
        "honesty": {"provider_accepted_is_not_inbox_receipt": True},
    }


@router.get("/handoffs")
def list_handoffs(
    organization_id: str | None = None,
    status: str | None = Query(default=None),
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent import handoff_queue as hq

    org = _org(user, organization_id)
    return {"handoffs": hq.list_handoffs(db, org, status=status)}


@router.post("/handoffs/{handoff_id}/acknowledge")
def acknowledge_handoff(
    handoff_id: str,
    body: HandoffAckIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent import handoff_queue as hq
    from app.core.nova.growth_agent.errors import GrowthAgentError as GAErr

    org = _org(user, body.organization_id)
    try:
        result = hq.acknowledge_handoff(db, org, handoff_id, user.user_id)
        db.commit()
        return result
    except GAErr as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.as_dict()) from exc


@router.post("/voice/simulator/run")
def voice_simulator_run(
    body: VoiceSimulatorIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-only voice path simulator — never hits Twilio or places calls.

    Accepts either a multi-step ``script`` or a single ``intent``/``utterance`` turn
    (as sent by receptionist.js). Routes through ServiceBackedGrowthVoiceOps →
    real FAQ / lead / availability / booking / notify / handoff services.
    """
    if not voice_simulator_enabled():
        raise HTTPException(
            status_code=404,
            detail="Voice simulator disabled (set NOVA_GROWTH_AGENT_VOICE_SIMULATOR=true)",
        )
    org = _org(user, body.organization_id)
    from uuid import uuid4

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
        # Auto-chain lead capture before book when UI asks to book in one click
        if event_type == "book":
            steps = [
                {
                    "event_type": "capture_lead",
                    "from_number": body.caller_number,
                    "caller_name": "Simulator caller",
                },
                step,
            ]
        elif event_type == "faq_answer":
            steps = [step]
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


def _ensure_simulator_mapping(
    db: Session,
    *,
    org: str,
    called: str,
) -> Any:
    from uuid import uuid4

    from app.core.nova.growth_agent.models import GaVoiceAgentMapping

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
            meta_json={"simulated": True, "max_conversation_turns": 20, "max_call_cost_usd": 0.50},
        )
        db.add(mapping)
        db.flush()
    elif mapping.organization_id != org:
        raise HTTPException(status_code=403, detail="Called number mapped to another tenant")
    return mapping


@router.post("/voice/simulator/continuous")
def voice_simulator_continuous(
    body: VoiceContinuousIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-only continuous two-way SIMULATED conversation with interruption support."""
    if not voice_simulator_enabled():
        raise HTTPException(
            status_code=404,
            detail="Voice simulator disabled (set NOVA_GROWTH_AGENT_VOICE_SIMULATOR=true)",
        )
    if not body.turns and not body.emergency_shutdown:
        raise HTTPException(status_code=400, detail="turns required unless emergency_shutdown")

    org = _org(user, body.organization_id)
    from app.core.nova.growth_agent.voice import simulator as sim
    from app.core.nova.growth_agent.voice.inbound import normalize_e164
    from app.core.nova.growth_agent.voice.ops import ServiceBackedGrowthVoiceOps

    called = normalize_e164(body.called_number)
    _ensure_simulator_mapping(db, org=org, called=called)
    ops = ServiceBackedGrowthVoiceOps(db, actor_user_id=user.user_id)
    url = "https://example.invalid/api/nova/growth-agent/voice/twilio/webhook"

    if body.emergency_shutdown:
        from app.core.nova.growth_agent.voice.inbound import receive_inbound_webhook

        crafted = sim.craft_signed_simulator_webhook(
            url=url,
            to_number=body.called_number,
            from_number=body.caller_number,
            event_type="emergency_shutdown",
            extra={"reason": "owner_api_emergency_shutdown"},
        )
        result = receive_inbound_webhook(
            db,
            url=url,
            params={**crafted["params"], "simulated": True, "reason": "owner_api_emergency_shutdown"},
            signature_header=crafted["signature"],
            auth_token=crafted["auth_token"],
            growth_ops=ops,  # type: ignore[arg-type]
            simulator_mode=True,
        )
        db.commit()
        return {
            "simulated": True,
            "live_phone": False,
            "label": "SIMULATED continuous — emergency shutdown",
            "organization_id": org,
            "outcome": result,
        }

    result = sim.run_continuous_conversation(
        db,
        url=url,
        to_number=body.called_number,
        growth_ops=ops,  # type: ignore[arg-type]
        turns=list(body.turns),
        from_number=body.caller_number,
    )
    db.commit()
    return {
        "simulated": True,
        "live_phone": False,
        "label": "SIMULATED continuous — not proof of live phone operation",
        "organization_id": org,
        **result,
    }


@router.post("/voice/simulator/missed-call")
def voice_simulator_missed_call(
    body: VoiceMissedCallIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-only SIMULATED missed-call recovery (CRM + owner notify; no live callback)."""
    if not voice_simulator_enabled():
        raise HTTPException(
            status_code=404,
            detail="Voice simulator disabled (set NOVA_GROWTH_AGENT_VOICE_SIMULATOR=true)",
        )
    org = _org(user, body.organization_id)
    from app.core.nova.growth_agent.voice import simulator as sim
    from app.core.nova.growth_agent.voice.inbound import normalize_e164
    from app.core.nova.growth_agent.voice.ops import ServiceBackedGrowthVoiceOps

    called = normalize_e164(body.called_number)
    _ensure_simulator_mapping(db, org=org, called=called)
    ops = ServiceBackedGrowthVoiceOps(db, actor_user_id=user.user_id)
    result = sim.simulate_missed_call(
        db,
        url="https://example.invalid/api/nova/growth-agent/voice/twilio/webhook",
        to_number=body.called_number,
        growth_ops=ops,  # type: ignore[arg-type]
        from_number=body.caller_number,
        call_status=body.call_status,
        notes=body.notes,
    )
    db.commit()
    return {
        "simulated": True,
        "live_phone": False,
        "label": "SIMULATED missed-call — not proof of live phone operation",
        "organization_id": org,
        "outcome": result,
    }


class VoiceMediaPlanIn(BaseModel):
    """Owner-only Media Stream plan preview — never opens a live audio socket."""

    organization_id: str | None = None
    call_sid: str = Field(default="SIM-MEDIA-PLAN", max_length=80)
    public_base: str | None = Field(default=None, max_length=400)


@router.post("/voice/media-stream/plan")
def voice_media_stream_plan(
    body: VoiceMediaPlanIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Prepare Twilio Connect/Stream TwiML for inspection. Live connect remains refused."""
    import os

    from app.core.nova.growth_agent.voice.media_transport import (
        build_connect_stream_twiml,
        plan_bidirectional_audio,
        refuse_or_describe_live_connect,
    )

    _org(user, body.organization_id)
    public_base = (body.public_base or os.getenv("AMICOR_PUBLIC_URL") or "").strip()
    if not public_base:
        raise HTTPException(status_code=400, detail="public_base or AMICOR_PUBLIC_URL required")
    plan = plan_bidirectional_audio(public_base=public_base, call_sid=body.call_sid)
    return {
        "simulated": plan.simulated,
        "live_allowed": plan.live_allowed,
        "wss_url": plan.wss_url,
        "twiml": build_connect_stream_twiml(plan),
        "connect_probe": refuse_or_describe_live_connect(),
        "label": "PREPARED Media Stream plan — not a live telephone session",
    }


@router.post("/voice/twilio/media-stream")
async def twilio_media_stream_http_probe(request: Request) -> PlainTextResponse:
    """HTTP probe for Media Stream URL — Twilio upgrades via WebSocket on the same path."""
    from app.core.nova.growth_agent.voice.media_transport import refuse_or_describe_live_connect

    wants_sim = str(request.query_params.get("simulated") or "").lower() in {"1", "true", "yes"}
    if wants_sim and voice_simulator_enabled():
        return PlainTextResponse("Media Stream WebSocket ready (simulator)", status_code=200)
    probe = refuse_or_describe_live_connect()
    return PlainTextResponse(
        probe.get("message") or "Live Media Stream refused",
        status_code=503 if not probe.get("accepted") else 200,
    )


@router.websocket("/voice/twilio/media-stream")
async def twilio_media_stream_ws(websocket: WebSocket) -> None:
    """Bidirectional Twilio Media Streams handler (simulator or fully armed live)."""
    import asyncio
    import json
    import os
    import time
    from uuid import uuid4

    from app.core.nova.growth_agent.errors import GrowthAgentError as GAErr
    from app.core.nova.growth_agent.flags import (
        live_voice_transport_allowed,
        openai_realtime_provider_selected,
    )
    from app.core.nova.growth_agent.models import GaVoiceAgentMapping
    from app.core.nova.growth_agent.voice.inbound import normalize_e164
    from app.core.nova.growth_agent.voice.media_stream_session import (
        create_media_stream_session,
        handle_twilio_stream_event,
        unregister_session,
    )
    from app.core.nova.growth_agent.voice.media_transport import assert_media_stream_accept_allowed
    from app.core.nova.growth_agent.voice.openai_realtime import OpenAIRealtimeBridge
    from app.core.nova.growth_agent.voice.ops import ServiceBackedGrowthVoiceOps
    from app.core.nova.growth_agent.voice.speech import SyntheticSpeechToText, SyntheticTextToSpeech
    from app.db.session import SessionLocal

    query = websocket.query_params
    simulator_mode = str(query.get("simulated") or "").lower() in {"1", "true", "yes"}
    from app.core.nova.growth_agent.voice.runtime_gate import voice_runtime_ready

    if not simulator_mode and not voice_runtime_ready():
        await websocket.close(code=1013, reason="VOICE_RUNTIME_STARTING")
        return
    call_sid = str(query.get("CallSid") or query.get("call_sid") or f"WS-{uuid4().hex[:12]}")
    try:
        assert_media_stream_accept_allowed(simulator_mode=simulator_mode)
    except GAErr as exc:
        await websocket.close(code=1008, reason=exc.code[:120])
        return

    await websocket.accept()
    db = SessionLocal()
    session = None
    bridge: OpenAIRealtimeBridge | None = None
    mapping = None
    live_session_started = False
    try:
        live_realtime = (
            (not simulator_mode)
            and live_voice_transport_allowed()
            and openai_realtime_provider_selected()
        )
        if live_realtime:
            from app.core.nova.growth_agent.voice.inbound import signed_media_stream_authorized
            from app.core.nova.growth_agent.voice.media_stream_session import (
                ROSE_GARDEN_INSTRUCTIONS,
            )
            from app.core.nova.growth_agent.voice.media_transport import parse_twilio_stream_start

            start_message: dict[str, Any] | None = None
            while start_message is None:
                raw = await websocket.receive_text()
                try:
                    incoming = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                event = str(incoming.get("event") or "")
                if event == "connected":
                    continue
                if event == "start":
                    start_message = incoming
                    break
                if event == "stop":
                    return
            identity = parse_twilio_stream_start(start_message)
            if not identity["format_ok"] or not identity["call_sid"] or not identity["stream_sid"]:
                await websocket.close(code=1008, reason="VOICE_MEDIA_FORMAT")
                return
            called = normalize_e164(str(identity["to_number"]))
            caller_phone = normalize_e164(str(identity["from_number"]))
            call_sid = str(identity["call_sid"])
            mapping = (
                db.query(GaVoiceAgentMapping)
                .filter_by(provider="twilio", external_number=called)
                .one_or_none()
                if called
                else None
            )
            if mapping is None:
                await websocket.close(code=1008, reason="VOICE_UNKNOWN_NUMBER")
                return
            if not signed_media_stream_authorized(db, call_sid):
                await websocket.close(code=1008, reason="VOICE_STREAM_UNSIGNED")
                return

            ops = ServiceBackedGrowthVoiceOps(db)
            session = create_media_stream_session(
                db,
                mapping=mapping,
                growth_ops=ops,  # type: ignore[arg-type]
                stt=SyntheticSpeechToText(),
                tts=SyntheticTextToSpeech(),
                call_sid=call_sid,
                stream_sid=str(identity["stream_sid"]),
                simulated=False,
            )
            live_session_started = True
            bridge = OpenAIRealtimeBridge(
                instructions=ROSE_GARDEN_INSTRUCTIONS,
                simulated=False,
                voice=str(os.getenv("NOVA_GA_OPENAI_REALTIME_VOICE") or "marin"),
            )
            bridge.stream_sid = session.stream_sid
            await asyncio.to_thread(bridge.connect)
            started = time.monotonic()
            max_seconds = min(120, int((mapping.meta_json or {}).get("max_call_seconds") or 120))

            async def _pump_realtime_outbound() -> None:
                assert bridge is not None
                while not session.closed:
                    if mapping.kill_switch or (time.monotonic() - started) > max_seconds:
                        session.emergency_shutdown("duration_or_kill_switch")
                        db.commit()
                        break
                    try:
                        raw_oai = await asyncio.to_thread(bridge.socket.recv, 0.25)  # type: ignore[union-attr]
                    except Exception:  # noqa: BLE001 — timeout / empty
                        await asyncio.sleep(0.01)
                        continue
                    for frame in bridge.on_realtime_message(raw_oai):
                        await websocket.send_text(json.dumps(frame))
                    try:
                        oai_message = json.loads(raw_oai)
                    except json.JSONDecodeError:
                        oai_message = {}
                    from app.core.nova.growth_agent.voice.openai_realtime import (
                        caller_transcript_from_realtime,
                    )

                    transcript = caller_transcript_from_realtime(oai_message)
                    if transcript:
                        ops.capture_live_inquiry(
                            organization_id=mapping.organization_id,
                            phone=caller_phone or None,
                            name=None,
                            notes=transcript[:500],
                            call_sid=call_sid,
                        )
                        db.commit()

            pump_task = asyncio.create_task(_pump_realtime_outbound())
            try:
                while not session.closed:
                    raw = await websocket.receive_text()
                    try:
                        message = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    event = str(message.get("event") or "")
                    if event == "media":
                        if mapping.kill_switch:
                            session.emergency_shutdown("kill_switch")
                            db.commit()
                            break
                        session.assert_within_ceilings()
                        media = message.get("media") or {}
                        track = str(media.get("track") or "inbound")
                        if track not in {"inbound", "inbound_track", ""}:
                            continue
                        payload = str(media.get("payload") or "")
                        if payload:
                            await asyncio.to_thread(bridge.on_twilio_media, payload)
                    elif event == "stop":
                        session.closed = True
                        break
                    db.commit()
            finally:
                pump_task.cancel()
                try:
                    await pump_task
                except Exception:  # noqa: BLE001
                    pass
                bridge.close()
            return

        called = normalize_e164(str(query.get("To") or query.get("called_number") or ""))
        mapping = None
        if called:
            mapping = (
                db.query(GaVoiceAgentMapping)
                .filter_by(provider="twilio", external_number=called)
                .one_or_none()
            )
        if mapping is None:
            if not simulator_mode:
                await websocket.close(code=1008, reason="VOICE_UNKNOWN_NUMBER")
                return
            org = str(query.get("organization_id") or "simulator-org")
            mapping = GaVoiceAgentMapping(
                id=uuid4().hex,
                organization_id=org,
                provider="twilio",
                external_number=called or f"+1555{uuid4().hex[:7]}",
                agent_label="media-stream-simulator",
                active=True,
                kill_switch=False,
                daily_call_limit=100,
                meta_json={"simulated": True},
            )
            db.add(mapping)
            db.flush()

        ops = ServiceBackedGrowthVoiceOps(db)
        stream_sid = f"MZ{uuid4().hex[:16]}"
        session = create_media_stream_session(
            db,
            mapping=mapping,
            growth_ops=ops,  # type: ignore[arg-type]
            stt=SyntheticSpeechToText(),
            tts=SyntheticTextToSpeech(),
            call_sid=call_sid,
            stream_sid=stream_sid,
            simulated=simulator_mode,
        )

        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                continue
            frames = handle_twilio_stream_event(session, message)
            db.commit()
            for frame in frames:
                await websocket.send_text(json.dumps(frame.payload))
            if session.closed:
                break
    except WebSocketDisconnect:
        pass
    except GAErr as exc:
        try:
            await websocket.close(code=1008, reason=str(exc.code)[:120])
        except Exception:  # noqa: BLE001
            pass
    finally:
        if bridge is not None:
            try:
                bridge.close()
            except Exception:  # noqa: BLE001
                pass
        if session is not None:
            unregister_session(session)
        if live_session_started and mapping is not None:
            try:
                mapping.kill_switch = True
                db.commit()
            except Exception:  # noqa: BLE001
                pass
        db.close()


class VoiceSyntheticDuplexIn(BaseModel):
    organization_id: str | None = None
    called_number: str = Field(min_length=3, max_length=40)
    utterances: list[str] = Field(default_factory=list, max_length=40)
    interrupt_on: list[int] = Field(default_factory=list)
    simulated: bool = True


@router.post("/voice/simulator/synthetic-duplex")
def voice_simulator_synthetic_duplex(
    body: VoiceSyntheticDuplexIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-only offline duplex acceptance using synthetic telephone audio."""
    if not voice_simulator_enabled():
        raise HTTPException(status_code=404, detail="Voice simulator disabled")
    org = _org(user, body.organization_id)
    from app.core.nova.growth_agent.voice.inbound import normalize_e164
    from app.core.nova.growth_agent.voice.media_stream_session import run_synthetic_duplex_call
    from app.core.nova.growth_agent.voice.ops import ServiceBackedGrowthVoiceOps
    from app.core.nova.growth_agent.voice.speech import SyntheticSpeechToText, SyntheticTextToSpeech

    called = normalize_e164(body.called_number)
    mapping = _ensure_simulator_mapping(db, org=org, called=called)
    result = run_synthetic_duplex_call(
        db,
        mapping=mapping,
        growth_ops=ServiceBackedGrowthVoiceOps(db, actor_user_id=user.user_id),  # type: ignore[arg-type]
        stt=SyntheticSpeechToText(),
        tts=SyntheticTextToSpeech(),
        utterances=list(body.utterances),
        interrupt_on=set(body.interrupt_on or []),
    )
    db.commit()
    return {
        "simulated": True,
        "live_phone": False,
        "label": "SYNTHETIC duplex Media Stream — not a live telephone call",
        "organization_id": org,
        **result,
    }


@router.post("/voice/twilio/stream-status")
async def twilio_stream_status(request: Request) -> dict[str, Any]:
    """Accept Twilio stream status callbacks without enabling live audio."""
    form = {str(k): str(v) for k, v in (await request.form()).items()}
    return {
        "accepted": True,
        "live_audio": False,
        "simulated": True,
        "call_sid": form.get("CallSid") or form.get("call_sid"),
        "stream_event": form.get("StreamEvent") or form.get("event"),
    }


@router.post("/voice/twilio/webhook")
async def twilio_voice_webhook(request: Request, db: Session = Depends(get_db)) -> PlainTextResponse:
    """Twilio inbound webhook. Live Connect Stream when change-control + arm gates pass."""
    import os

    from app.core.nova.growth_agent.errors import GrowthAgentError as GAErr
    from app.core.nova.growth_agent.flags import live_voice_transport_allowed
    from app.core.nova.growth_agent.voice.inbound import (
        extract_call_sid,
        extract_event_id,
        find_webhook_event,
        receive_inbound_webhook,
        record_webhook_event,
        resolve_tenant_from_called_number,
        assert_mapping_allows_inbound,
    )
    from app.core.nova.growth_agent.voice.live_controls import (
        reserve_attempt_budget,
        test_controls_enabled,
    )
    from app.core.nova.growth_agent.voice.media_transport import (
        build_connect_stream_twiml,
        plan_bidirectional_audio,
    )
    from app.core.nova.growth_agent.voice.twilio_signature import (
        public_request_url,
        validate_twilio_signature,
    )

    form = {str(k): str(v) for k, v in (await request.form()).items()}
    signature = request.headers.get("X-Twilio-Signature", "")
    # Twilio signs the public URL (scheme/host as seen by Twilio), not the internal proxy URL.
    url = public_request_url(
        request_url=str(request.url),
        headers={k: v for k, v in request.headers.items()},
    )
    auth_token = str(os.getenv("TWILIO_AUTH_TOKEN") or "").strip() or None
    # Public webhook: never honor unsigned simulation shortcuts. Simulator mode only
    # when the voice simulator flag is on AND the caller already presents a signature
    # that will be validated (owner-labeled helpers use SIMULATOR_AUTH).
    wants_sim = str(form.get("simulated") or "").lower() in {"1", "true", "yes"}
    simulator_mode = bool(wants_sim and voice_simulator_enabled() and signature)
    if wants_sim and not voice_simulator_enabled():
        return PlainTextResponse(
            '<?xml version="1.0" encoding="UTF-8"?><Response><Reject/></Response>',
            media_type="application/xml",
            status_code=403,
        )

    # Change-controlled live path: Connect → Media Streams only while the test window is open.
    if live_voice_transport_allowed() and not simulator_mode:
        if not live_voice_transport_allowed():
            return PlainTextResponse(
                '<?xml version="1.0" encoding="UTF-8"?><Response>'
                "<Say>Live voice is not armed.</Say><Reject/></Response>",
                media_type="application/xml",
                status_code=503,
            )
        try:
            validate_twilio_signature(
                url=url,
                params=form,
                signature_header=signature,
                auth_token=auth_token,
                simulator_mode=False,
            )
            called = form.get("To") or form.get("called_number") or ""
            mapping = resolve_tenant_from_called_number(
                db, provider="twilio", called_number=str(called)
            )
            if mapping is None:
                raise GAErr("VOICE_UNKNOWN_NUMBER", "Called number is not mapped", http_status=404)
            caller_phone = form.get("From") or form.get("caller_phone")
            call_sid = extract_call_sid(form)
            event_id = extract_event_id("twilio", form)
            existing = find_webhook_event(db, provider="twilio", event_id=event_id)
            if existing is not None:
                # Duplicate callback: re-issue Connect so Twilio can recover the stream.
                public_base = str(os.getenv("AMICOR_PUBLIC_URL") or "").strip()
                plan = plan_bidirectional_audio(public_base=public_base, call_sid=call_sid)
                twiml = build_connect_stream_twiml(
                    plan,
                    parameters={
                        "From": str(caller_phone or ""),
                        "To": str(called),
                    },
                )
                return PlainTextResponse(twiml, media_type="application/xml")
            assert_mapping_allows_inbound(
                mapping, db, caller_number=str(caller_phone) if caller_phone else None
            )
            record_webhook_event(
                db,
                organization_id=mapping.organization_id,
                provider="twilio",
                event_id=event_id,
                event_type="media_stream_connect",
                call_sid=call_sid,
                payload=form,
                signature_valid=True,
            )
            if test_controls_enabled(mapping):
                reserve_attempt_budget(
                    db,
                    organization_id=mapping.organization_id,
                    call_sid=call_sid,
                    mapping=mapping,
                )
            public_base = str(os.getenv("AMICOR_PUBLIC_URL") or "").strip()
            plan = plan_bidirectional_audio(public_base=public_base, call_sid=call_sid)
            twiml = build_connect_stream_twiml(
                plan,
                parameters={
                    "From": str(caller_phone or ""),
                    "To": str(called),
                },
            )
            db.commit()
            return PlainTextResponse(twiml, media_type="application/xml")
        except GAErr as exc:
            db.rollback()
            import logging

            logging.getLogger("amicor.nova.growth_agent.voice").warning(
                "voice webhook refused code=%s status=%s",
                exc.code,
                int(exc.http_status or 403),
            )
            return PlainTextResponse(
                f'<?xml version="1.0" encoding="UTF-8"?><Response>'
                f"<Say>{exc.message}</Say><Reject/></Response>",
                media_type="application/xml",
                status_code=int(exc.http_status or 403),
            )

    class _RejectOps:
        def faq_answer(self, *, organization_id: str, question: str) -> dict[str, Any]:
            return {
                "answer": "Receptionist is in simulation-only mode.",
                "organization_id": organization_id,
                "question": question,
                "live": False,
            }

        def capture_lead(
            self,
            *,
            organization_id: str,
            phone: str | None,
            name: str | None,
            notes: str | None,
        ) -> dict[str, Any]:
            raise GAErr("VOICE_LIVE_DISABLED", "Live lead capture via phone is disabled", http_status=503)

        def check_availability(
            self, *, organization_id: str, service_code: str | None
        ) -> dict[str, Any]:
            raise GAErr("VOICE_LIVE_DISABLED", "Live availability via phone is disabled", http_status=503)

        def book(
            self,
            *,
            organization_id: str,
            contact_id: str | None,
            service_code: str,
            slot_start: str,
        ) -> dict[str, Any]:
            raise GAErr("VOICE_LIVE_DISABLED", "Live booking via phone is disabled", http_status=503)

        def reschedule(
            self, *, organization_id: str, appointment_id: str, slot_start: str
        ) -> dict[str, Any]:
            raise GAErr("VOICE_LIVE_DISABLED", "Live reschedule via phone is disabled", http_status=503)

        def cancel(self, *, organization_id: str, appointment_id: str) -> dict[str, Any]:
            raise GAErr("VOICE_LIVE_DISABLED", "Live cancel via phone is disabled", http_status=503)

        def create_handoff(
            self,
            *,
            organization_id: str,
            contact_id: str | None,
            reason: str,
            summary: str,
        ) -> dict[str, Any]:
            from app.core.nova.growth_agent import handoff_queue as hq

            row = hq.create_handoff(
                db,
                org_id=organization_id,
                reason=reason or "inbound_voice_escalation",
                summary=summary or "Inbound voice requested human help (live calling still disabled)",
                channel="voice",
                contact_id=contact_id,
            )
            db.flush()
            return row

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
    except GAErr as exc:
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
