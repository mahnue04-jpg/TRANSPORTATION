"""Customer pilot acceptance: discovery, two-hour runs, feedback, retention, isolation."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("NOVA_GROWTH_AGENT_ENABLED", "true")

from app.core.nova.growth_agent.customer_pilot import CustomerPilotService, TWO_HOUR_SECONDS
from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService
from app.db.session import Base


ORG_A = "pilot-org-a"
ORG_B = "pilot-org-b"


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


def _activate(svc: GrowthAgentService, org: str, owner: str = "owner-1") -> None:
    svc.upsert_profile(
        org,
        owner,
        {
            "business_name": f"Pilot Biz {org}",
            "website": "https://pilot.example.invalid",
            "timezone": "America/Chicago",
            "operating_hours": {"mon_fri": "09:00-17:00"},
            "services": [{"code": "consult", "name": "Consult", "duration_minutes": 30}],
            "faqs": [{"id": "f1", "question": "Hours?", "keywords": ["hours"], "answer": "9-5"}],
            "contact_email": "owner@pilot.example.invalid",
            "handoff_phone": "+15555550100",
            "escalation_settings": {"handoff_on_unknown": True},
        },
        activate=True,
    )


def test_discover_dedupe_opt_out_and_tenant_isolation(db_session):
    growth = GrowthAgentService(db_session)
    _activate(growth, ORG_A)
    _activate(growth, ORG_B)
    pilot_a = CustomerPilotService(db_session)
    pilot_b = CustomerPilotService(db_session)

    first = pilot_a.discover_leads(
        ORG_A,
        actor_id="owner-1",
        prospects=[
            {
                "name": "Alex Prospect",
                "email": "alex@example.invalid",
                "company": "Alex Co",
                "consent": True,
            },
            {
                "name": "No Consent",
                "email": "nocon@example.invalid",
                "consent": False,
            },
        ],
    )
    assert first["discovered_count"] == 1
    assert first["rejected_count"] == 1
    assert first["live_outreach_authorized"] is False

    dup = pilot_a.discover_leads(
        ORG_A,
        actor_id="owner-1",
        prospects=[
            {
                "name": "Alex Prospect",
                "email": "alex@example.invalid",
                "consent": True,
            }
        ],
    )
    assert dup["duplicate_count"] == 1
    assert dup["discovered_count"] == 0

    contact_id = first["leads"][0]["contact_id"]
    opted = pilot_a.opt_out_lead(ORG_A, contact_id, actor_id="owner-1")
    assert opted["opted_out"] is True
    assert opted["do_not_contact"] is True

    after_opt = pilot_a.discover_leads(
        ORG_A,
        actor_id="owner-1",
        prospects=[
            {
                "name": "Alex Prospect",
                "email": "alex@example.invalid",
                "consent": True,
            }
        ],
    )
    assert after_opt["opted_out_count"] == 1

    other = pilot_b.discover_leads(
        ORG_B,
        actor_id="owner-2",
        prospects=[
            {
                "name": "Alex Prospect",
                "email": "alex@example.invalid",
                "consent": True,
            }
        ],
    )
    assert other["discovered_count"] == 1
    dash_a = pilot_a.dashboard(ORG_A)
    dash_b = pilot_b.dashboard(ORG_B)
    assert dash_a["leads"] == 1
    assert dash_b["leads"] == 1
    assert dash_a["enterprise_readback"]["commercial_products_path"] == "/api/nova/commercial-products"


def test_two_hour_run_logs_and_kill_switch(db_session):
    growth = GrowthAgentService(db_session)
    _activate(growth, ORG_A)
    pilot = CustomerPilotService(db_session)
    pilot.discover_leads(
        ORG_A,
        actor_id="owner-1",
        prospects=[
            {
                "name": "Blake Lead",
                "email": "blake@example.invalid",
                "consent": True,
            }
        ],
    )
    now = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)
    run = pilot.run_two_hour_window(
        ORG_A, actor_id="owner-1", window_kind="prospecting", now=now
    )
    assert run["status"] == "SUCCEEDED"
    assert run["window_seconds"] == TWO_HOUR_SECONDS
    assert run["followups_queued"] == 1
    assert run["live_send_authorized"] is False
    logs = pilot.list_run_logs(ORG_A)
    assert len(logs) == 1
    assert logs[0]["status"] == "SUCCEEDED"

    killed = pilot.run_two_hour_window(
        ORG_A, actor_id="owner-1", window_kind="reply", now=now, kill_switch=True
    )
    assert killed["status"] == "KILLED"
    with pytest.raises(GrowthAgentError):
        pilot.run_two_hour_window(ORG_A, actor_id="owner-1", window_kind="prospecting", now=now)


def test_feedback_sets_retention_due_dates(db_session):
    growth = GrowthAgentService(db_session)
    _activate(growth, ORG_A)
    pilot = CustomerPilotService(db_session)
    discovered = pilot.discover_leads(
        ORG_A,
        actor_id="owner-1",
        prospects=[
            {
                "name": "Casey Customer",
                "email": "casey@example.invalid",
                "consent": True,
            }
        ],
    )
    contact_id = discovered["leads"][0]["contact_id"]
    feedback = pilot.record_feedback(
        ORG_A,
        contact_id=contact_id,
        actor_id="owner-1",
        satisfaction_score=5,
        comment="Great consult",
        repeat_service_intent=True,
    )
    assert feedback["satisfaction_score"] == 5
    assert feedback["repeat_service_intent"] is True
    assert feedback["retention_follow_up_id"]
    followups = pilot.list_retention_followups(ORG_A, status="scheduled")
    assert len(followups) == 1
    assert followups[0]["reason"] == "post_feedback_retention"
    listed = pilot.list_feedback(ORG_A)
    assert listed[0]["comment"] == "Great consult"


def test_schedules_tick_independent_windows_and_not_due(db_session):
    growth = GrowthAgentService(db_session)
    _activate(growth, ORG_A)
    pilot = CustomerPilotService(db_session)
    pilot.discover_leads(
        ORG_A,
        actor_id="owner-1",
        prospects=[{"name": "Sam", "email": "sam@example.invalid", "consent": True}],
    )
    now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
    first = pilot.tick_schedules(ORG_A, actor_id="owner-1", now=now, force=True)
    assert len(first["executed"]) == 2
    kinds = {item["window_kind"] for item in first["executed"]}
    assert kinds == {"prospecting", "reply"}
    assert first["live_send_authorized"] is False
    second = pilot.tick_schedules(ORG_A, actor_id="owner-1", now=now)
    assert second["executed"] == []
    assert all(item["reason"] == "not_due" for item in second["skipped"])
    later = datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc)
    third = pilot.tick_schedules(ORG_A, actor_id="owner-1", now=later)
    assert len(third["executed"]) == 2


def test_discover_from_inquiries_marks_genuine_and_dedupes(db_session):
    growth = GrowthAgentService(db_session)
    _activate(growth, ORG_A)
    pilot = CustomerPilotService(db_session)
    result = pilot.discover_from_inquiries(
        ORG_A,
        actor_id="owner-1",
        inquiries=[
            {
                "name": "Jordan Genuine",
                "email": "jordan@biz.example",
                "company": "Jordan LLC",
                "consent": True,
                "source_system": "cloudflare_amicor_leads",
                "is_synthetic": False,
            },
            {
                "name": "No Consent",
                "email": "nope@biz.example",
                "consent": False,
                "source_system": "cloudflare_amicor_leads",
            },
        ],
    )
    assert result["discovered_count"] == 1
    assert result["source"] == "website_inquiry_qualification"
    from app.core.nova.growth_agent.models import GaContact, GaLeadEvent

    contact = db_session.query(GaContact).filter_by(organization_id=ORG_A).one()
    assert contact.is_synthetic_demo is False
    event = (
        db_session.query(GaLeadEvent)
        .filter_by(organization_id=ORG_A, contact_id=contact.id, event_type="discovered_qualified")
        .one()
    )
    assert event.payload_json.get("source") == "cloudflare_amicor_leads"
    again = pilot.discover_from_inquiries(
        ORG_A,
        actor_id="owner-1",
        inquiries=[
            {
                "name": "Jordan Genuine",
                "email": "jordan@biz.example",
                "consent": True,
                "source_system": "cloudflare_amicor_leads",
                "is_synthetic": False,
            }
        ],
    )
    assert again["duplicate_count"] == 1


def test_jordan_demo_placeholders_are_synthetic(db_session):
    growth = GrowthAgentService(db_session)
    _activate(growth, ORG_A)
    pilot = CustomerPilotService(db_session)
    result = pilot.discover_leads(
        ORG_A,
        actor_id="owner-1",
        prospects=[
            {
                "name": "Jordan Lee",
                "email": "jordan@business.example",
                "company": "Jordan Studio",
                "consent": True,
                "source": "cloudflare_amicor_leads",
                "is_synthetic_demo": False,
            }
        ],
    )
    assert result["discovered_count"] == 1
    from app.core.nova.growth_agent.models import GaContact

    contact = db_session.query(GaContact).filter_by(organization_id=ORG_A).one()
    assert contact.is_synthetic_demo is True
    assert result["discovered_count"] == 1


def test_test_checkout_webhook_and_separate_acceptance_evidence(db_session):
    import json
    from app.core.nova.growth_agent.pilot_stripe import (
        FakeGrowthPilotStripeClient,
        set_growth_pilot_stripe_override,
        sign_test_webhook,
    )

    growth = GrowthAgentService(db_session)
    _activate(growth, ORG_A)
    pilot = CustomerPilotService(db_session)
    fake = FakeGrowthPilotStripeClient()
    set_growth_pilot_stripe_override(fake)
    try:
        checkout49 = pilot.create_test_checkout(
            ORG_A,
            actor_id="owner-1",
            offer_id="growth_website_audit_49",
            success_url="https://example.invalid/ok",
            cancel_url="https://example.invalid/cancel",
        )
        checkout99 = pilot.create_test_checkout(
            ORG_A,
            actor_id="owner-1",
            offer_id="growth_monthly_marketing_99",
            success_url="https://example.invalid/ok",
            cancel_url="https://example.invalid/cancel",
        )
        assert checkout49["amount_total"] == 4900
        assert checkout99["amount_total"] == 9900
        assert checkout49["stripe_live_authorized"] is False
        body = {
            "id": "evt_test_1",
            "livemode": False,
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": checkout49["session_id"],
                    "status": "complete",
                    "payment_status": "paid",
                    "livemode": False,
                }
            },
        }
        raw = json.dumps(body).encode("utf-8")
        sig = sign_test_webhook(payload=raw, secret=fake.webhook_secret)
        processed = pilot.apply_test_webhook(payload=raw, sig_header=sig, organization_id=ORG_A)
        assert processed["status"] == "processed"
        dup = pilot.apply_test_webhook(payload=raw, sig_header=sig, organization_id=ORG_A)
        assert dup["status"] == "duplicate"
        e49 = pilot.store_acceptance_evidence(
            ORG_A,
            offer_id="growth_website_audit_49",
            scorecard={
                "acceptance_status": "EXECUTED_TEST_SUPERVISED",
                "executed_at": "2026-12-09T01:00:00Z",
                "session_id": checkout49["session_id"],
            },
            evidence_key="owner-browser-49",
        )
        e99 = pilot.store_acceptance_evidence(
            ORG_A,
            offer_id="growth_monthly_marketing_99",
            scorecard={
                "acceptance_status": "EXECUTED_TEST_SUPERVISED",
                "executed_at": "2026-12-09T02:00:00Z",
                "session_id": checkout99["session_id"],
            },
            evidence_key="owner-browser-99",
        )
        assert e49["verified_checkout"] is True
        assert e99["verified_checkout"] is False
        assert e49["duplicate"] is False
        assert e99["duplicate"] is False
        listed = pilot.list_acceptance_evidence(ORG_A)
        assert listed["audit_49_count"] == 1
        assert listed["monthly_99_count"] == 1
        dash = pilot.dashboard(ORG_A)
        assert dash["metrics"]["acceptance_audit_49"] == 1
        assert dash["metrics"]["acceptance_monthly_99"] == 1
        assert dash["enterprise_readback"]["connected"] is False
        assert dash["enterprise_readback"]["paths_configured"] is True
        assert isinstance(dash["activity"], list)
    finally:
        set_growth_pilot_stripe_override(None)


def test_persistence_restart_opt_out_kill_switch(db_session):
    """Simulate restart by re-binding a new service on the same DB engine."""
    growth = GrowthAgentService(db_session)
    _activate(growth, ORG_A)
    pilot = CustomerPilotService(db_session)
    discovered = pilot.discover_leads(
        ORG_A,
        actor_id="owner-1",
        prospects=[{"name": "Pat", "email": "pat@example.invalid", "consent": True}],
    )
    contact_id = discovered["leads"][0]["contact_id"]
    engine = db_session.get_bind()
    db_session.commit()
    Session = sessionmaker(bind=engine)
    session2 = Session()
    try:
        pilot2 = CustomerPilotService(session2)
        assert pilot2.dashboard(ORG_A)["leads"] == 1
        pilot2.opt_out_lead(ORG_A, contact_id, actor_id="owner-1")
        now = datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc)
        killed = pilot2.run_two_hour_window(
            ORG_A, actor_id="owner-1", window_kind="prospecting", now=now, kill_switch=True
        )
        assert killed["status"] == "KILLED"
        with pytest.raises(GrowthAgentError):
            pilot2.discover_leads(
                ORG_A,
                actor_id="owner-1",
                prospects=[{"name": "New", "email": "new@example.invalid", "consent": True}],
            )
    finally:
        session2.close()
