"""Simulated AMICOR business-development cycle. No live send and no spend."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"

from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import live_flags
from app.core.nova.growth_agent.models import (
    GaContact,
    GaEngineOutreach,
    GaEngineProposal,
    GaEngineProspect,
    GaEngineRun,
    GaWebsiteInquiry,
)
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService
from app.db.session import Base

ROOT = Path(__file__).resolve().parents[1]


class Directory:
    def __init__(self, blocked: set[str] | None = None) -> None:
        self.blocked = blocked or set()
        self.calls = 0
        self.ids: dict[str, str] = {}

    def shared_id(self, *, organization_id: str, company: str, title: str, source_url: str) -> str:
        from app.core.nova.work_revenue.providers import opportunity_fingerprint

        return opportunity_fingerprint(
            organization_id=organization_id,
            company_name=company,
            opportunity_title=title,
            source_url=source_url,
        )

    def lookup_detail(self, *, organization_id: str, company: str, title: str, source_url: str) -> dict:
        self.calls += 1
        fingerprint = self.shared_id(
            organization_id=organization_id,
            company=company,
            title=title,
            source_url=source_url,
        )
        if company in self.blocked:
            return {
                "result": "duplicate",
                "fingerprint": fingerprint,
                "opportunity_id": self.ids.get(company, f"NWO-{company}"),
                "shared_opportunity_id": fingerprint,
            }
        return {
            "result": "clear",
            "fingerprint": fingerprint,
            "opportunity_id": None,
            "shared_opportunity_id": fingerprint,
        }

    def lookup(self, *, organization_id: str, company: str, title: str, source_url: str) -> str:
        return str(
            self.lookup_detail(
                organization_id=organization_id,
                company=company,
                title=title,
                source_url=source_url,
            )["result"]
        )

    def known_fingerprints(self, organization_id: str) -> set[str]:
        return {
            self.shared_id(
                organization_id=organization_id,
                company=company,
                title="",
                source_url="",
            )
            for company in self.blocked
        }


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    ensure_growth_agent_schema(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


def _activate(db, org: str) -> None:
    GrowthAgentService(db).upsert_profile(
        org,
        "owner-1",
        {
            "business_name": "AMICOR",
            "website": "https://getamicor.com",
            "timezone": "America/Chicago",
            "operating_hours": {"mon_fri": "09:00-17:00"},
            "services": [{"code": "consult", "name": "Consult", "duration_minutes": 30}],
            "faqs": [{"id": "faq", "question": "What do you offer?", "answer": "Supervised intake."}],
            "contact_email": "owner@amicor.local",
            "escalation_settings": {},
        },
        activate=True,
    )


def _buyer(name: str, **extra) -> dict:
    slug = name.lower().replace(" ", "-")
    record = {
        "company_name": name,
        "title": "CRM support services",
        "source_url": f"https://osp.admin.mn.gov/notice/{slug}",
        "source_name": "Minnesota OSP",
        "summary": (
            "Request for proposal for CRM support and customer relationship management "
            "with customer-support operations, email drafts, and reporting."
        ),
        "country": "US",
        "email": f"ops@{slug}.example",
        "buyer_kind": "contract",
        "provider_id": "mn_osp",
        "job_type": "contract",
        "notice_type": "cn-standard",
        "response_deadline": "2027-12-01",
    }
    record.update(extra)
    return record


def _pilot(db, org: str, directory: Directory | None = None) -> GrowthEngine:
    _activate(db, org)
    engine = GrowthEngine(db, directory or Directory())
    engine.save_settings(org, {"preset": "amicor", "approved_channels": ["email"]})
    return engine


def test_live_outreach_flag_stays_off():
    assert live_flags()["ENGINE_LIVE_OUTREACH"] is False
    assert live_flags()["REAL_EMAIL_SEND"] is False
    assert live_flags()["BULK_COLD_OUTREACH"] is False


def test_complete_cycle_qualifies_without_sending_or_spending(db):
    directory = Directory({"Known Buyer"})
    engine = _pilot(db, "org-a", directory)
    moment = datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)
    report = engine.run(
        "org-a",
        now=moment,
        records=[
            _buyer("Harbor Clinics"),
            _buyer("Harbor Clinics"),
            _buyer("Known Buyer"),
            _buyer("Secret Co", summary="SSN 123-45-6789"),
            _buyer("Snack Cart", title="Office snacks", summary="Catering only"),
            _buyer("North Clinics", country="DE"),
        ],
        replies=[],
        actor_user_id="owner-1",
    )
    assert report["qualified"] == 2
    assert report["duplicates"] == 2
    assert report["disqualified"] == 2
    assert report["messages_sent"] == 0
    assert report["cost_usd"] == 0
    assert report["live_send"] is False
    assert report["charge"] is False
    assert report["work_revenue"]["duplicates"] == 1
    assert directory.calls >= 1
    drafts = db.query(GaEngineOutreach).filter_by(organization_id="org-a").all()
    assert drafts
    assert all(row.messages_sent is False for row in drafts)
    assert all(row.status == "held_consent" for row in drafts)
    assert db.query(GaEngineProspect).filter_by(company_name="Secret Co").count() == 0

    prospect = db.query(GaEngineProspect).filter_by(organization_id="org-a", company_name="Harbor Clinics").one()
    reply = engine.record_reply(
        "org-a",
        prospect_id=prospect.id,
        text="Yes, please schedule a consultation.",
        now=moment,
        actor_user_id="owner-1",
    )
    assert reply["appointment_created"] is True
    assert reply["proposal_created"] is True
    assert reply["handoff_status"] == "operations_fulfillment_prepared"
    assert reply["messages_sent"] == 0
    assert reply["charge"] is False
    proposal = db.query(GaEngineProposal).filter_by(prospect_id=prospect.id).one()
    assert proposal.price_approved is False
    assert proposal.charge is False
    assert proposal.status == "owner_approval_required"

    again = engine.run(
        "org-a",
        now=moment,
        records=[_buyer("Harbor Clinics")],
        replies=[],
        actor_user_id="owner-1",
    )
    assert again["duplicate"] is True
    assert again["messages_sent"] == 0


def test_daily_cap_opt_out_quiet_hours_and_tenant_isolation(db):
    engine = _pilot(db, "org-cap")
    records = [_buyer(f"Buyer {index}") for index in range(21)]
    capped = engine.run(
        "org-cap",
        now=datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc),
        records=records,
        replies=[],
        actor_user_id="owner-1",
    )
    assert capped["qualified"] == 20
    assert capped["capped"] == 1
    assert capped["cap"] == 20
    assert capped["messages_sent"] == 0

    opt = _pilot(db, "org-opt")
    first = opt.run(
        "org-opt",
        now=datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc),
        records=[_buyer("River Works")],
        replies=[],
        actor_user_id="owner-1",
    )
    assert first["qualified"] == 1
    prospect = db.query(GaEngineProspect).filter_by(organization_id="org-opt").one()
    stopped = opt.record_reply(
        "org-opt",
        prospect_id=prospect.id,
        text="STOP. Do not contact this organization.",
        now=datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc),
        actor_user_id="owner-1",
    )
    assert stopped["reply_class"] == "opt_out"
    contact = db.query(GaContact).filter_by(id=prospect.contact_id).one()
    assert contact.do_not_contact is True
    nxt = opt.run(
        "org-opt",
        now=datetime(2026, 12, 1, 16, 0, tzinfo=timezone.utc),
        records=[_buyer("River Works")],
        replies=[],
        actor_user_id="owner-1",
    )
    assert nxt["qualified"] == 0
    assert nxt["duplicates"] == 1
    assert db.query(GaEngineOutreach).filter_by(organization_id="org-opt", kind="follow_up").count() == 0

    quiet = _pilot(db, "org-quiet")
    quiet_report = quiet.run(
        "org-quiet",
        now=datetime(2026, 12, 1, 4, 30, tzinfo=timezone.utc),
        records=[_buyer("Night Clinic", marketing_consent=True)],
        replies=[],
        actor_user_id="owner-1",
    )
    draft = db.query(GaEngineOutreach).filter_by(organization_id="org-quiet").one()
    assert quiet_report["messages_sent"] == 0
    assert draft.status == "draft_quiet_hours"
    assert draft.messages_sent is False
    assert draft.scheduled_for is not None

    other = _pilot(db, "org-b")
    paused = _pilot(db, "org-paused")
    paused.set_pause("org-paused", paused=True, actor_user_id="owner-1")
    held = paused.run(
        "org-paused",
        now=datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc),
        records=[_buyer("Paused Buyer")],
        replies=[],
        actor_user_id="owner-1",
    )
    assert held["paused"] is True
    assert held["qualified"] == 0
    assert db.query(GaEngineProspect).filter_by(organization_id="org-paused").count() == 0
    isolated = other.run(
        "org-b",
        now=datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc),
        records=[_buyer("River Works")],
        replies=[],
        actor_user_id="owner-1",
    )
    assert isolated["qualified"] == 1
    assert isolated["organization_id"] == "org-b"


def test_schedule_stays_off_and_failed_run_recovers(db, monkeypatch):
    monkeypatch.delenv("NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED", raising=False)
    engine = _pilot(db, "org-recover")
    tick = engine.scheduled_tick(
        "org-recover",
        now=datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc),
        actor_user_id="owner-1",
    )
    assert tick["status"] == "schedule_disabled"
    assert tick["messages_sent"] == 0
    assert db.query(GaEngineRun).count() == 0

    calls = {"n": 0}
    real = engine._execute

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("temporary storage")
        return real(*args, **kwargs)

    engine._execute = flaky
    moment = datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)
    with pytest.raises(GrowthAgentError):
        engine.run("org-recover", now=moment, records=[_buyer("Recover Co")], replies=[], actor_user_id="owner-1")
    failed = db.query(GaEngineRun).filter_by(organization_id="org-recover").one()
    assert failed.status == "failed"
    assert failed.attempt_number == 1
    recovered = engine.run(
        "org-recover",
        now=moment,
        records=[_buyer("Recover Co")],
        replies=[],
        actor_user_id="owner-1",
    )
    assert recovered["qualified"] == 1
    assert recovered["messages_sent"] == 0
    assert failed.attempt_number == 2

    stale_engine = GrowthEngine(db)
    # Window key follows the profile timezone, so pin lease age to that clock
    # (not wall-clock utcnow) to keep stale recovery deterministic.
    pinned = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)
    stale_updated = (pinned - timedelta(hours=2)).replace(tzinfo=None)
    stale = GaEngineRun(
        id="stale-run",
        organization_id="org-stale",
        window_key="2026-11-30",
        status="running",
        attempt_number=1,
        max_attempts=3,
        result_json={},
        updated_at=stale_updated,
    )
    _activate(db, "org-stale")
    GrowthEngine(db).save_settings("org-stale", {"preset": "amicor"})
    db.add(stale)
    db.commit()
    stale.window_key = stale_engine._window_key("org-stale", pinned)
    stale.updated_at = stale_updated
    db.commit()
    resumed = stale_engine.run("org-stale", now=pinned, records=[], replies=[], actor_user_id="owner-1")
    assert resumed["status"] == "reported"
    assert resumed["messages_sent"] == 0
    assert stale.attempt_number == 2


def test_customer_inquiry_is_reused_and_verification_is_not(db):
    engine = _pilot(db, "org-inbound")
    db.add(GaWebsiteInquiry(
        id="inq-customer",
        organization_id="org-inbound",
        source_key="lead:customer-1",
        name="North Works",
        email="ada@northworks.example",
        company="North Works",
        product="crm support",
        message="Please review CRM support.",
        source="getamicor.com",
        consent=True,
        is_synthetic=False,
        status="needs_review",
    ))
    db.add(GaWebsiteInquiry(
        id="inq-verify",
        organization_id="org-inbound",
        source_key="lead:verify-1",
        name="Growth Launch Check",
        email="check@example.com",
        company="Example Check",
        product="crm support",
        message="verification",
        source="getamicor.com",
        consent=True,
        is_synthetic=False,
        status="needs_review",
    ))
    db.commit()
    report = engine.run(
        "org-inbound",
        now=datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc),
        records=[],
        replies=[],
        actor_user_id="owner-1",
    )
    names = {row.company_name for row in db.query(GaEngineProspect).filter_by(organization_id="org-inbound")}
    assert report["qualified"] == 1
    assert "North Works" in names
    assert "Example Check" not in names
    assert report["messages_sent"] == 0


def test_owner_controls_are_present_and_customer_purchase_remains():
    owner = (ROOT / "static/nova-growth/owner.html").read_text(encoding="utf-8")
    customer = (ROOT / "static/nova-growth/index.html").read_text(encoding="utf-8")
    assert "Emergency pause" in owner
    assert "Apply AMICOR pilot" in owner
    assert "Subscribe — $79/month" not in owner
    assert 'id="prepare-checkout"' not in owner
    assert "Subscribe — $79/month" in customer
