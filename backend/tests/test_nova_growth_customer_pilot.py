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
