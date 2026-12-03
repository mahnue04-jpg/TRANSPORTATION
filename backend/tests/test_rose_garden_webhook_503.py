"""Reproduce the 2026-12-03 15:59:50 UTC Rose Garden HTTP 503.

The signed inbound webhook returned 503 in 13ms because the mapping kill switch
was still on. REAL_VOICE stays false. An open controlled window may clear that
stale switch for its first attempt and must return Connect Stream TwiML.
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

os.environ.setdefault("NOVA_GROWTH_AGENT_ENABLED", "true")

from app.core.nova.growth_agent.flags import REAL_VOICE
from app.core.nova.growth_agent.models import GaVoiceAgentMapping
from app.core.nova.growth_agent.receptionist_router import twilio_voice_webhook
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.models import GaContact, GaOwnerNotification
from app.core.nova.growth_agent.voice.inbound import signed_media_stream_authorized
from app.core.nova.growth_agent.voice.live_controls import reserve_attempt_budget
from app.core.nova.growth_agent.voice.media_transport import (
    parse_twilio_stream_start,
    plan_bidirectional_audio,
)
from app.core.nova.growth_agent.voice.ops import ServiceBackedGrowthVoiceOps
from app.core.nova.growth_agent.voice.media_stream_session import (
    ROSE_GARDEN_GREETING,
    ROSE_GARDEN_INSTRUCTIONS,
)
from app.core.nova.growth_agent.voice.openai_realtime import (
    OpenAIRealtimeBridge,
    build_session_update,
    realtime_connect_headers,
    realtime_delta_to_twilio_media,
    twilio_media_to_realtime_append,
)
from app.core.nova.growth_agent.voice.twilio_signature import compute_twilio_signature
from app.db.session import Base
from app.helpers import uuid4

PUBLIC = "https://nova-receptionist-staging-h799.onrender.com"
WEBHOOK_PATH = "/api/nova/growth-agent/voice/twilio/webhook"
WEBHOOK_URL = PUBLIC + WEBHOOK_PATH
TOKEN = "rose-garden-test-token"
KILL_SWITCH_BODY = (
    '<?xml version="1.0" encoding="UTF-8"?><Response>'
    "<Say>Voice receptionist kill switch is on</Say><Reject/></Response>"
)


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    ensure_growth_agent_schema(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def _deployed_window(monkeypatch, *, open_window: bool):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_ENABLED", "true")
    monkeypatch.setenv("NOVA_GA_VOICE_TEST_CONTROLS_ENABLED", "true")
    monkeypatch.setenv("NOVA_GA_VOICE_TEST_MAX_CALL_SECONDS", "120")
    monkeypatch.setenv("NOVA_GA_VOICE_TEST_MAX_ATTEMPTS_24H", "1")
    monkeypatch.setenv("NOVA_GA_VOICE_MAX_CONCURRENT_CALLS", "1")
    monkeypatch.setenv("NOVA_GA_VOICE_ALLOWED_CALLERS", "+16128070683")
    monkeypatch.setenv("TWILIO_FROM_NUMBER", "+17633437114")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("AMICOR_PUBLIC_URL", PUBLIC)
    monkeypatch.setenv("NOVA_GA_CONVERSATIONAL_AI_PROVIDER", "openai_realtime")
    if open_window:
        expires = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        monkeypatch.setenv("NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED", "true")
        monkeypatch.setenv("NOVA_GA_LIVE_VOICE_ARM", "true")
        monkeypatch.setenv("NOVA_GA_CONVERSATIONAL_AI_HTTP_ENABLED", "true")
        monkeypatch.setenv("NOVA_GA_VOICE_TEST_WINDOW_EXPIRES_AT", expires)
    else:
        monkeypatch.delenv("NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED", raising=False)
        monkeypatch.delenv("NOVA_GA_LIVE_VOICE_ARM", raising=False)
        monkeypatch.delenv("NOVA_GA_VOICE_TEST_WINDOW_EXPIRES_AT", raising=False)


def _mapping(db, *, kill_switch: bool) -> GaVoiceAgentMapping:
    row = GaVoiceAgentMapping(
        id=uuid4(),
        organization_id="rose-garden",
        provider="twilio",
        external_number="+17633437114",
        agent_label="rose-garden",
        active=True,
        kill_switch=kill_switch,
        daily_call_limit=1,
        meta_json={
            "allowed_callers": ["+15551111111", "+16128070683"],
            "authorized_callers": ["+15552222222"],
            "max_call_seconds": 300,
            "max_attempts_24h": 2,
            "live_test_controls": True,
        },
    )
    db.add(row)
    db.flush()
    return row


def _post(db, *, call_sid: str):
    params = {
        "CallSid": call_sid,
        "AccountSid": "ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
        "From": "+16128070683",
        "To": "+17633437114",
        "CallStatus": "ringing",
        "Direction": "inbound",
        "ApiVersion": "2010-04-01",
    }
    signature = compute_twilio_signature(url=WEBHOOK_URL, params=params, auth_token=TOKEN)
    body = urlencode(params).encode()

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "https",
        "path": WEBHOOK_PATH,
        "raw_path": WEBHOOK_PATH.encode(),
        "query_string": b"",
        "headers": [
            (b"host", b"nova-receptionist-staging-h799.onrender.com"),
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode()),
            (b"x-twilio-signature", signature.encode()),
        ],
        "client": ("54.158.78.238", 0),
        "server": ("nova-receptionist-staging-h799.onrender.com", 443),
    }
    request = Request(scope, receive)
    response = asyncio.run(twilio_voice_webhook(request, db))
    payload = response.body.decode() if isinstance(response.body, bytes) else str(response.body)
    return response.status_code, payload


def test_closed_window_kill_switch_is_the_503_body(db, monkeypatch):
    _deployed_window(monkeypatch, open_window=False)
    _mapping(db, kill_switch=True)
    status, body = _post(db, call_sid="CA503closed")
    assert status == 503
    assert body == KILL_SWITCH_BODY
    assert REAL_VOICE is False


def test_open_window_stale_kill_switch_returns_bidirectional_twiml(db, monkeypatch):
    _deployed_window(monkeypatch, open_window=True)
    mapping = _mapping(db, kill_switch=True)
    status, body = _post(db, call_sid="CA503open")
    assert status == 200
    assert "<Connect>" in body
    assert "<Stream" in body
    assert 'track="inbound_track"' in body
    assert "both_tracks" not in body
    assert "outbound_track" not in body
    assert "?" not in body.split("url=\"", 1)[1].split("\"", 1)[0]
    assert 'name="CallSid" value="CA503open"' in body
    assert "wss://nova-receptionist-staging-h799.onrender.com/api/nova/growth-agent/voice/twilio/media-stream" in body
    assert mapping.kill_switch is False
    assert mapping.meta_json["allowed_callers"] == ["+16128070683"]
    assert "authorized_callers" not in mapping.meta_json
    assert REAL_VOICE is False


def test_second_attempt_stays_shut_after_the_window_accepts_one_call(db, monkeypatch):
    _deployed_window(monkeypatch, open_window=True)
    mapping = _mapping(db, kill_switch=True)
    first_status, first_body = _post(db, call_sid="CAfirst")
    assert first_status == 200
    assert "<Connect>" in first_body
    mapping.kill_switch = True
    db.flush()
    second_status, second_body = _post(db, call_sid="CAsecond")
    assert second_status == 503
    assert second_body == KILL_SWITCH_BODY


def test_realtime_greeting_is_armed_while_real_voice_stays_false(monkeypatch):
    _deployed_window(monkeypatch, open_window=True)
    update = build_session_update(instructions=ROSE_GARDEN_INSTRUCTIONS, voice="marin")
    assert ROSE_GARDEN_GREETING in update["session"]["instructions"]
    assert update["session"]["audio"]["input"]["format"]["type"] == "audio/pcmu"
    assert update["session"]["audio"]["output"]["format"]["type"] == "audio/pcmu"
    bridge = OpenAIRealtimeBridge(instructions=ROSE_GARDEN_INSTRUCTIONS, simulated=False, api_key="test")
    bridge.assert_connect_allowed()
    headers = realtime_connect_headers("test")
    assert "OpenAI-Beta" not in headers
    assert headers["Authorization"] == "Bearer test"
    assert update["session"]["audio"]["input"]["turn_detection"]["type"] == "server_vad"
    bridge.stream_sid = "MZstream"
    clear_frames = bridge.on_realtime_message(
        '{"type":"input_audio_buffer.speech_started"}'
    )
    assert clear_frames == [{"event": "clear", "streamSid": "MZstream"}]
    media = bridge.on_realtime_message(
        '{"type":"response.output_audio.delta","delta":"AAAA"}'
    )
    assert media[0]["event"] == "media"
    assert media[0]["streamSid"] == "MZstream"
    assert media[0]["media"]["payload"] == "AAAA"
    appended = twilio_media_to_realtime_append("AAAA")
    assert appended == {"type": "input_audio_buffer.append", "audio": "AAAA"}
    echoed = realtime_delta_to_twilio_media(stream_sid="MZstream", payload_b64="AAAA")
    assert echoed["media"]["payload"] == "AAAA"
    assert REAL_VOICE is False


def test_prior_window_attempt_does_not_consume_the_new_window(db, monkeypatch):
    _deployed_window(monkeypatch, open_window=False)
    mapping = _mapping(db, kill_switch=False)
    reserve_attempt_budget(db, organization_id=mapping.organization_id, call_sid="CAold", mapping=mapping)
    db.flush()
    _deployed_window(monkeypatch, open_window=True)
    mapping.kill_switch = True
    db.flush()
    status, body = _post(db, call_sid="CAnewwindow")
    assert status == 200
    assert "<Connect>" in body
    assert signed_media_stream_authorized(db, "CAnewwindow") is True
    assert signed_media_stream_authorized(db, "CAmissing") is False


def test_connect_stream_rejects_both_tracks_and_outbound_track():
    for track in ("both_tracks", "outbound_track", ""):
        with pytest.raises(GrowthAgentError) as exc:
            plan_bidirectional_audio(
                public_base="https://nova-receptionist-staging-h799.onrender.com",
                call_sid="CAtrack",
                track=track,
            )
        assert exc.value.code == "VOICE_STREAM_TRACK_INVALID"


def test_stream_start_requires_pcmu_8khz_and_carries_call_identity():
    parsed = parse_twilio_stream_start(
        {
            "event": "start",
            "streamSid": "MZouter",
            "start": {
                "streamSid": "MZinner",
                "callSid": "CAstart",
                "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1},
                "customParameters": {"To": "+17633437114", "From": "+16128070683"},
            },
        }
    )
    assert parsed["format_ok"] is True
    assert parsed["call_sid"] == "CAstart"
    assert parsed["stream_sid"] == "MZinner"
    assert parsed["to_number"].endswith("7114")
    assert parsed["from_number"].endswith("0683")
    rejected = parse_twilio_stream_start(
        {
            "event": "start",
            "start": {
                "callSid": "CAbad",
                "streamSid": "MZbad",
                "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 16000, "channels": 1},
            },
        }
    )
    assert rejected["format_ok"] is False


def test_live_inquiry_persists_contact_and_queues_owner_notice(db):
    ops = ServiceBackedGrowthVoiceOps(db)
    captured = ops.capture_live_inquiry(
        organization_id="rose-garden",
        phone="+16128070683",
        name="Rose Caller",
        notes="Asking about a visit tomorrow",
        call_sid="CAinquiry",
    )
    db.commit()
    assert captured["owner_notification_queued"] is True
    contact = db.query(GaContact).filter_by(organization_id="rose-garden").one()
    assert contact.display_name == "Rose Caller"
    assert "Asking about a visit tomorrow" in (contact.notes or "")
    notice = db.query(GaOwnerNotification).one()
    assert notice.event_type == "voice_inquiry"
    assert notice.provider == "mock_email"
    assert "Asking about a visit" in str(notice.payload_redacted_json.get("inquiry"))
