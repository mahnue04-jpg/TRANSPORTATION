"""Staging-capable integration acceptance using durable DB records + NCI.

Runs against disposable SQLite via Growth services — no live payments/telephony.
Proves onboarding → CRM → appointment → commercial-products uses verified records.
"""

from __future__ import annotations

import os
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ["NOVA_GROWTH_AGENT_VOICE_SIMULATOR"] = "true"
os.environ["NOVA_GROWTH_AGENT_DEMO_MODE"] = "true"

from app.core.nova.commercial_products import commercial_products_report
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService
from app.core.nova.growth_agent.voice.simulator import run_labeled_simulator_journey
from app.db.session import Base
from tests.test_nova_growth_agent_voice import MockVoiceOps, WEBHOOK_URL, _mapping
from tests.test_nova_growth_inquiry_crm_booking_journey import ORG, _ready_profile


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


def test_durable_onboarding_crm_booking_feeds_central_intelligence(db, tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "m-int.json"))
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "m-int.json"))

    svc = GrowthAgentService(db)
    _ready_profile(svc, ORG)

    contact = svc._upsert_contact(
        ORG,
        name="Staging Integration Lead",
        email="staging.lead@example.invalid",
        channel="web",
        source="integration_acceptance",
        consent_transactional=True,
        is_synthetic_demo=True,
    )
    db.commit()
    svc.audit(
        ORG,
        action="lead.update",
        entity_type="contact",
        entity_id=contact.id,
        summary="Qualified staging lead",
        payload={"lead_state": "qualified"},
    )
    day = (date.today() + timedelta(days=1)).isoformat()
    slots = svc.list_availability(ORG, service_code="consult", day=day)["slots"]
    assert slots
    booked = svc.book_appointment(
        ORG,
        contact_id=contact.id,
        service_code="consult",
        starts_at_utc=slots[0]["starts_at_utc"],
        idempotency_key=f"staging-int-{contact.id}",
        actor_user_id="staging-owner",
        is_synthetic_demo=True,
    )
    assert booked["status"] == "confirmed"
    assert booked["calendar_sync"]["live"] is False

    report = commercial_products_report(db, ORG, limit=100)
    assert report["commercial_sale"] == "BLOCKED"
    assert report["live_payments"] is False
    durable = report["products"]["growth_agent"].get("durable_customer_records")
    assert durable is not None
    assert durable["verified_records"] is True
    assert durable["analytics"]["consented_leads"] >= 1
    assert durable["analytics"]["booked_appointments"] >= 1
    assert durable["analytics"]["billed"] is False
    assert durable["health"]["live_flags"]["voice"] is False
    # Event bus should include appointment.book from audit path
    counts = report["products"]["growth_agent"]["counts"]
    assert counts["activity"] >= 1


def test_receptionist_listening_book_escalation_integration(db, tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "m-voice.json"))
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "m-voice.json"))

    org = "org-staging-voice"
    _mapping(db, org=org, number="+15555550999")
    ops = MockVoiceOps(org)
    call_sid = "SIMstage-1"
    journey = run_labeled_simulator_journey(
        db,
        url=WEBHOOK_URL,
        to_number="+15555550999",
        growth_ops=ops,
        steps=[
            {"event_type": "faq_answer", "question": "hours?", "event_id": "s-faq", "CallSid": call_sid},
            {"event_type": "interrupt", "event_id": "s-int", "CallSid": call_sid, "turn_id": "t1"},
            {
                "event_type": "listening_complete",
                "event_id": "s-listen",
                "CallSid": call_sid,
                "SpeechResult": "Please book a consult tomorrow afternoon",
            },
            {
                "event_type": "book",
                "event_id": "s-book",
                "CallSid": call_sid,
                "service_code": "consult",
                "slot_start": "2026-12-11T17:00:00Z",
            },
            {
                "event_type": "create_handoff",
                "event_id": "s-hand",
                "CallSid": call_sid,
                "reason": "owner_confirm",
                "summary": "Booked via receptionist simulator",
            },
        ],
    )
    assert journey[2]["result"]["resumed_after_interrupt"] is True
    assert journey[2]["result"]["utterance_chars"] > 10
    assert journey[-1]["status"] == "processed"
    report = commercial_products_report(db, org, limit=50)
    assert report["live_telephony"] is False
