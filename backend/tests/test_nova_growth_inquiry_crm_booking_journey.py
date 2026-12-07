"""End-to-end: inquiry → consent → lead/CRM → owner view → approved booking → audit.

Also covers 401/403/tenant negative gates. Synthetic fixtures only; no live
Cloudflare, messaging, calendar, or paid providers.
"""

from __future__ import annotations

import os
from datetime import date, timedelta
from urllib.parse import unquote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("NOVA_GROWTH_AGENT_ENABLED", "true")

from app.auth import UserContext
from app.core.nova.growth_agent import website_inquiries
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService
from app.core.nova.growth_agent.tenant import require_growth_owner
from app.core.nova.growth_agent.website_kv_source import WebsiteKVSource
from app.db.session import Base, get_db


ORG = "journey-org"
OTHER_ORG = "other-tenant-org"


@pytest.fixture()
def db_session():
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


def _owner(org: str = ORG) -> UserContext:
    return UserContext(
        user_id="journey-owner",
        email="owner@example.invalid",
        role="admin",
        organization_id=org,
    )


def _dispatcher(org: str = ORG) -> UserContext:
    return UserContext(
        user_id="journey-dispatcher",
        email="dispatcher@example.invalid",
        role="dispatcher",
        organization_id=org,
    )


def _ready_profile(svc: GrowthAgentService, org: str) -> None:
    svc.upsert_profile(
        org,
        "journey-owner",
        {
            "business_name": "Journey Biz",
            "website": "https://journey.example.invalid",
            "timezone": "America/Chicago",
            "operating_hours": {"mon_fri": "09:00-17:00"},
            "services": [{"code": "consult", "name": "Consult", "duration_minutes": 30}],
            "faqs": [{"id": "f1", "question": "Hours?", "keywords": ["hours"], "answer": "9-5"}],
            "contact_email": "owner@journey.example.invalid",
            "handoff_phone": "+15555550111",
            "escalation_settings": {"handoff_on_unknown": True},
        },
        activate=True,
    )


def _inquiry_record(*, consent: bool = True, synthetic: bool = True) -> dict:
    return {
        "receivedAt": "2026-12-06T08:00:00Z",
        "referenceId": "AMQ-JOURNEY-1",
        "name": "Journey Customer",
        "company": "Journey Co",
        "email": "journey.customer@example.invalid",
        "product": "Nova Growth Agent",
        "message": "Please book a consult after consent.",
        "consent": consent,
        "is_synthetic": synthetic,
        "secret_webhook_token": "must-not-expose",
    }


def _build_client(db_session, *, owner: UserContext | None = None, record: dict | None = None):
    key = "lead:AMQ-JOURNEY-1"
    payload = record or _inquiry_record()

    def fake_cloudflare_api(path):
        if path.startswith("keys?"):
            return {"success": True, "result": [{"name": key}], "result_info": {}}
        if path.startswith("values/") and unquote(path[7:]) == key:
            return payload
        raise AssertionError(f"unexpected Cloudflare path {path}")

    source = WebsiteKVSource(
        tenant_id=ORG,
        account_id="account-journey",
        namespace_id="ns-journey",
        token="synthetic-only",
        request_json=fake_cloudflare_api,
    )

    from app.core.nova.growth_agent.router import router

    app = FastAPI()
    app.include_router(router)

    def _db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _db
    if owner is not None:
        app.dependency_overrides[require_growth_owner] = lambda: owner
    app.dependency_overrides[website_inquiries.get_website_inquiry_source] = lambda: source
    return app, key, payload


def test_inquiry_consent_crm_owner_booking_audit_journey(db_session, monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_DEMO_MODE", "true")
    monkeypatch.setenv("NOVA_GROWTH_SYNTHETIC_INQUIRY_HANDOFF", "true")
    monkeypatch.setattr(
        website_inquiries,
        "resolve_org",
        lambda user, requested=None: ORG,
    )
    svc = GrowthAgentService(db_session)
    _ready_profile(svc, ORG)

    app, key, _record = _build_client(db_session, owner=_owner())
    with TestClient(app) as client:
        # 1) Owner views consented inquiry inbox
        inbox = client.get("/api/nova/growth-agent/website-inquiries")
        assert inbox.status_code == 200, inbox.text
        body = inbox.json()
        assert body["state"] == "available"
        assert body["complete"] is True
        assert len(body["inquiries"]) == 1
        lead = body["inquiries"][0]
        assert lead["source_key"] == key
        assert lead["consent"] is True
        assert lead["is_synthetic"] is True
        assert "must-not-expose" not in inbox.text

        # 2) Owner approves handoff → CRM lead + consent + conversation
        handoff = client.post(
            "/api/nova/growth-agent/website-inquiries/handoff",
            json={"source_key": key},
        )
        assert handoff.status_code == 200, handoff.text
        conversation = handoff.json()
        assert conversation["status"] == "handed_off"
        assert conversation["handler"] == "human"
        assert conversation["is_synthetic_demo"] is True
        contact_id = conversation["contact_id"]
        assert contact_id

        # Idempotent re-approval
        assert client.post(
            "/api/nova/growth-agent/website-inquiries/handoff",
            json={"source_key": key},
        ).json() == conversation

        # 3) Owner CRM view shows consented lead
        leads = client.get("/api/nova/growth-agent/leads")
        assert leads.status_code == 200, leads.text
        crm = leads.json()["leads"]
        assert any(row["id"] == contact_id for row in crm)
        matched = next(row for row in crm if row["id"] == contact_id)
        assert matched["lead_state"] == "contacted"
        assert matched["is_synthetic_demo"] is True

        # Consent evidence persisted
        consents = svc.consent_records_for(ORG, contact_id)
        assert any(
            c["purpose"] == "transactional" and c["status"] == "opted_in" for c in consents
        )

        # 4) Owner books approved appointment for the CRM lead
        day = (date.today() + timedelta(days=1)).isoformat()
        availability = client.get(
            "/api/nova/growth-agent/availability",
            params={"service_code": "consult", "day": day},
        )
        assert availability.status_code == 200, availability.text
        slots = availability.json()["slots"]
        assert slots, availability.text
        slot = slots[0]["starts_at_utc"]

        booked = client.post(
            "/api/nova/growth-agent/appointments",
            json={
                "contact_id": contact_id,
                "service_code": "consult",
                "starts_at_utc": slot,
                "idempotency_key": f"journey-book-{contact_id}-{slot}",
                "conversation_id": conversation["id"],
                "is_synthetic_demo": True,
            },
        )
        assert booked.status_code == 200, booked.text
        appointment = booked.json()
        assert appointment["status"] == "confirmed"
        assert appointment["contact_id"] == contact_id
        assert appointment["calendar_sync"]["live"] is False
        assert appointment["is_synthetic_demo"] is True

        # Idempotent booking replay
        replay = client.post(
            "/api/nova/growth-agent/appointments",
            json={
                "contact_id": contact_id,
                "service_code": "consult",
                "starts_at_utc": slot,
                "idempotency_key": f"journey-book-{contact_id}-{slot}",
                "conversation_id": conversation["id"],
                "is_synthetic_demo": True,
            },
        )
        assert replay.status_code == 200
        assert replay.json()["id"] == appointment["id"]

        # CRM reflects booked state
        leads_after = client.get("/api/nova/growth-agent/leads")
        booked_lead = next(row for row in leads_after.json()["leads"] if row["id"] == contact_id)
        assert booked_lead["lead_state"] == "booked"

        # 4b) Reschedule → cancel → rebook (appointment management)
        later_slots = client.get(
            "/api/nova/growth-agent/availability",
            params={"service_code": "consult", "day": day},
        ).json()["slots"]
        later = next(
            (s["starts_at_utc"] for s in later_slots if s["starts_at_utc"] != slot),
            None,
        )
        if later is None and len(later_slots) >= 1:
            # Fall back to next day if only one slot on the original day.
            day2 = (date.today() + timedelta(days=2)).isoformat()
            later_slots = client.get(
                "/api/nova/growth-agent/availability",
                params={"service_code": "consult", "day": day2},
            ).json()["slots"]
            later = later_slots[0]["starts_at_utc"] if later_slots else None
        assert later, "need a second slot for reschedule coverage"
        rescheduled = client.post(
            f"/api/nova/growth-agent/appointments/{appointment['id']}/reschedule",
            json={
                "starts_at_utc": later,
                "idempotency_key": f"journey-reschedule-{appointment['id']}",
            },
        )
        assert rescheduled.status_code == 200, rescheduled.text
        assert rescheduled.json()["starts_at_utc"] == later

        cancelled = client.post(
            f"/api/nova/growth-agent/appointments/{appointment['id']}/cancel",
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] in {"cancelled", "canceled"}

        rebook = client.post(
            "/api/nova/growth-agent/appointments",
            json={
                "contact_id": contact_id,
                "service_code": "consult",
                "starts_at_utc": slot,
                "idempotency_key": f"journey-rebook-{contact_id}-{slot}",
                "conversation_id": conversation["id"],
                "is_synthetic_demo": True,
            },
        )
        assert rebook.status_code == 200, rebook.text
        assert rebook.json()["id"] != appointment["id"]
        assert rebook.json()["status"] == "confirmed"

        # 4c) Owner handoff queue ack/resolve
        created_handoff = client.post(
            "/api/nova/growth-agent/handoffs",
            json={
                "reason": "caller_requested_human",
                "summary": "Synthetic journey handoff",
                "channel": "voice",
                "contact_id": contact_id,
                "conversation_id": conversation["id"],
                "priority": "normal",
            },
        )
        assert created_handoff.status_code == 200, created_handoff.text
        handoff_id = created_handoff.json()["id"]
        listed = client.get("/api/nova/growth-agent/handoffs", params={"status": "open"})
        assert listed.status_code == 200
        assert any(row["id"] == handoff_id for row in listed.json()["handoffs"])
        ack = client.post(f"/api/nova/growth-agent/handoffs/{handoff_id}/acknowledge")
        assert ack.status_code == 200, ack.text
        assert ack.json()["status"] == "acknowledged"
        resolved = client.post(f"/api/nova/growth-agent/handoffs/{handoff_id}/resolve")
        assert resolved.status_code == 200, resolved.text
        assert resolved.json()["status"] == "resolved"

        # 5) Audit trail covers consent handoff + booking
        audit = client.get("/api/nova/growth-agent/audit")
        assert audit.status_code == 200, audit.text
        actions = {row["action"] for row in audit.json()["events"]}
        assert "lead.website_inquiry_consent" in actions
        assert "conversation.handoff" in actions
        assert "appointment.book" in actions or "appointment.rebook" in actions


def test_inquiry_journey_rejects_unauthenticated_and_non_owner(db_session, monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_DEMO_MODE", "true")
    monkeypatch.setenv("NOVA_GROWTH_SYNTHETIC_INQUIRY_HANDOFF", "true")
    monkeypatch.setattr(
        website_inquiries,
        "resolve_org",
        lambda user, requested=None: ORG,
    )
    _ready_profile(GrowthAgentService(db_session), ORG)

    # Unauthenticated — no owner override
    app, key, _ = _build_client(db_session, owner=None)
    with TestClient(app) as client:
        assert client.get("/api/nova/growth-agent/website-inquiries").status_code in {401, 403, 404}
        assert client.get("/api/nova/growth-agent/leads").status_code in {401, 403, 404}
        assert client.post(
            "/api/nova/growth-agent/website-inquiries/handoff",
            json={"source_key": key},
        ).status_code in {401, 403, 404}
        assert client.get("/api/nova/growth-agent/audit").status_code in {401, 403, 404}

    # Authenticated non-owner role
    app2, key2, _ = _build_client(db_session, owner=_dispatcher())
    with TestClient(app2) as client:
        # require_growth_owner override bypasses role gate in this synthetic app,
        # so assert the real dependency gate separately below and deny via tenant
        # mismatch here by forcing resolve_org to raise CrossTenant-equivalent 403.
        monkeypatch.setattr(
            website_inquiries,
            "resolve_org",
            lambda user, requested=None: (_ for _ in ()).throw(
                __import__(
                    "app.core.nova.growth_agent.errors", fromlist=["CrossTenantError"]
                ).CrossTenantError()
            ),
        )
        denied = client.get("/api/nova/growth-agent/website-inquiries")
        assert denied.status_code == 403


def test_require_growth_owner_role_and_tenant_gates():
    """Direct dependency checks for 401/403/tenant without HTTP app overrides."""
    from fastapi import HTTPException

    from app.core.nova.growth_agent.tenant import require_growth_owner

    with pytest.raises(HTTPException) as missing_tenant:
        require_growth_owner(
            UserContext(
                user_id="u1",
                email="a@example.invalid",
                role="admin",
                organization_id=None,
            )
        )
    assert missing_tenant.value.status_code == 403

    with pytest.raises(HTTPException) as bad_role:
        require_growth_owner(_dispatcher())
    assert bad_role.value.status_code == 403


def test_cross_tenant_booking_and_lead_access_denied(db_session):
    svc = GrowthAgentService(db_session)
    _ready_profile(svc, ORG)
    _ready_profile(svc, OTHER_ORG)

    contact = svc._upsert_contact(
        ORG,
        name="Owned Lead",
        email="owned@example.invalid",
        channel="web",
        source="fixture",
        consent_transactional=True,
        is_synthetic_demo=True,
    )
    db_session.commit()

    from app.core.nova.growth_agent.errors import GrowthAgentError

    with pytest.raises(GrowthAgentError) as exc:
        svc.update_lead(OTHER_ORG, contact.id, lead_state="qualified", actor_user_id="intruder")
    assert exc.value.http_status == 404

    day = (date.today() + timedelta(days=1)).isoformat()
    slots = svc.list_availability(ORG, service_code="consult", day=day)["slots"]
    assert slots
    with pytest.raises(GrowthAgentError) as book_exc:
        svc.book_appointment(
            OTHER_ORG,
            contact_id=contact.id,
            service_code="consult",
            starts_at_utc=slots[0]["starts_at_utc"],
            idempotency_key="cross-tenant-book",
            actor_user_id="intruder",
            is_synthetic_demo=True,
        )
    assert book_exc.value.http_status in {403, 404}


def test_no_consent_blocks_handoff(db_session, monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_DEMO_MODE", "true")
    monkeypatch.setenv("NOVA_GROWTH_SYNTHETIC_INQUIRY_HANDOFF", "true")
    monkeypatch.setattr(
        website_inquiries,
        "resolve_org",
        lambda user, requested=None: ORG,
    )
    _ready_profile(GrowthAgentService(db_session), ORG)
    app, key, record = _build_client(
        db_session,
        owner=_owner(),
        record=_inquiry_record(consent=False),
    )
    with TestClient(app) as client:
        denied = client.post(
            "/api/nova/growth-agent/website-inquiries/handoff",
            json={"source_key": key},
        )
        assert denied.status_code == 409
        assert client.get("/api/nova/growth-agent/leads").json()["leads"] == []
        record["consent"] = True


def test_marketing_opt_out_after_intake_preserves_transactional(db_session, monkeypatch):
    """E2E: consented intake → CRM → marketing opt-out suppresses follow-up, not ack."""
    monkeypatch.setenv("NOVA_GROWTH_AGENT_DEMO_MODE", "true")
    monkeypatch.setenv("NOVA_GROWTH_SYNTHETIC_INQUIRY_HANDOFF", "true")
    monkeypatch.setattr(
        website_inquiries,
        "resolve_org",
        lambda user, requested=None: ORG,
    )
    svc = GrowthAgentService(db_session)
    _ready_profile(svc, ORG)
    app, key, _record = _build_client(db_session, owner=_owner())
    with TestClient(app) as client:
        handoff = client.post(
            "/api/nova/growth-agent/website-inquiries/handoff",
            json={"source_key": key},
        )
        assert handoff.status_code == 200, handoff.text
        contact_id = handoff.json()["contact_id"]

    svc.record_consent(
        ORG,
        contact_id=contact_id,
        channel="email",
        purpose="marketing",
        status="opted_out",
        collection_source="owner_opt_out",
        actor_user_id="journey-owner",
    )
    db_session.commit()
    from app.core.nova.growth_agent.models import GaContact

    row = svc._org_query(GaContact, ORG).filter_by(id=contact_id).one()
    assert row.do_not_contact is False

    mkt = svc.preview_workflow(ORG, workflow_code="post_service_followup", contact_id=contact_id)
    suppressed = svc.approve_and_execute_workflow(
        ORG,
        run_id=mkt["run_id"],
        dry_run=True,
        idempotency_key=f"journey-optout-mkt-{contact_id}",
    )
    assert suppressed["status"] == "suppressed" or any(
        a.get("status") == "suppressed" for a in suppressed.get("attempts", [])
    )
    ack = svc.preview_workflow(ORG, workflow_code="inquiry_ack", contact_id=contact_id)
    executed = svc.approve_and_execute_workflow(
        ORG,
        run_id=ack["run_id"],
        dry_run=True,
        idempotency_key=f"journey-optout-ack-{contact_id}",
    )
    assert executed["status"] == "completed"
    assert any(a.get("status") == "sent_mock" for a in executed["attempts"])
