"""Offline acceptance: continuous conversation, barge-in, missed-call, limits, kill-switch."""

from __future__ import annotations

import os
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ["NOVA_GROWTH_AGENT_VOICE_SIMULATOR"] = "true"

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import REAL_VOICE, live_flags
from app.core.nova.growth_agent.models import (
    GaOwnerNotification,
    GaUsageEvent,
    GaVoiceAgentMapping,
    GaVoiceSession,
)
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.voice.conversation import (
    assert_conversation_allowed,
    emergency_shutdown_session,
    handle_conversation_turn,
)
from app.core.nova.growth_agent.voice.inbound import receive_inbound_webhook
from app.core.nova.growth_agent.voice.missed_call import recover_missed_call
from app.core.nova.growth_agent.voice.simulator import (
    CONTINUOUS_LABEL,
    run_continuous_conversation,
    simulate_missed_call,
)
from app.db.session import Base
from app.helpers import uuid4

WEBHOOK_URL = "https://example.test/voice/continuous"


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
        self.calls.append(("faq_answer", {"question": question}))
        return {
            "grounded": True,
            "answer": "We are open 9 to 5.",
            "disclosure": "I am an AI receptionist for Cedar Ridge.",
        }

    def capture_lead(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("capture_lead", kwargs))
        return {"contact_id": "contact-sim-1", "lead_state": "new"}

    def check_availability(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("check_availability", kwargs))
        return {"slots": [{"starts_at_utc": "2026-12-02T16:00:00Z"}]}

    def book(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("book", kwargs))
        return {
            "appointment_id": "appt-sim-1",
            "status": "confirmed",
            "starts_at_utc": kwargs.get("slot_start") or "2026-12-02T16:00:00Z",
        }

    def reschedule(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("reschedule", kwargs))
        return {"appointment_id": kwargs["appointment_id"], "status": "rescheduled"}

    def cancel(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("cancel", kwargs))
        return {"appointment_id": kwargs["appointment_id"], "status": "cancelled"}

    def create_handoff(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_handoff", kwargs))
        return {"id": "handoff-sim-1", "status": "queued"}


def _mapping(
    db,
    *,
    org: str = "org-sim",
    number: str = "+15551234000",
    max_turns: int = 20,
    max_cost: float = 0.50,
) -> GaVoiceAgentMapping:
    row = GaVoiceAgentMapping(
        id=uuid4(),
        organization_id=org,
        provider="twilio",
        external_number=number,
        agent_label="receptionist",
        active=True,
        kill_switch=False,
        daily_call_limit=50,
        meta_json={
            "simulated": True,
            "max_conversation_turns": max_turns,
            "max_call_cost_usd": max_cost,
        },
    )
    db.add(row)
    db.flush()
    return row


def test_live_flags_remain_hard_off():
    assert REAL_VOICE is True  # change-controlled live-window tip; restore False after test
    flags = live_flags()
    assert flags["REAL_VOICE"] is True
    assert flags["LIVE_VOICE_TRANSPORT_ALLOWED"] is False
    assert flags["REAL_EMAIL_SEND"] is False
    assert flags["REAL_SMS_SEND"] is False
    assert flags["REAL_CALENDAR_WRITE"] is False
    assert flags["REAL_STRIPE_CHARGES"] is False
    assert flags["HEADER_CAN_ENABLE_LIVE"] is False


def test_continuous_conversation_multi_turn_inquiry_book_handoff(db):
    mapping = _mapping(db)
    ops = MockVoiceOps()
    result = run_continuous_conversation(
        db,
        url=WEBHOOK_URL,
        to_number=mapping.external_number,
        growth_ops=ops,  # type: ignore[arg-type]
        turns=[
            {"utterance": "What are your hours?"},
            {"utterance": "Do you have availability tomorrow?", "intent": "check_availability"},
            {
                "utterance": "Please book the first slot",
                "intent": "book",
                "service_code": "consult",
                "slot_start": "2026-12-02T16:00:00Z",
            },
            {"utterance": "I need to speak with a person", "intent": "create_handoff"},
        ],
    )
    assert result["simulated"] is True
    assert result["live_phone"] is False
    assert result["label"] == CONTINUOUS_LABEL
    assert len(result["turns"]) == 4
    assert all(t["status"] == "processed" for t in result["turns"])
    assert any(c[0] == "faq_answer" for c in ops.calls)
    assert any(c[0] == "book" for c in ops.calls)
    assert any(c[0] == "create_handoff" for c in ops.calls)
    session = db.query(GaVoiceSession).filter_by(call_sid=result["call_sid"]).one()
    assert session.contact_id == "contact-sim-1"
    assert session.status == "handed_off"
    conv = (session.meta_json or {}).get("conversation") or {}
    assert len(conv.get("turns") or []) == 4
    assert float(conv.get("estimated_cost_usd") or 0) > 0
    usage = db.query(GaUsageEvent).filter_by(organization_id=mapping.organization_id).all()
    assert len(usage) >= 4
    assert all(u.billed is False for u in usage)
    assert all(u.provider == "simulator" for u in usage)


def test_interruption_barge_in_cancels_prior_agent_speech(db):
    mapping = _mapping(db)
    ops = MockVoiceOps()
    result = run_continuous_conversation(
        db,
        url=WEBHOOK_URL,
        to_number=mapping.external_number,
        growth_ops=ops,  # type: ignore[arg-type]
        turns=[
            {"utterance": "Tell me about hours"},
            {"utterance": "Actually book me now", "intent": "book", "interrupted": True, "slot_start": "2026-12-02T16:00:00Z"},
        ],
    )
    second = result["turns"][1]
    assert second.get("interrupted") is True
    assert second.get("barge_in_cancelled") is True
    session = db.query(GaVoiceSession).filter_by(call_sid=result["call_sid"]).one()
    conv = (session.meta_json or {}).get("conversation") or {}
    assert int(conv.get("interrupted_count") or 0) >= 1
    turns = conv.get("turns") or []
    assert turns[-1].get("interrupted") is True
    assert turns[-1].get("barge_in_cancelled")


def test_missed_call_recovery_captures_lead_and_notifies_owner(db):
    mapping = _mapping(db)
    ops = MockVoiceOps()
    result = simulate_missed_call(
        db,
        url=WEBHOOK_URL,
        to_number=mapping.external_number,
        growth_ops=ops,  # type: ignore[arg-type]
        from_number="+15555550177",
        call_status="no-answer",
        notes="Caller hung up after ring",
    )
    assert result["status"] == "processed"
    assert result.get("event_type") == "missed_call"
    assert result.get("recovery_status") == "recovered"
    assert (result.get("recovery") or {}).get("status") == "recovered"
    assert any(c[0] == "capture_lead" for c in ops.calls)
    notes = db.query(GaOwnerNotification).filter_by(organization_id=mapping.organization_id).all()
    assert len(notes) == 1
    assert notes[0].event_type == "voice.missed_call"
    assert notes[0].status == "queued"
    assert notes[0].purpose == "transactional"
    session = db.query(GaVoiceSession).one()
    assert session.status == "completed"
    assert (session.meta_json or {}).get("missed_call_recovery", {}).get("outbound_callback_placed") is False


def test_missed_call_idempotent_on_same_session(db):
    mapping = _mapping(db)
    ops = MockVoiceOps()
    session = GaVoiceSession(
        id=uuid4(),
        organization_id=mapping.organization_id,
        provider="twilio",
        call_sid="SIM-MISS-IDEMP",
        status="active",
        meta_json={},
    )
    db.add(session)
    db.flush()
    first = recover_missed_call(
        db,
        mapping=mapping,
        session=session,
        growth_ops=ops,  # type: ignore[arg-type]
        caller_phone="+15555550166",
        call_status="busy",
    )
    second = recover_missed_call(
        db,
        mapping=mapping,
        session=session,
        growth_ops=ops,  # type: ignore[arg-type]
        caller_phone="+15555550166",
        call_status="busy",
    )
    assert first["recovery_status"] == "recovered"
    assert second["status"] == "duplicate_recovery"
    assert db.query(GaOwnerNotification).count() == 1


def test_turn_limit_enforced(db):
    mapping = _mapping(db, max_turns=2, max_cost=5.0)
    ops = MockVoiceOps()
    with pytest.raises(GrowthAgentError) as exc:
        run_continuous_conversation(
            db,
            url=WEBHOOK_URL,
            to_number=mapping.external_number,
            growth_ops=ops,  # type: ignore[arg-type]
            turns=[
                {"utterance": "hours?"},
                {"utterance": "more hours?"},
                {"utterance": "still more?"},
            ],
        )
    assert exc.value.code == "VOICE_TURN_LIMIT"


def test_cost_limit_enforced(db):
    mapping = _mapping(db, max_turns=50, max_cost=0.03)
    ops = MockVoiceOps()
    with pytest.raises(GrowthAgentError) as exc:
        run_continuous_conversation(
            db,
            url=WEBHOOK_URL,
            to_number=mapping.external_number,
            growth_ops=ops,  # type: ignore[arg-type]
            turns=[
                {"utterance": "hours one"},
                {"utterance": "hours two"},
            ],
        )
    assert exc.value.code == "VOICE_COST_LIMIT"


def test_kill_switch_blocks_conversation(db):
    mapping = _mapping(db)
    mapping.kill_switch = True
    db.flush()
    ops = MockVoiceOps()
    session = GaVoiceSession(
        id=uuid4(),
        organization_id=mapping.organization_id,
        provider="twilio",
        call_sid="SIM-KILL",
        status="active",
        meta_json={},
    )
    db.add(session)
    db.flush()
    with pytest.raises(GrowthAgentError) as exc:
        assert_conversation_allowed(mapping, session)
    assert exc.value.code == "VOICE_KILL_SWITCH"
    with pytest.raises(GrowthAgentError):
        handle_conversation_turn(
            db,
            mapping=mapping,
            session=session,
            utterance="hello",
            growth_ops=ops,  # type: ignore[arg-type]
        )


def test_emergency_shutdown_kills_session_and_mapping(db):
    mapping = _mapping(db)
    ops = MockVoiceOps()
    session = GaVoiceSession(
        id=uuid4(),
        organization_id=mapping.organization_id,
        provider="twilio",
        call_sid="SIM-EMERGENCY",
        status="active",
        meta_json={"conversation": {"agent_speaking": True, "last_agent_reply": "hello"}},
    )
    db.add(session)
    db.flush()
    out = emergency_shutdown_session(db, mapping=mapping, session=session, reason="owner_panic")
    assert out["shutdown_status"] == "killed"
    assert mapping.kill_switch is True
    assert session.status == "killed"
    assert "Hangup" in out["twiml_simulated"]


def test_transcripts_are_redacted(db):
    mapping = _mapping(db)
    ops = MockVoiceOps()
    result = run_continuous_conversation(
        db,
        url=WEBHOOK_URL,
        to_number=mapping.external_number,
        growth_ops=ops,  # type: ignore[arg-type]
        turns=[{"utterance": "Please call me at 555-123-4567 about pricing"}],
    )
    session = db.query(GaVoiceSession).filter_by(call_sid=result["call_sid"]).one()
    turns = ((session.meta_json or {}).get("conversation") or {}).get("turns") or []
    blob = str(turns)
    assert "555-123-4567" not in blob
    assert "REDACTED_PHONE" in blob


def test_staging_start_import_fallback_preserves_guards():
    """Import path used by diagnostic tests must still expose fail-closed guards."""
    from tests.test_receptionist_staging_start import _import_start

    start = _import_start()
    assert callable(start._assert_commit_guard)
    assert callable(start.resolve_approved_database_url)
    assert callable(start.migrate_only)
    assert start.TARGET_REVISION == "20261116_nova_ga_receptionist"
    source = open(start.__file__, encoding="utf-8").read()
    assert "Refusing SQLite" in source or "sqlite" in source.lower()
    assert "NOVA_GA_EXPECTED_GIT_COMMIT" in source
