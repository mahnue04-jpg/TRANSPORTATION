"""Rose Garden controlled telephone window. REAL_VOICE stays hard-off."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("NOVA_GROWTH_AGENT_ENABLED", "true")

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.faq_engine import answer_from_faqs
from app.core.nova.growth_agent.flags import (
    REAL_VOICE,
    controlled_test_window_open,
    live_voice_transport_allowed,
)
from app.core.nova.growth_agent.models import GaVoiceAgentMapping
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.voice.live_controls import reconcile_staging_called_mapping
from app.core.nova.growth_agent.voice.media_stream_session import (
    ROSE_GARDEN_GREETING,
    SIMULATED_GREETING,
    opening_greeting,
)
from app.core.nova.growth_agent.voice.media_transport import assert_live_media_connect_allowed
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
    try:
        yield session
    finally:
        session.close()


def _arm(monkeypatch, *, expires: str, seconds: str = "120", attempts: str = "1", concurrent: str = "1"):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_ENABLED", "true")
    monkeypatch.setenv("NOVA_GA_VOICE_TEST_CONTROLS_ENABLED", "true")
    monkeypatch.setenv("NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED", "true")
    monkeypatch.setenv("NOVA_GA_LIVE_VOICE_ARM", "true")
    monkeypatch.setenv("NOVA_GA_VOICE_TEST_MAX_CALL_SECONDS", seconds)
    monkeypatch.setenv("NOVA_GA_VOICE_TEST_MAX_ATTEMPTS_24H", attempts)
    monkeypatch.setenv("NOVA_GA_VOICE_MAX_CONCURRENT_CALLS", concurrent)
    monkeypatch.setenv("NOVA_GA_VOICE_TEST_WINDOW_EXPIRES_AT", expires)


def _future() -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=45)).isoformat()


def test_window_fail_closed_without_expiry(monkeypatch):
    monkeypatch.delenv("NOVA_GA_VOICE_TEST_WINDOW_EXPIRES_AT", raising=False)
    assert controlled_test_window_open() is False
    assert live_voice_transport_allowed() is False
    assert REAL_VOICE is False


def test_window_rejects_malformed_naive_and_past(monkeypatch):
    _arm(monkeypatch, expires="not-a-timestamp")
    assert controlled_test_window_open() is False
    _arm(monkeypatch, expires="2099-01-01T00:00:00")
    assert controlled_test_window_open() is False
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    _arm(monkeypatch, expires=past)
    assert controlled_test_window_open() is False
    assert live_voice_transport_allowed() is False


def test_window_rejects_wrong_ceilings(monkeypatch):
    _arm(monkeypatch, expires=_future(), seconds="300")
    assert controlled_test_window_open() is False
    _arm(monkeypatch, expires=_future(), attempts="2")
    assert controlled_test_window_open() is False
    _arm(monkeypatch, expires=_future(), concurrent="3")
    assert controlled_test_window_open() is False


def test_open_window_allows_transport_while_real_voice_stays_false(monkeypatch):
    _arm(monkeypatch, expires=_future())
    assert controlled_test_window_open() is True
    assert live_voice_transport_allowed() is True
    assert REAL_VOICE is False
    assert_live_media_connect_allowed()


def test_closed_window_stays_hard_off_when_prepared_and_armed(monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_ENABLED", "true")
    monkeypatch.setenv("NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED", "true")
    monkeypatch.setenv("NOVA_GA_LIVE_VOICE_ARM", "true")
    monkeypatch.delenv("NOVA_GA_VOICE_TEST_WINDOW_EXPIRES_AT", raising=False)
    assert live_voice_transport_allowed() is False
    with pytest.raises(GrowthAgentError) as exc:
        assert_live_media_connect_allowed()
    assert exc.value.code == "VOICE_LIVE_HARD_OFF"


def test_rose_garden_greeting_only_for_controlled_window(monkeypatch):
    monkeypatch.delenv("NOVA_GA_VOICE_TEST_WINDOW_EXPIRES_AT", raising=False)
    assert opening_greeting(business_name="Cedar Ridge") == SIMULATED_GREETING
    _arm(monkeypatch, expires=_future())
    assert opening_greeting() == ROSE_GARDEN_GREETING
    assert ROSE_GARDEN_GREETING == (
        "Thank you for calling Rose Garden. I'm Nova, your virtual receptionist. "
        "How may I assist you today?"
    )


def test_hours_callback_when_unverified_and_faq_still_wins():
    unknown = answer_from_faqs("What are your hours?", [], business_name="Rose Garden")
    assert unknown["callback_offered"] is True
    assert unknown["grounded"] is False
    assert "call you back" in unknown["answer"].lower()
    hit = answer_from_faqs(
        "What are your hours today?",
        [{"id": "faq_hours", "question": "What are your hours?", "keywords": ["hours"], "answer": "Mon–Fri 9–5."}],
        business_name="Rose Garden",
    )
    assert hit["grounded"] is True
    assert hit["faq_id"] == "faq_hours"


def test_reconcile_removes_extra_caller_on_staging_mapping_only(db, monkeypatch):
    monkeypatch.setenv("TWILIO_FROM_NUMBER", "+17633437114")
    monkeypatch.setenv("NOVA_GA_VOICE_ALLOWED_CALLERS", "+16128070683")
    staging = GaVoiceAgentMapping(
        id=uuid4(),
        organization_id="rose",
        provider="twilio",
        external_number="+17633437114",
        agent_label="rose",
        active=True,
        kill_switch=False,
        daily_call_limit=5,
        meta_json={
            "allowed_callers": ["+15551111111", "+16128070683"],
            "authorized_callers": ["+15552222222"],
            "max_call_seconds": 300,
            "max_attempts_24h": 2,
        },
    )
    other = GaVoiceAgentMapping(
        id=uuid4(),
        organization_id="other",
        provider="twilio",
        external_number="+15559999999",
        agent_label="other",
        active=True,
        kill_switch=False,
        daily_call_limit=5,
        meta_json={"allowed_callers": ["+15553333333"], "max_call_seconds": 300},
    )
    db.add(staging)
    db.add(other)
    db.flush()
    assert reconcile_staging_called_mapping(db) == 1
    assert staging.meta_json["allowed_callers"] == ["+16128070683"]
    assert "authorized_callers" not in staging.meta_json
    assert staging.meta_json["max_call_seconds"] == 120
    assert staging.meta_json["max_attempts_24h"] == 1
    assert staging.meta_json["max_concurrent_calls"] == 1
    assert staging.daily_call_limit == 1
    assert staging.kill_switch is True
    assert other.kill_switch is False
    assert other.meta_json["allowed_callers"] == ["+15553333333"]
    assert other.meta_json["max_call_seconds"] == 300
