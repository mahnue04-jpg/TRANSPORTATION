"""End-to-end synthetic journey: website inquiry → consent → CRM → owner → booking → audit.

No live Cloudflare, Twilio, SMS, calendar, or production DB.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ["NOVA_GROWTH_AGENT_DEMO_MODE"] = "true"
os.environ["NOVA_GROWTH_SYNTHETIC_INQUIRY_HANDOFF"] = "true"

from app.auth import UserContext
from app.core.nova.growth_agent import website_inquiries
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService
from app.core.nova.growth_agent.tenant import require_growth_owner
from app.core.nova.growth_agent.website_kv_source import WebsiteKVSource
from app.db.session import Base, get_db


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


def _owner():
    return UserContext(
        user_id="journey-owner",
        email="owner@example.invalid",
        role="admin",
        organization_id="synthetic-org",
    )


def test_website_inquiry_to_crm_booking_audit_journey(db, monkeypatch):
    org = "synthetic-org"
    owner_id = "journey-owner"
    svc = GrowthAgentService(db)
    svc.upsert_profile(
        org,
        owner_id,
        {
            "business_name": "Journey Synthetic Biz",
            "website": "https://journey.example.invalid",
            "timezone": "America/Chicago",
            "operating_hours": {"mon_fri": "09:00-17:00"},
            "services": [{"code": "consult", "name": "Consult", "duration_minutes": 30}],
            "faqs": [
                {
                    "id": "faq_hours",
                    "question": "Hours?",
                    "keywords": ["hours"],
                    "answer": "Mon–Fri 9–5.",
                }
            ],
            "contact_email": "owner@journey.example.invalid",
            "handoff_phone": "+15555550111",
            "escalation_settings": {"handoff_on_unknown": True},
            "is_synthetic_demo": True,
        },
        activate=True,
    )

    key = "lead:AMQ-JOURNEY-1001"
    record = {
        "receivedAt": "2026-12-06T08:00:00Z",
        "referenceId": "AMQ-JOURNEY-1001",
        "name": "Journey Lead",
        "company": "Journey Co",
        "email": "journey.lead@example.invalid",
        "product": "Nova Growth Agent",
        "message": "Book a consult after consent.",
        "consent": True,
        "is_synthetic": True,
        "secret_webhook_token": "must-not-expose",
    }

    def fake_cloudflare_api(path):
        if path.startswith("keys?"):
            return {"success": True, "result": [{"name": key}], "result_info": {}}
        if path.startswith("values/") and unquote(path[7:]) == key:
            return record
        raise AssertionError(f"unexpected Cloudflare path: {path}")

    source = WebsiteKVSource(
        tenant_id=org,
        account_id="account-journey",
        namespace_id="ns-journey",
        token="synthetic-only",
        request_json=fake_cloudflare_api,
    )

    def override_db():
        try:
            yield db
        finally:
            pass

    from app.core.nova.growth_agent.router import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_growth_owner] = _owner
    app.dependency_overrides[website_inquiries.get_website_inquiry_source] = lambda: source
    app.dependency_overrides[get_db] = override_db
    monkeypatch.setattr(
        website_inquiries, "resolve_org", lambda user, requested=None: org
    )

    with TestClient(app) as client:
        # 1) Website inquiry (owner view of consented lead)
        inquiries = client.get("/api/nova/growth-agent/website-inquiries")
        assert inquiries.status_code == 200, inquiries.text
        body = inquiries.json()
        assert body["state"] == "available"
        assert body["complete"] is True
        assert len(body["inquiries"]) == 1
        lead_row = body["inquiries"][0]
        assert lead_row["consent"] is True
        assert lead_row["is_synthetic"] is True
        assert "must-not-expose" not in inquiries.text

        # 2) Owner-approved handoff → CRM persistence + conversation
        handoff = client.post(
            "/api/nova/growth-agent/website-inquiries/handoff",
            json={"source_key": lead_row["source_key"]},
        )
        assert handoff.status_code == 200, handoff.text
        conversation = handoff.json()
        assert conversation["status"] == "handed_off"
        assert conversation["handler"] == "human"
        assert conversation["is_synthetic_demo"] is True
        assert conversation["contact_id"]

        # 3) Owner CRM view
        leads = client.get("/api/nova/growth-agent/leads")
        assert leads.status_code == 200, leads.text
        crm = leads.json()["leads"]
        assert any(row["id"] == conversation["contact_id"] for row in crm)
        contact_id = conversation["contact_id"]
        updated = client.patch(
            f"/api/nova/growth-agent/leads/{contact_id}",
            json={"lead_state": "qualified", "notes": "Owner qualified after consent"},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["lead_state"] == "qualified"

        # 4) Approved booking
        day = None
        for offset in range(1, 10):
            candidate = datetime.now(timezone.utc) + timedelta(days=offset)
            if candidate.weekday() < 5:
                day = candidate.strftime("%Y-%m-%d")
                break
        assert day
        availability = client.get(
            f"/api/nova/growth-agent/availability?service_code=consult&day={day}"
        )
        assert availability.status_code == 200, availability.text
        slots = availability.json()["slots"]
        assert slots, "expected weekday availability slots"
        slot = slots[0]
        booking = client.post(
            "/api/nova/growth-agent/appointments",
            json={
                "contact_id": contact_id,
                "service_code": "consult",
                "starts_at_utc": slot["starts_at_utc"],
                "idempotency_key": f"journey-book-{contact_id}",
                "conversation_id": conversation["id"],
                "is_synthetic_demo": True,
            },
        )
        assert booking.status_code == 200, booking.text
        appt = booking.json()
        assert appt["status"] == "confirmed"
        assert appt["contact_id"] == contact_id

        appointments = client.get("/api/nova/growth-agent/appointments")
        assert appointments.status_code == 200
        assert any(row["id"] == appt["id"] for row in appointments.json()["appointments"])

        # 5) Audit / status
        audit = client.get("/api/nova/growth-agent/audit?limit=50")
        assert audit.status_code == 200, audit.text
        actions = {event["action"] for event in audit.json()["events"]}
        assert "website_inquiry.crm_persist" in actions
        assert "conversation.handoff" in actions
        assert "appointment.book" in actions or "appointment.rebook" in actions

        health = client.get("/api/nova/growth-agent/health")
        assert health.status_code == 200
        flags = health.json()["live_flags"]
        assert flags["sms"] is False
        assert flags["calendar"] is False
        assert flags["voice"] is False
