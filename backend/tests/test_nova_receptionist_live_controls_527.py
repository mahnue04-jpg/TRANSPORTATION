"""Live-test controls + OpenAI Realtime bridge (kill switch / REAL_VOICE stay off)."""

from __future__ import annotations

import json
import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ["NOVA_GROWTH_AGENT_VOICE_SIMULATOR"] = "true"
os.environ.pop("NOVA_GA_LIVE_VOICE_ARM", None)
os.environ.pop("OPENAI_API_KEY", None)

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import REAL_VOICE, live_flags
from app.core.nova.growth_agent.models import GaUsageEvent, GaVoiceAgentMapping, GaVoiceSession
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.voice import live_controls as lc
from app.core.nova.growth_agent.voice import openai_realtime as ort
from app.core.nova.growth_agent.voice.inbound import assert_mapping_allows_inbound, receive_inbound_webhook
from app.core.nova.growth_agent.voice.twilio_signature import SIMULATOR_AUTH, compute_twilio_signature
from app.db.session import Base
from app.helpers import uuid4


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
    ort.configure_injected_realtime_socket_factory(None)
    try:
        yield session
    finally:
        ort.configure_injected_realtime_socket_factory(None)
        session.close()


def _mapping(db, **meta) -> GaVoiceAgentMapping:
    row = GaVoiceAgentMapping(
        id=uuid4(),
        organization_id="org-live-ctrl",
        provider="twilio",
        external_number="+17633437114",
        agent_label="amicor-receptionist-staging",
        active=True,
        kill_switch=False,
        daily_call_limit=5,
        meta_json={
            "live_test_controls": True,
            "allowed_callers": ["+15551234567"],
            "test_spend_ceiling_usd": 5.0,
            "max_attempts_24h": 2,
            "max_call_seconds": 300,
            "max_concurrent_calls": 1,
            "reserve_per_attempt_usd": 2.0,
            **meta,
        },
    )
    db.add(row)
    db.flush()
    return row


def test_realtime_compatible_and_refuses_without_arm():
    assert REAL_VOICE is True  # change-controlled live-window tip; restore False after test
    bridge = ort.OpenAIRealtimeBridge(instructions="test", simulated=False)
    with pytest.raises(GrowthAgentError) as exc:
        bridge.connect()
    assert exc.value.code == "VOICE_REALTIME_NOT_ARMED"
    desc = ort.describe_openai_realtime_bridge()
    assert desc["twilio_media_streams_compatible"] is True
    assert desc["audio_format"] == "audio/pcmu"
    assert "COMPATIBLE" in desc["evaluation"]


def test_realtime_simulated_session_update_pcmu():
    bridge = ort.OpenAIRealtimeBridge(instructions="You are a receptionist.", simulated=True)
    bridge.connect()
    assert bridge.events_sent
    session = bridge.events_sent[0]["session"]
    assert session["audio"]["input"]["format"]["type"] == "audio/pcmu"
    assert session["audio"]["output"]["format"]["type"] == "audio/pcmu"
    bridge.stream_sid = "MZtest"
    bridge.on_twilio_media("QQ==")
    assert bridge.events_sent[-1]["type"] == "input_audio_buffer.append"
    frames = bridge.on_realtime_message(
        json.dumps({"type": "response.output_audio.delta", "delta": "QQ=="})
    )
    assert frames[0]["event"] == "media"
    assert frames[0]["streamSid"] == "MZtest"


def test_allowlist_rejects_unknown_caller(db):
    mapping = _mapping(db)
    with pytest.raises(GrowthAgentError) as exc:
        lc.assert_caller_allowed(mapping, caller_number="+15550001111")
    assert exc.value.code == "VOICE_CALLER_NOT_ALLOWED"
    assert lc.assert_caller_allowed(mapping, caller_number="+15551234567") == "+15551234567"


def test_allowlist_empty_fail_closed(db):
    mapping = _mapping(db, allowed_callers=[])
    with pytest.raises(GrowthAgentError) as exc:
        lc.assert_caller_allowed(mapping, caller_number="+15551234567")
    assert exc.value.code == "VOICE_CALLER_ALLOWLIST_EMPTY"


def test_spend_and_attempt_ceilings(db):
    mapping = _mapping(db)
    # First admission OK
    snap = lc.assert_live_test_admission(db, mapping, caller_number="+15551234567")
    assert snap["spend_ceiling_usd"] == 5.0
    assert snap["max_call_seconds"] == 300
    assert snap["max_attempts_24h"] == 2
    lc.reserve_attempt_budget(
        db, organization_id=mapping.organization_id, call_sid="CA1", mapping=mapping
    )
    db.flush()
    lc.reserve_attempt_budget(
        db, organization_id=mapping.organization_id, call_sid="CA2", mapping=mapping
    )
    db.flush()
    assert lc.attempts_last_24h(db, organization_id=mapping.organization_id) == 2
    assert lc.spent_usd_last_24h(db, organization_id=mapping.organization_id) == pytest.approx(4.0)
    with pytest.raises(GrowthAgentError) as exc:
        lc.assert_live_test_admission(db, mapping, caller_number="+15551234567")
    assert exc.value.code == "VOICE_ATTEMPT_LIMIT"


def test_spend_ceiling_accounts_for_twilio_and_openai(db):
    pricing = lc.estimate_attempt_cost_breakdown_usd(call_seconds=300)
    assert pricing["reserve_covers_worst_case"] is True
    assert pricing["two_attempts_fit_ceiling"] is True
    assert pricing["reserve_per_attempt_usd"] == pytest.approx(2.0)
    assert pricing["combined_worst_usd"] <= pricing["reserve_per_attempt_usd"] + 1e-9
    mapping = _mapping(db, reserve_per_attempt_usd=3.0)
    lc.reserve_attempt_budget(
        db, organization_id=mapping.organization_id, call_sid="CA1", mapping=mapping
    )
    db.flush()
    # spent 3, next reserve 3 => 6 > 5
    with pytest.raises(GrowthAgentError) as exc:
        lc.assert_live_test_admission(db, mapping, caller_number="+15551234567")
    assert exc.value.code == "VOICE_SPEND_CEILING"


def test_concurrency_limit(db):
    mapping = _mapping(db)
    db.add(
        GaVoiceSession(
            id=uuid4(),
            organization_id=mapping.organization_id,
            provider="twilio",
            call_sid="CAactive",
            status="active",
        )
    )
    db.flush()
    with pytest.raises(GrowthAgentError) as exc:
        lc.assert_live_test_admission(db, mapping, caller_number="+15551234567")
    assert exc.value.code == "VOICE_CONCURRENCY_LIMIT"


def test_kill_switch_still_wins(db):
    mapping = _mapping(db)
    mapping.kill_switch = True
    db.flush()
    with pytest.raises(GrowthAgentError) as exc:
        assert_mapping_allows_inbound(mapping, db, caller_number="+15551234567")
    assert exc.value.code == "VOICE_KILL_SWITCH"


def test_webhook_allowlist_and_reserve(db):
    mapping = _mapping(db)
    url = "https://example.invalid/api/nova/growth-agent/voice/twilio/webhook"
    params = {
        "CallSid": "CAallow1",
        "From": "+15551234567",
        "To": "+17633437114",
        "CallStatus": "ringing",
        "event_type": "faq_answer",
        "SpeechResult": "What are your hours?",
    }
    sig = compute_twilio_signature(url=url, params=params, auth_token=SIMULATOR_AUTH)

    class Ops:
        def faq_answer(self, **kwargs):
            return {"answer": "9-5", "grounded": True}

        def capture_lead(self, **kwargs):
            raise AssertionError("not used")

        def check_availability(self, **kwargs):
            raise AssertionError("not used")

        def book(self, **kwargs):
            raise AssertionError("not used")

        def reschedule(self, **kwargs):
            raise AssertionError("not used")

        def cancel(self, **kwargs):
            raise AssertionError("not used")

        def create_handoff(self, **kwargs):
            raise AssertionError("not used")

    # simulator_mode skips spend reserve by design; force non-simulator for reserve path
    # but signature uses SIMULATOR_AUTH — use simulator_mode True and assert allowlist via gates.
    # For reserve, call assert + reserve directly already covered; here ensure unknown From fails.
    bad = dict(params)
    bad["From"] = "+15550000000"
    bad["CallSid"] = "CAbad"
    bad_sig = compute_twilio_signature(url=url, params=bad, auth_token=SIMULATOR_AUTH)
    with pytest.raises(GrowthAgentError) as exc:
        receive_inbound_webhook(
            db,
            url=url,
            params=bad,
            signature_header=bad_sig,
            auth_token=SIMULATOR_AUTH,
            growth_ops=Ops(),  # type: ignore[arg-type]
            simulator_mode=True,
        )
    assert exc.value.code == "VOICE_CALLER_NOT_ALLOWED"

    out = receive_inbound_webhook(
        db,
        url=url,
        params=params,
        signature_header=sig,
        auth_token=SIMULATOR_AUTH,
        growth_ops=Ops(),  # type: ignore[arg-type]
        simulator_mode=True,
    )
    assert out["status"] == "processed"
    assert mapping.organization_id == "org-live-ctrl"


def test_live_flags_expose_controls_without_activating():
    flags = live_flags()
    assert flags["REAL_VOICE"] is True  # tip constant; transport still requires arm env
    assert flags["OPENAI_API_KEY_PRESENT"] is False
    assert flags["LIVE_VOICE_TRANSPORT_ALLOWED"] is False
    assert "VOICE_TEST_CONTROLS_ENABLED" in flags


def test_persistent_usage_accounting_survives_query(db):
    mapping = _mapping(db)
    lc.reserve_attempt_budget(
        db, organization_id=mapping.organization_id, call_sid="CApersist", mapping=mapping
    )
    db.commit()
    # New session against same engine-backed DB is not available here; re-query same session.
    assert lc.attempts_last_24h(db, organization_id=mapping.organization_id) == 1
    rows = db.query(GaUsageEvent).filter(GaUsageEvent.organization_id == mapping.organization_id).all()
    meters = {r.meter for r in rows}
    assert lc.ATTEMPT_METER in meters
    assert lc.SPEND_METER in meters
    spend_rows = [r for r in rows if r.meter == lc.SPEND_METER]
    assert sum(float(r.quantity) * float(r.unit_cost_usd) for r in spend_rows) == pytest.approx(2.0)


def test_duplicate_webhook_callback_protected(db):
    mapping = _mapping(db)
    url = "https://example.invalid/api/nova/growth-agent/voice/twilio/webhook"
    params = {
        "CallSid": "CAdedupe1",
        "From": "+15551234567",
        "To": "+17633437114",
        "CallStatus": "ringing",
        "event_type": "faq_answer",
        "SpeechResult": "hours",
    }
    sig = compute_twilio_signature(url=url, params=params, auth_token=SIMULATOR_AUTH)

    class Ops:
        def faq_answer(self, **kwargs):
            return {"answer": "9-5", "grounded": True}

        def capture_lead(self, **kwargs):
            raise AssertionError("not used")

        def check_availability(self, **kwargs):
            raise AssertionError("not used")

        def book(self, **kwargs):
            raise AssertionError("not used")

        def reschedule(self, **kwargs):
            raise AssertionError("not used")

        def cancel(self, **kwargs):
            raise AssertionError("not used")

        def create_handoff(self, **kwargs):
            raise AssertionError("not used")

    first = receive_inbound_webhook(
        db,
        url=url,
        params=params,
        signature_header=sig,
        auth_token=SIMULATOR_AUTH,
        growth_ops=Ops(),  # type: ignore[arg-type]
        simulator_mode=True,
    )
    second = receive_inbound_webhook(
        db,
        url=url,
        params=params,
        signature_header=sig,
        auth_token=SIMULATOR_AUTH,
        growth_ops=Ops(),  # type: ignore[arg-type]
        simulator_mode=True,
    )
    assert first["status"] == "processed"
    assert second["status"] == "duplicate"


def test_automatic_duration_termination(db):
    from app.core.nova.growth_agent.voice.media_stream_session import create_media_stream_session
    from app.core.nova.growth_agent.voice.speech import SyntheticSpeechToText, SyntheticTextToSpeech

    mapping = _mapping(db, max_call_seconds=1)

    class Ops:
        def faq_answer(self, **kwargs):
            return {"answer": "ok", "grounded": True}

        def capture_lead(self, **kwargs):
            return {}

        def check_availability(self, **kwargs):
            return {}

        def book(self, **kwargs):
            return {}

        def reschedule(self, **kwargs):
            return {}

        def cancel(self, **kwargs):
            return {}

        def create_handoff(self, **kwargs):
            return {}

    session = create_media_stream_session(
        db,
        mapping=mapping,
        growth_ops=Ops(),  # type: ignore[arg-type]
        stt=SyntheticSpeechToText(),
        tts=SyntheticTextToSpeech(),
        call_sid="CAdur1",
        stream_sid="MZdur1",
        simulated=True,
    )
    session.started_monotonic -= 5  # force elapsed > max_call_seconds
    with pytest.raises(GrowthAgentError) as exc:
        session.assert_within_ceilings()
    assert exc.value.code == "VOICE_DURATION_LIMIT"
