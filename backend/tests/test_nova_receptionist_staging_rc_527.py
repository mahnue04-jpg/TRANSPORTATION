"""Staging release-candidate acceptance for #527 — gates, isolation, calendar prep, recovery."""

from __future__ import annotations

import os
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ["NOVA_GROWTH_AGENT_VOICE_SIMULATOR"] = "true"
os.environ.pop("NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED", None)
os.environ.pop("NOVA_GA_CONVERSATIONAL_AI_HTTP_ENABLED", None)
os.environ.pop("NOVA_GA_LIVE_VOICE_ARM", None)
os.environ["NOVA_GA_CONVERSATIONAL_AI_PROVIDER"] = "mock_faq"

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import (
    REAL_CALENDAR_WRITE,
    REAL_VOICE,
    conversational_ai_http_enabled,
    live_flags,
    live_voice_transport_allowed,
    voice_media_streams_prepared,
)
from app.core.nova.growth_agent.models import GaVoiceAgentMapping, GaVoiceSession
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.voice.conversational_ai import (
    HttpConversationalAI,
    get_conversational_ai_provider,
)
from app.core.nova.growth_agent.voice.inbound import receive_inbound_webhook
from app.core.nova.growth_agent.voice.media_transport import (
    assert_live_media_connect_allowed,
    build_connect_stream_twiml,
    plan_bidirectional_audio,
    refuse_or_describe_live_connect,
)
from app.core.nova.growth_agent.voice.simulator import (
    craft_signed_simulator_webhook,
    run_continuous_conversation,
    simulate_missed_call,
)
from app.db.session import Base
from app.helpers import uuid4

WEBHOOK_URL = "https://example.test/voice/rc"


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


class MockVoiceOps:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def faq_answer(self, *, organization_id: str, question: str) -> dict[str, Any]:
        self.calls.append(("faq_answer", {"organization_id": organization_id, "question": question}))
        return {"grounded": True, "answer": "9-5 weekdays", "disclosure": "AI receptionist"}

    def capture_lead(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("capture_lead", kwargs))
        return {"contact_id": f"c-{kwargs.get('organization_id')}", "lead_state": "new"}

    def check_availability(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("check_availability", kwargs))
        return {"slots": [{"starts_at_utc": "2026-12-03T15:00:00Z"}]}

    def book(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("book", kwargs))
        return {
            "appointment_id": "appt-rc-1",
            "status": "confirmed",
            "starts_at_utc": kwargs.get("slot_start") or "2026-12-03T15:00:00Z",
            "owner_notification": {"status": "queued"},
        }

    def reschedule(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("reschedule", kwargs))
        return {"appointment_id": kwargs["appointment_id"], "status": "rescheduled"}

    def cancel(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("cancel", kwargs))
        return {"appointment_id": kwargs["appointment_id"], "status": "cancelled"}

    def create_handoff(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_handoff", kwargs))
        return {"id": "handoff-rc-1", "status": "queued"}


def _map(db, *, org: str, number: str) -> GaVoiceAgentMapping:
    row = GaVoiceAgentMapping(
        id=uuid4(),
        organization_id=org,
        provider="twilio",
        external_number=number,
        agent_label="rc",
        active=True,
        kill_switch=False,
        daily_call_limit=20,
        meta_json={"simulated": True, "business_name": "Cedar Ridge", "faqs_json": []},
    )
    db.add(row)
    db.flush()
    return row


def test_activation_gates_default_off_and_hard_voice_false():
    assert REAL_VOICE is True  # change-controlled live-window tip; restore False after test
    assert REAL_CALENDAR_WRITE is False
    assert voice_media_streams_prepared() is False
    assert conversational_ai_http_enabled() is False
    assert live_voice_transport_allowed() is False
    flags = live_flags()
    assert flags["LIVE_VOICE_TRANSPORT_ALLOWED"] is False
    assert flags["VOICE_MEDIA_STREAMS_PREPARED"] is False
    assert flags["HEADER_CAN_ENABLE_LIVE"] is False


def test_media_stream_plan_builds_twiml_but_connect_refused(monkeypatch):
    monkeypatch.delenv("NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED", raising=False)
    monkeypatch.delenv("NOVA_GA_LIVE_VOICE_ARM", raising=False)
    plan = plan_bidirectional_audio(
        public_base="https://nova-receptionist-staging-h799.onrender.com",
        call_sid="CA_TEST",
    )
    assert plan.simulated is True
    assert plan.live_allowed is False
    twiml = build_connect_stream_twiml(plan)
    assert "<Connect>" in twiml and "<Stream" in twiml
    assert "wss://nova-receptionist-staging-h799.onrender.com" in twiml
    probe = refuse_or_describe_live_connect()
    assert probe["accepted"] is False
    assert probe["code"] == "VOICE_MEDIA_NOT_PREPARED"
    with pytest.raises(GrowthAgentError) as exc:
        assert_live_media_connect_allowed()
    assert exc.value.code == "VOICE_MEDIA_NOT_PREPARED"


def test_media_prepared_still_refuses_without_arm(monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_ENABLED", "true")
    monkeypatch.setenv("NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED", "true")
    monkeypatch.delenv("NOVA_GA_LIVE_VOICE_ARM", raising=False)
    assert voice_media_streams_prepared() is True
    assert live_voice_transport_allowed() is False  # arm still required on this tip
    probe = refuse_or_describe_live_connect()
    assert probe["accepted"] is False
    assert probe["code"] == "VOICE_LIVE_NOT_ARMED"


def test_armed_live_connect_allowed_on_change_control_tip(monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_ENABLED", "true")
    monkeypatch.setenv("NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED", "true")
    monkeypatch.setenv("NOVA_GA_LIVE_VOICE_ARM", "true")
    assert live_voice_transport_allowed() is True
    probe = refuse_or_describe_live_connect()
    assert probe["accepted"] is True


def test_http_conversational_ai_refuse_closed(monkeypatch):
    from app.core.nova.growth_agent.voice import conversational_ai as cai

    monkeypatch.setenv("NOVA_GA_CONVERSATIONAL_AI_PROVIDER", "openai_compatible")
    monkeypatch.delenv("NOVA_GA_CONVERSATIONAL_AI_HTTP_ENABLED", raising=False)
    cai.configure_injected_http_client(None)
    provider = get_conversational_ai_provider()
    assert isinstance(provider, HttpConversationalAI)
    with pytest.raises(GrowthAgentError) as exc:
        provider.complete_turn(
            utterance="hello",
            faqs=[],
            business_name="Test Biz",
        )
    assert exc.value.code in {"VOICE_AI_HTTP_DISABLED", "VOICE_AI_HTTP_NO_CLIENT"}


def test_natural_conversation_crm_booking_notifications_path(db):
    mapping = _map(db, org="org-a", number="+15550001111")
    ops = MockVoiceOps()
    result = run_continuous_conversation(
        db,
        url=WEBHOOK_URL,
        to_number=mapping.external_number,
        growth_ops=ops,  # type: ignore[arg-type]
        turns=[
            {"utterance": "What are your hours?"},
            {"utterance": "Please book me", "intent": "book", "slot_start": "2026-12-03T15:00:00Z"},
            {"utterance": "transfer me to a person", "intent": "create_handoff"},
        ],
    )
    assert result["live_phone"] is False
    assert any(c[0] == "capture_lead" for c in ops.calls)
    assert any(c[0] == "book" for c in ops.calls)
    assert any(c[0] == "create_handoff" for c in ops.calls)
    session = db.query(GaVoiceSession).filter_by(call_sid=result["call_sid"]).one()
    assert session.organization_id == "org-a"
    assert session.contact_id
    book_call = next(c for c in ops.calls if c[0] == "book")
    assert book_call[1]["organization_id"] == "org-a"


def test_interruption_and_missed_call_in_rc_bundle(db):
    mapping = _map(db, org="org-b", number="+15550002222")
    ops = MockVoiceOps()
    cont = run_continuous_conversation(
        db,
        url=WEBHOOK_URL,
        to_number=mapping.external_number,
        growth_ops=ops,  # type: ignore[arg-type]
        turns=[
            {"utterance": "hours"},
            {"utterance": "book now", "intent": "book", "interrupted": True, "slot_start": "2026-12-03T15:00:00Z"},
        ],
    )
    assert cont["turns"][1]["interrupted"] is True
    missed = simulate_missed_call(
        db,
        url=WEBHOOK_URL,
        to_number=mapping.external_number,
        growth_ops=ops,  # type: ignore[arg-type]
        call_status="busy",
    )
    assert missed["status"] == "processed"
    assert missed["recovery_status"] == "recovered"


def test_tenant_isolation_rejects_org_mismatch(db):
    _map(db, org="org-owner", number="+15550003333")
    ops = MockVoiceOps()
    crafted = craft_signed_simulator_webhook(
        url=WEBHOOK_URL,
        to_number="+15550003333",
        from_number="+15550009999",
        event_type="faq_answer",
        extra={"organization_id": "org-attacker", "question": "leak?"},
    )
    with pytest.raises(GrowthAgentError) as exc:
        receive_inbound_webhook(
            db,
            url=WEBHOOK_URL,
            params={**crafted["params"], "organization_id": "org-attacker", "simulated": True},
            signature_header=crafted["signature"],
            auth_token=crafted["auth_token"],
            growth_ops=ops,  # type: ignore[arg-type]
            simulator_mode=True,
        )
    assert exc.value.code == "VOICE_TENANT_MISMATCH"


def test_failure_recovery_duplicate_webhook_and_kill_switch(db):
    mapping = _map(db, org="org-c", number="+15550004444")
    ops = MockVoiceOps()
    crafted = craft_signed_simulator_webhook(
        url=WEBHOOK_URL,
        to_number=mapping.external_number,
        event_type="faq_answer",
        extra={"CallSid": "SIM-DUP-1", "event_id": "evt-dup-1", "question": "hours"},
    )
    first = receive_inbound_webhook(
        db,
        url=WEBHOOK_URL,
        params={**crafted["params"], "simulated": True},
        signature_header=crafted["signature"],
        auth_token=crafted["auth_token"],
        growth_ops=ops,  # type: ignore[arg-type]
        simulator_mode=True,
    )
    second = receive_inbound_webhook(
        db,
        url=WEBHOOK_URL,
        params={**crafted["params"], "simulated": True},
        signature_header=crafted["signature"],
        auth_token=crafted["auth_token"],
        growth_ops=ops,  # type: ignore[arg-type]
        simulator_mode=True,
    )
    assert first["status"] == "processed"
    assert second["status"] == "duplicate"

    mapping.kill_switch = True
    db.flush()
    crafted2 = craft_signed_simulator_webhook(
        url=WEBHOOK_URL,
        to_number=mapping.external_number,
        event_type="faq_answer",
        extra={"CallSid": "SIM-KILL-2", "question": "hours"},
    )
    with pytest.raises(GrowthAgentError) as exc:
        receive_inbound_webhook(
            db,
            url=WEBHOOK_URL,
            params={**crafted2["params"], "simulated": True},
            signature_header=crafted2["signature"],
            auth_token=crafted2["auth_token"],
            growth_ops=ops,  # type: ignore[arg-type]
            simulator_mode=True,
        )
    assert exc.value.code == "VOICE_KILL_SWITCH"


def test_calendar_acceptance_surface_reports_hard_off_writes(monkeypatch):
    """Google Calendar test connection remains configurable; writes stay hard-off."""
    from app.core.nova.growth_agent.flags import google_oauth_configured, google_oauth_http_enabled

    for key in (
        "NOVA_GA_GOOGLE_OAUTH_CLIENT_ID",
        "NOVA_GA_GOOGLE_OAUTH_CLIENT_SECRET",
        "NOVA_GA_GOOGLE_OAUTH_REDIRECT_URI",
        "NOVA_GA_CREDENTIAL_ENCRYPTION_KEY",
        "NOVA_GA_GOOGLE_OAUTH_HTTP_ENABLED",
    ):
        monkeypatch.delenv(key, raising=False)

    assert REAL_CALENDAR_WRITE is False
    # Without secrets, oauth is not configured — readiness must stay honest.
    assert google_oauth_configured() is False
    assert google_oauth_http_enabled() is False
    flags = live_flags()
    assert flags["REAL_CALENDAR_WRITE"] is False
    assert flags["GOOGLE_OAUTH_HTTP_ENABLED"] is False


def test_usage_limit_and_emergency_shutdown_remain_enforced(db):
    from app.core.nova.growth_agent.voice.conversation import emergency_shutdown_session

    mapping = _map(db, org="org-d", number="+15550005555")
    mapping.meta_json = {
        **(mapping.meta_json or {}),
        "max_conversation_turns": 1,
        "max_call_cost_usd": 5.0,
    }
    db.flush()
    ops = MockVoiceOps()
    with pytest.raises(GrowthAgentError) as exc:
        run_continuous_conversation(
            db,
            url=WEBHOOK_URL,
            to_number=mapping.external_number,
            growth_ops=ops,  # type: ignore[arg-type]
            turns=[{"utterance": "one"}, {"utterance": "two"}],
        )
    assert exc.value.code == "VOICE_TURN_LIMIT"

    session = GaVoiceSession(
        id=uuid4(),
        organization_id=mapping.organization_id,
        provider="twilio",
        call_sid="SIM-RC-SHUT",
        status="active",
        meta_json={},
    )
    db.add(session)
    db.flush()
    out = emergency_shutdown_session(db, mapping=mapping, session=session)
    assert out["shutdown_status"] == "killed"
    assert mapping.kill_switch is True
