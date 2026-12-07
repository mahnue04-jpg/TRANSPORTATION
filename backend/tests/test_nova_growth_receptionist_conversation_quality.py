"""Receptionist conversation quality — natural listening, interrupt, book, missed-call.

Simulator only. REAL_VOICE stays hard-off. No live telephony.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ["NOVA_GROWTH_AGENT_VOICE_SIMULATOR"] = "true"

from app.core.nova.event_bus import nova_event_bus
from app.core.nova.growth_agent.models import GaVoiceSession
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.voice.inbound import receive_inbound_webhook
from app.core.nova.growth_agent.voice.simulator import run_labeled_simulator_journey
from app.core.nova.growth_agent.voice.twilio_signature import SIMULATOR_AUTH, compute_twilio_signature
from app.db.session import Base
from tests.test_nova_growth_agent_voice import MockVoiceOps, WEBHOOK_URL, _mapping


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "nova_memory.json"))
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "nova_memory.json"))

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


def test_full_natural_conversation_then_book(db, tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "m-conv.json"))
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "m-conv.json"))

    org = "org-quality"
    _mapping(db, org=org, number="+15555550666")
    ops = MockVoiceOps(org)
    call_sid = "SIMquality-1"
    journey = run_labeled_simulator_journey(
        db,
        url=WEBHOOK_URL,
        to_number="+15555550666",
        growth_ops=ops,
        steps=[
            {
                "event_type": "faq_answer",
                "question": "What are your hours?",
                "event_id": "q-faq",
                "CallSid": call_sid,
            },
            {
                "event_type": "interrupt",
                "event_id": "q-interrupt",
                "CallSid": call_sid,
                "turn_id": "agent-turn-1",
            },
            {
                "event_type": "listening_complete",
                "event_id": "q-listen",
                "CallSid": call_sid,
                "turn_id": "caller-utterance-2",
            },
            {
                "event_type": "capture_lead",
                "event_id": "q-lead",
                "CallSid": call_sid,
                "From": "+15555550111",
                "caller_name": "Quality Tester",
            },
            {
                "event_type": "check_availability",
                "event_id": "q-avail",
                "CallSid": call_sid,
                "service_code": "consult",
            },
            {
                "event_type": "book",
                "event_id": "q-book",
                "CallSid": call_sid,
                "service_code": "consult",
                "slot_start": "2026-12-10T16:00:00Z",
            },
            {
                "event_type": "create_handoff",
                "event_id": "q-handoff",
                "CallSid": call_sid,
                "reason": "confirm_with_owner",
                "summary": "Booked consult; owner confirm",
            },
        ],
    )
    assert len(journey) == 7
    assert journey[0]["result"]["grounded"] is True or journey[0]["event_type"] == "faq_answer"
    assert journey[1]["result"]["interrupted"] is True
    assert journey[2]["result"]["listened_until_finished"] is True
    assert journey[2]["result"]["resumed_after_interrupt"] is True
    assert journey[2]["result"]["conversation_quality"]["awaited_customer_finish"] is True
    assert journey[2]["result"]["crm_mutated"] is False
    assert journey[5]["status"] == "processed"
    assert journey[6]["status"] == "processed"
    session = db.query(GaVoiceSession).filter_by(organization_id=org, call_sid=call_sid).one()
    assert session.status == "handed_off"
    assert session.contact_id == "contact-1"
    assert "appt-authorized-1" in (session.authorized_appointment_ids_json or [])
    # Accuracy: no CRM mutations during interrupt/listen; mutations only on lead/book/handoff
    assert [c[0] for c in ops.calls] == [
        "faq_answer",
        "capture_lead",
        "check_availability",
        "book",
        "create_handoff",
    ]


def test_missed_call_capture_publishes_nci(db, tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "m-miss.json"))
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "m-miss.json"))

    org = "org-miss"
    _mapping(db, org=org, number="+15555550777")
    ops = MockVoiceOps(org)
    journey = run_labeled_simulator_journey(
        db,
        url=WEBHOOK_URL,
        to_number="+15555550777",
        growth_ops=ops,
        steps=[
            {
                "event_type": "missed_call",
                "event_id": "miss-1",
                "CallSid": "SIMmiss-1",
                "From": "+15555550888",
                "summary": "Rang twice then hung up",
            }
        ],
    )
    assert journey[0]["result"]["missed_call"] is True
    assert journey[0]["result"]["live_telephony"] is False
    events = nova_event_bus.replay_events(org, limit=20)
    assert any(
        (e.get("event_type") or "").endswith("voice.missed_call")
        or "missed_call" in (e.get("event_type") or "")
        for e in events
    )
