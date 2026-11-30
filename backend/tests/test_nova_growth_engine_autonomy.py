"""Independent discovery, durable schedule, mock email, and local migration rehearsal."""

from __future__ import annotations

import importlib.util
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"

from app.core.nova.growth_agent.authorized_mail import AuthorizedInbox, _owner_mailbox_replies, mailbox_connection_status
from app.core.nova.growth_agent.engine_release import ACTIVATION, ENGINE_TABLES, SQL_PATH, apply_standalone_sql
from app.core.nova.growth_agent.providers.base import DeliveryResult
from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.engine_schedule import EngineScheduleLoop, start_runtime_engine_schedule
from app.core.nova.growth_agent.engine_sources import (
    PermittedResearch,
    ReplyMailbox,
    _matching_terms,
    _ted_notices,
    _uk_notices,
    assess_opportunity,
    buyers_from_public_jobs,
    qualify_public_opportunities,
    service_queries,
)
from app.core.nova.growth_agent.engine_release import rehearse_cutover
from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import REAL_EMAIL_SEND, live_flags
from app.core.nova.growth_agent.models import GaEngineOutreach, GaEngineProspect, GaEngineRun
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService
from app.db.session import Base
from tests.test_nova_growth_engine import Directory, _activate

MIGRATION = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "20261130_nova_ga_engine.py"
DAY = datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)
QUIET = datetime(2026, 12, 1, 4, 30, tzinfo=timezone.utc)


def _jobs():
    return [
        {
            "title": "CRM support solicitation",
            "company_name": "Harbor Clinics",
            "description": (
                "Request for proposal for CRM support and customer-support operations "
                "including email drafts, reporting, and website updates across clinic sites."
            ),
            "url": "https://osp.admin.mn.gov/notice/harbor-clinics",
            "source_attribution": "Minnesota OSP",
            "provider_id": "mn_osp",
            "candidate_required_location": "USA",
            "email": "ops@harborclinics.example",
            "job_type": "contract",
            "response_deadline": "2027-06-01",
        },
        {
            "title": "Software development services",
            "company_name": "Lisbon Works",
            "description": (
                "Request for proposal for software development services with web support, "
                "reporting, and document preparation."
            ),
            "url": "https://projects.worldbank.org/en/projects-operations/procurement-detail/OPTEST001",
            "source_attribution": "World Bank",
            "provider_id": "world_bank",
            "candidate_required_location": "Portugal",
            "email": "ops@lisbonworks.example",
            "job_type": "contract",
            "response_deadline": "2027-07-01",
            "compensation_text": "250000 USD",
        },
        {
            "title": "Pastry chef",
            "company_name": "Snack Cart",
            "description": "Bake bread for a local cart.",
            "url": "https://remotive.com/remote-jobs/snack-cart",
            "candidate_required_location": "France",
        },
        {
            "title": "CRM support records",
            "company_name": "Secret Co",
            "description": "SSN 123-45-6789 on file for CRM support and customer-support operations.",
            "url": "https://osp.admin.mn.gov/notice/secret-co",
            "provider_id": "mn_osp",
            "candidate_required_location": "USA",
            "job_type": "contract",
            "response_deadline": "2027-08-01",
        },
    ]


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


def _engine(db, org: str, jobs=None, mailbox=None, directory=None) -> GrowthEngine:
    _activate(db, org)
    source = PermittedResearch(fetch=lambda query, limit: list(jobs if jobs is not None else _jobs()))
    engine = GrowthEngine(
        db,
        directory or Directory(),
        source=source,
        mailbox=mailbox or ReplyMailbox(),
    )
    engine.save_settings(org, {"preset": "amicor", "approved_channels": ["email"]})
    return engine


def test_public_contract_notices_rank_ahead_of_employment_listings():
    jobs = [
        {
            "title": "CRM support coordinator",
            "company_name": "Remote Hire",
            "description": "Contract opportunity for CRM support.",
            "url": "https://remotive.com/remote-jobs/remote-hire",
            "provider_id": "remotive",
            "job_type": "contract",
            "candidate_required_location": "USA",
        },
        {
            "title": "CRM support solicitation",
            "company_name": "County Procurement",
            "description": (
                "Request for proposal for CRM support services with customer-support "
                "operations, email drafts, and reporting."
            ),
            "url": "https://osp.admin.mn.gov/notice/county-procurement",
            "provider_id": "mn_osp",
            "candidate_required_location": "USA",
            "response_deadline": "2027-05-01",
        },
    ]
    rows = buyers_from_public_jobs(jobs, ["crm support"])
    assert [row["company_name"] for row in rows] == ["County Procurement"]
    assert rows[0]["buyer_kind"] == "contract"
    assert rows[0]["verification"] == "verified"
    assert buyers_from_public_jobs.employment_excluded == 1


def test_daily_cap_keeps_the_contract_buyer_when_only_one_slot_remains(db):
    engine = _engine(db, "org-rank")
    engine.save_settings("org-rank", {"daily_cap": 1})
    records = [
        {
            "company_name": "Remote Hire",
            "title": "CRM support coordinator",
            "source_url": "https://remotive.com/remote-jobs/remote-hire",
            "summary": "Needs CRM support.",
            "country": "US",
            "email": "jobs@remote.example",
            "buyer_kind": "employment",
            "provider_id": "remotive",
        },
        {
            "company_name": "County Procurement",
            "title": "CRM support solicitation",
            "source_url": "https://osp.admin.mn.gov/notice/county-procurement",
            "summary": (
                "Request for proposal for CRM support with customer-support operations, "
                "email drafts, and reporting."
            ),
            "country": "US",
            "email": "bids@county.example",
            "buyer_kind": "contract",
            "provider_id": "mn_osp",
            "response_deadline": "2027-05-01",
        },
    ]
    report = engine.run("org-rank", now=DAY, records=records, replies=[], actor_user_id="owner-1")
    assert report["qualified"] == 1
    assert report["employment_excluded"] == 1
    assert report["capped"] == 0
    kept = db.query(GaEngineProspect).filter_by(status="qualified").one()
    assert kept.company_name == "County Procurement"
    assert db.query(GaEngineProspect).filter_by(company_name="Remote Hire").count() == 0


def test_authorized_amicor_mail_sends_only_after_consent(db, monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AUTHORIZED_EMAIL", "true")
    monkeypatch.setenv("MARKETING_SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("MARKETING_SMTP_FROM", "AMICOR <growth@amicor.example>")
    sent: list[str] = []

    class _Smtp:
        def __init__(self, host, port, timeout=20):
            assert host == "smtp.example.test"
            assert port == 587

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            return None

        def starttls(self, context=None):
            return None

        def login(self, user, password):
            return None

        def send_message(self, message):
            sent.append(str(message["To"]))

    monkeypatch.setattr("app.core.nova.growth_agent.authorized_mail.smtplib.SMTP", _Smtp)
    engine = _engine(db, "org-auth")
    engine.run("org-auth", now=DAY, records=None, replies=[], actor_user_id="owner-1")
    held = engine.dispatch_ready("org-auth", now=DAY, actor_user_id="owner-1")
    assert held["dispatched"] == 0
    assert sent == []
    harbor = db.query(GaEngineProspect).filter_by(company_name="Harbor Clinics").one()
    GrowthAgentService(db).record_consent(
        "org-auth",
        contact_id=harbor.contact_id,
        channel="email",
        purpose="marketing",
        status="opted_in",
        collection_source="owner_recorded_test_consent",
        actor_user_id="owner-1",
    )
    sent_report = engine.dispatch_ready("org-auth", now=DAY, actor_user_id="owner-1")
    assert sent_report["dispatched"] == 1
    assert sent_report["messages_sent"] == 1
    assert sent_report["live_send"] is True
    assert sent_report["cost_usd"] == 0
    assert sent_report["provider"] == "amicor_smtp"
    assert sent == ["ops@harborclinics.example"]
    draft = db.query(GaEngineOutreach).filter_by(prospect_id=harbor.id).one()
    assert draft.status == "sent_authorized"
    assert draft.messages_sent is True
    assert REAL_EMAIL_SEND is False
    assert live_flags()["ENGINE_LIVE_OUTREACH"] is False


def test_authorized_inbox_reads_only_the_owner_mailbox(monkeypatch):
    seen: list[str] = []

    def fetch(account, limit=12):
        seen.append(account.user_id)
        return [{"from": "Buyer <buyer@example.com>", "subject": "Yes, send the proposal"}]

    monkeypatch.setattr("app.core.nova.today.mailbox.fetch_provider_messages", fetch)

    class _Query:
        def __init__(self, model):
            self.model = model
            self.kwargs: dict = {}

        def filter_by(self, **kwargs):
            self.kwargs = kwargs
            return self

        def one_or_none(self):
            name = self.model.__name__
            if name == "GaBusinessProfile" and self.kwargs.get("organization_id") == "org-owner":
                return SimpleNamespace(owner_user_id="owner-1")
            if name == "IntegrationAccount" and self.kwargs == {"user_id": "owner-1", "service": "email"}:
                return SimpleNamespace(user_id="owner-1", provider="gmail")
            return None

    class _Db:
        def query(self, model):
            return _Query(model)

    monkeypatch.setenv("NOVA_GROWTH_AUTHORIZED_INBOX", "true")
    mailbox = AuthorizedInbox(_Db())
    own = mailbox.poll("org-owner")
    other = mailbox.poll("org-other")
    assert seen == ["owner-1"]
    assert own[0]["email"] == "buyer@example.com"
    assert own[0]["organization_id"] == "org-owner"
    assert other == []
    assert _owner_mailbox_replies(_Db(), "org-other") == []


def test_restart_reclaims_a_stale_running_window(db):
    engine = _engine(db, "org-restart")
    with pytest.raises(GrowthAgentError):
        engine.durable(
            "org-restart",
            "monitor:stale",
            DAY,
            lambda: (_ for _ in ()).throw(RuntimeError("worker stopped")),
        )
    stale_at = (DAY - timedelta(minutes=16)).replace(tzinfo=None)
    db.execute(
        sa.update(GaEngineRun)
        .where(GaEngineRun.window_key == "monitor:stale")
        .values(status="running", updated_at=stale_at, attempt_number=1)
    )
    db.commit()
    recovered = engine.durable("org-restart", "monitor:stale", DAY, lambda: {"status": "recovered"})
    assert recovered["status"] == "recovered"
    assert recovered["attempt"] == 2


def test_suppression_blocks_a_named_company(db):
    engine = _engine(db, "org-suppress")
    engine.save_settings("org-suppress", {"suppression": ["Harbor Clinics"]})
    report = engine.run("org-suppress", now=DAY, records=None, replies=[], actor_user_id="owner-1")
    assert report["suppressed"] == 1
    assert report["qualified"] == 1
    assert db.query(GaEngineProspect).filter_by(company_name="Harbor Clinics").count() == 0
    assert db.query(GaEngineOutreach).count() == 1


def test_scheduled_discovery_finds_buyers_without_manual_records(db):
    engine = _engine(db, "org-discover")
    report = engine.run("org-discover", now=DAY, records=None, replies=[], actor_user_id="owner-1")
    names = {row.company_name for row in db.query(GaEngineProspect).all()}
    assert report["research"]["provider"] == "remotive"
    assert report["research"]["matched"] == 3
    assert report["qualified"] == 2
    assert report["disqualified"] == 1
    assert names == {"Harbor Clinics", "Lisbon Works"}
    assert report["messages_sent"] == 0
    assert report["cost_usd"] == 0
    assert report["live_send"] is False
    harbor = db.query(GaEngineProspect).filter_by(company_name="Harbor Clinics").one()
    assert harbor.country == "US"
    assert harbor.source_url.startswith("https://osp.admin.mn.gov/")
    lisbon = db.query(GaEngineProspect).filter_by(company_name="Lisbon Works").one()
    assert lisbon.country == "INTL"
    assert lisbon.status == "qualified"
    assert lisbon.source_url.startswith("https://projects.worldbank.org/")


def test_daily_cap_holds_for_independent_discovery(db):
    jobs = [
        {
            "title": "CRM support solicitation",
            "company_name": f"Clinic {index}",
            "description": (
                "Request for proposal for CRM support with customer-support operations, "
                "email drafts, and reporting."
            ),
            "url": f"https://osp.admin.mn.gov/notice/clinic-{index}",
            "provider_id": "mn_osp",
            "candidate_required_location": "Worldwide",
            "email": f"ops@clinic{index}.example",
            "job_type": "contract",
            "response_deadline": "2027-09-01",
        }
        for index in range(21)
    ]
    engine = _engine(db, "org-cap", jobs=jobs)
    report = engine.run("org-cap", now=DAY, records=[], replies=[], actor_user_id="owner-1")
    assert report["qualified"] == 20
    assert report["research"]["capped"] == 1
    assert report["research"]["daily_cap"] == 20
    assert report["messages_sent"] == 0


def test_mock_email_respects_consent_quiet_hours_pause_cap_and_duplicates(db):
    assert REAL_EMAIL_SEND is False
    assert live_flags()["ENGINE_LIVE_OUTREACH"] is False
    directory = Directory({"Lisbon Works"})
    engine = _engine(db, "org-mail", directory=directory)
    engine.run("org-mail", now=DAY, records=None, replies=[], actor_user_id="owner-1")
    harbor = db.query(GaEngineProspect).filter_by(company_name="Harbor Clinics").one()
    GrowthAgentService(db).record_consent(
        "org-mail",
        contact_id=harbor.contact_id,
        channel="email",
        purpose="marketing",
        status="opted_in",
        collection_source="owner_recorded_test_consent",
        actor_user_id="owner-1",
    )
    quiet = engine.dispatch_ready("org-mail", now=QUIET, actor_user_id="owner-1")
    draft = db.query(GaEngineOutreach).filter_by(prospect_id=harbor.id).one()
    assert quiet["dispatched"] == 0
    assert quiet["messages_sent"] == 0
    assert draft.status == "draft_quiet_hours"
    sent = engine.dispatch_ready("org-mail", now=DAY, actor_user_id="owner-1")
    db.refresh(draft)
    assert sent["dispatched"] == 1
    assert sent["messages_sent"] == 0
    assert sent["live_send"] is False
    assert sent["cost_usd"] == 0
    assert draft.status == "sent_mock"
    assert draft.messages_sent is False
    assert "Harbor Clinics" in draft.body
    lisbon = db.query(GaEngineProspect).filter_by(company_name="Lisbon Works").one_or_none()
    assert lisbon is None
    engine.set_pause("org-mail", paused=True, actor_user_id="owner-1")
    paused = engine.dispatch_ready("org-mail", now=DAY, actor_user_id="owner-1")
    assert paused["status"] == "paused"
    assert paused["dispatched"] == 0


def test_reply_monitor_and_two_hour_schedule_are_durable(db, monkeypatch):
    mailbox = ReplyMailbox([{"email": "ops@harborclinics.example", "text": "We are interested in a consultation"}])
    engine = _engine(db, "org-schedule", mailbox=mailbox)
    monkeypatch.delenv("NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED", raising=False)
    disabled = engine.scheduled_tick("org-schedule", now=DAY, actor_user_id="owner-1")
    assert disabled["status"] == "schedule_disabled"
    assert db.query(GaEngineRun).count() == 0

    monkeypatch.setenv("NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED", "true")
    first = engine.scheduled_tick("org-schedule", now=DAY, actor_user_id="owner-1")
    assert first["status"] == "scheduled"
    assert first["live_send"] is False
    assert first["messages_sent"] == 0
    assert first["discover"]["qualified"] == 2
    assert first["monitor"]["replies"] == 1
    assert first["report"]["report_kind"] == "owner_daily"
    windows = set(first["windows"].values())
    assert db.query(GaEngineRun).filter(GaEngineRun.window_key.in_(windows)).count() == 4

    again = engine.scheduled_tick("org-schedule", now=DAY + timedelta(minutes=30), actor_user_id="owner-1")
    assert again["discover"]["duplicate"] is True
    assert again["monitor"]["duplicate"] is True
    assert again["follow_up"]["duplicate"] is True
    assert again["report"]["duplicate"] is True

    later = engine.scheduled_tick("org-schedule", now=DAY + timedelta(hours=2), actor_user_id="owner-1")
    assert later["discover"]["duplicate"] is True
    assert later["monitor"].get("duplicate") is not True
    assert later["monitor"]["window"] != first["monitor"]["window"]
    assert later["monitor"]["replies"] == 0
    assert later["follow_up"].get("duplicate") is not True
    assert later["report"]["duplicate"] is True
    assert later["messages_sent"] == 0


def test_live_research_uses_existing_free_sources(monkeypatch):
    monkeypatch.setenv("NOVA_V3_LIVE_DISCOVERY_ENABLED", "true")
    captured: dict = {}

    def fake(query, *, limit=10, provider_ids=None, include_simulated=False):
        captured.setdefault("queries", []).append(query)
        captured["provider_ids"] = list(provider_ids or [])
        captured["include_simulated"] = include_simulated
        return {
            "jobs": [
                {
                    "title": "CRM support lead",
                    "company_name": "North Clinic",
                    "description": "National clinics need CRM support.",
                    "source_url": "https://remoteok.com/jobs/north-clinic",
                    "geography": "United States",
                    "source_attribution": "RemoteOK",
                    "provider_id": "remoteok",
                },
                {
                    "title": "CRM support solicitation",
                    "company_name": "County Procurement",
                    "description": (
                        "Request for proposal for CRM support with customer-support "
                        "operations, email drafts, and reporting."
                    ),
                    "source_url": "https://osp.admin.mn.gov/notice/county",
                    "geography": "United States",
                    "source_attribution": "Minnesota OSP",
                    "provider_id": "mn_osp",
                    "job_type": "contract",
                    "response_deadline": "2027-05-01",
                },
            ],
            "providers_queried": list(provider_ids or []),
        }

    import app.core.nova.v3.multi_source_discovery as discovery

    monkeypatch.setattr(discovery, "search_multi_source_jobs", fake)
    monkeypatch.setattr(
        "app.core.nova.growth_agent.engine_sources.uk_contract_notices",
        lambda query, limit=10: [],
    )
    monkeypatch.setattr(
        "app.core.nova.growth_agent.engine_sources.ted_notices",
        lambda query, limit=10: [],
    )
    monkeypatch.setattr(
        "app.core.nova.growth_agent.engine_sources.world_bank_notices",
        lambda query, limit=10: [],
    )
    rows, meta = PermittedResearch().discover(SimpleNamespace(services_json=["crm support"]))
    assert meta["status"] == "live"
    assert meta["provider"] == "permitted_public"
    assert meta["queries"] == ["CRM support services"]
    assert captured["provider_ids"] == ["mn_osp"]
    assert "remotive" not in captured["provider_ids"]
    assert captured["include_simulated"] is False
    assert [row["company_name"] for row in rows] == ["County Procurement"]
    assert rows[0]["country"] == "US"
    assert rows[0]["buyer_kind"] == "contract"
    assert meta["employment_excluded"] == 1
    assert "@" not in rows[0]["email"]


def test_each_service_is_searched_separately(monkeypatch):
    monkeypatch.setenv("NOVA_V3_LIVE_DISCOVERY_ENABLED", "true")
    captured: list[str] = []

    def fake(query, *, limit=10, provider_ids=None, include_simulated=False):
        captured.append(query)
        return {"jobs": [], "providers_queried": list(provider_ids or [])}

    import app.core.nova.v3.multi_source_discovery as discovery

    monkeypatch.setattr(discovery, "search_multi_source_jobs", fake)
    for name in ("uk_contract_notices", "ted_notices", "world_bank_notices"):
        monkeypatch.setattr(
            f"app.core.nova.growth_agent.engine_sources.{name}",
            lambda query, limit=10: [],
        )
    rows, meta = PermittedResearch().discover(SimpleNamespace(services_json=[
        "crm support",
        "software development",
        "crm support",
    ]))
    assert rows == []
    assert meta["queries"] == ["CRM support services", "software development services"]
    assert captured == meta["queries"]
    assert service_queries(["crm support", "software development", "crm support"]) == meta["queries"]


def test_official_tender_parsers_keep_buyers_and_drop_blank_notices():
    uk = _uk_notices({
        "releases": [
            {
                "id": "notice-1",
                "buyer": {"name": "NHS Trust"},
                "tender": {
                    "id": "notice-1",
                    "title": "CRM support services",
                    "description": "Request for proposal for CRM support.",
                },
                "uri": "https://www.contractsfinder.service.gov.uk/Notice/notice-1",
            },
            {"buyer": {}, "tender": {"title": "Missing buyer"}},
        ]
    }, 10)
    assert [row["company_name"] for row in uk] == ["NHS Trust"]
    ted = _ted_notices({
        "notices": [
            {
                "publication-number": "123-2026",
                "notice-title": {"eng": "Software development services"},
                "buyer-name": {"eng": "Lisbon Authority"},
                "description-proc": {"eng": "Request for proposal for software development."},
            },
            {"notice-title": {"eng": "Blank buyer"}},
        ]
    }, 10)
    assert ted[0]["source_url"].startswith("https://ted.europa.eu/")
    assert ted[0]["company_name"] == "Lisbon Authority"
    kept = _matching_terms(
        [
            {"title": "CRM support services", "description": "Exact category"},
            {"title": "Cloud backup", "description": "Unrelated"},
        ],
        "CRM support services",
    )
    assert [row["title"] for row in kept] == ["CRM support services"]
    decision = assess_opportunity({
        "title": "CRM support solicitation",
        "summary": (
            "Request for proposal for CRM support with customer-support operations, "
            "email drafts, and reporting."
        ),
        "source_url": "https://osp.admin.mn.gov/notice/county",
        "provider_id": "mn_osp",
        "job_type": "contract",
        "response_deadline": "2027-05-01",
    }, ["crm support"])
    assert decision["qualified"] is True
    assert decision["verification"] == "verified"
    assert decision["categories"] == ["crm support"]


def test_qualification_rejects_closed_dedupes_and_ranks_by_fit():
    jobs = [
        {
            "title": "CRM support award notice",
            "company_name": "Closed Buyer",
            "description": "Awarded contract for CRM support and customer-support operations.",
            "url": "https://osp.admin.mn.gov/notice/closed",
            "provider_id": "mn_osp",
            "job_type": "contract",
            "notice_status": "awarded",
        },
        {
            "title": "CRM support solicitation",
            "company_name": "Alpha Buyer",
            "description": (
                "Request for proposal for CRM support with customer-support operations, "
                "email drafts, and reporting."
            ),
            "url": "https://osp.admin.mn.gov/notice/alpha",
            "provider_id": "mn_osp",
            "job_type": "contract",
            "response_deadline": "2027-04-01",
            "compensation_text": "5000 USD",
        },
        {
            "title": "CRM support solicitation",
            "company_name": "Alpha Buyer",
            "description": (
                "Request for proposal for CRM support with customer-support operations, "
                "email drafts, and reporting."
            ),
            "url": "https://osp.admin.mn.gov/notice/alpha-duplicate",
            "provider_id": "mn_osp",
            "job_type": "contract",
            "response_deadline": "2027-04-01",
        },
        {
            "title": "CRM support solicitation",
            "company_name": "Beta Buyer",
            "description": (
                "Request for proposal for CRM support with customer-support operations, "
                "email drafts, reporting, and website updates."
            ),
            "url": "https://osp.admin.mn.gov/notice/beta",
            "provider_id": "mn_osp",
            "job_type": "contract",
            "response_deadline": "2027-03-01",
            "compensation_text": "500000 USD",
        },
        {
            "title": "Old TED CRM support",
            "company_name": "Legacy Buyer",
            "description": "CRM support and customer-support operations for an old award.",
            "url": "https://ted.europa.eu/en/notice/-/detail/100-2020",
            "provider_id": "ted",
            "job_type": "contract",
            "publication_number": "100-2020",
            "notice_type": "can-standard",
        },
    ]
    result = qualify_public_opportunities(jobs, ["crm support"], daily_cap=20)
    assert result["rejected"].get("awarded", 0) >= 1
    assert result["rejected"].get("expired", 0) + result["rejected"].get("awarded", 0) >= 2
    assert result["duplicates"] == 1
    assert [row["company_name"] for row in result["qualified"]] == ["Beta Buyer", "Alpha Buyer"]
    assert result["qualified"][0]["rank_score"] >= result["qualified"][1]["rank_score"]
    assert all(row["verification"] == "verified" for row in result["qualified"])


def test_ted_award_pin_and_onsite_notices_are_rejected():
    jobs = [
        {
            "title": "Luxembourg – Software programming and consultancy services – Provision of IT Administrative Support Services",
            "company_name": "European Investment Bank",
            "description": "Framework Agreement for IT Administrative Support Services.",
            "url": "https://ted.europa.eu/en/notice/-/detail/826535-2026",
            "provider_id": "ted",
            "job_type": "contract",
            "notice_type": "can-standard",
            "publication_number": "826535-2026",
        },
        {
            "title": "France – Miscellaneous business-related services – Facilities and Corporate Support Services",
            "company_name": "European Banking Authority",
            "description": (
                "Prior information for administrative support and corporate support services for EU agencies "
                "based in Paris, including reception and front desk services."
            ),
            "url": "https://ted.europa.eu/en/notice/-/detail/471015-2026",
            "provider_id": "ted",
            "job_type": "contract",
            "notice_type": "pin-only",
            "publication_number": "471015-2026",
            "place_of_performance": ["FRA"],
        },
        {
            "title": "France – Miscellaneous business-related services – Facilities and Corporate Support Services",
            "company_name": "European Banking Authority",
            "description": (
                "Call for tenders for administrative support, front desk services and corporate support. "
                "Services will be provided to EU agencies based in Paris. Mandatory site visit required "
                "before tender submission. On-site delivery is required."
            ),
            "url": "https://ted.europa.eu/en/notice/-/detail/776300-2026",
            "provider_id": "ted",
            "job_type": "contract",
            "notice_type": "cn-standard",
            "publication_number": "776300-2026",
            "response_deadline": "2027-01-28T15:00:59+01:00",
            "place_of_performance": ["FRA"],
        },
    ]
    result = qualify_public_opportunities(jobs, ["administrative support", "software development"], daily_cap=20)
    assert result["qualified"] == []
    assert result["potential"] == []
    assert result["rejected"].get("awarded", 0) == 1
    assert result["rejected"].get("superseded", 0) == 1
    assert result["rejected"].get("physical_presence", 0) == 1
    eib = assess_opportunity(jobs[0], ["software development", "administrative support"])
    assert eib["reason"] == "awarded"
    assert eib["verification"] == "rejected"
    eba_pin = assess_opportunity({**jobs[1], "superseded": True}, ["administrative support"])
    assert eba_pin["reason"] == "superseded"
    eba_open = assess_opportunity(jobs[2], ["administrative support"])
    assert eba_open["reason"] == "physical_presence"
    assert eba_open["delivery_feasible"] is False


def test_cutover_rehearsal_keeps_mail_off_and_migration_unchanged():
    result = rehearse_cutover({
        "RENDER_GIT_COMMIT": "0ae3d3716729fec4129457e7884c18a695be5f46",
        "NOVA_GA_APPROVED_PRODUCTION_SHA": "0ae3d3716729fec4129457e7884c18a695be5f46",
        "APP_ENV": "production",
        "AMICOR_ENVIRONMENT": "production",
        "ENVIRONMENT": "production",
        "DATABASE_URL": "postgresql://u:p@dpg-d8uvfcugvqtc73bkgj10-a/amicor",
        "NOVA_STRIPE_LIVE_ENABLED": "false",
        "NOVA_GROWTH_CUSTOMER_SALES_ENABLED": "true",
        "NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED": "true",
        "NOVA_GROWTH_AGENT_ENABLED": "true",
        "NOVA_GA_ISOLATED_SKIP_DB_BOOTSTRAP": "true",
        "NOVA_GROWTH_LIVE_PRICE_ID": "price_1UhF8rBCDlIbm4gm9w6RN9JJ",
        "STRIPE_SECRET_KEY": "sk_test_x",
        "STRIPE_GROWTH_LIVE_SECRET_KEY": "rk_live_x",
    })
    assert result["ok"] is True
    assert result["live_email_disabled"] is True
    assert result["alembic_stamp"] == "unchanged"


def test_automatic_schedule_stays_off_until_enabled(db, monkeypatch):
    _engine(db, "org-auto")
    monkeypatch.delenv("NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED", raising=False)
    assert start_runtime_engine_schedule(lambda: db) is None
    disabled = EngineScheduleLoop(lambda: db).run_once(now=DAY)
    assert disabled["status"] == "schedule_disabled"
    assert disabled["organizations"] == 0
    assert db.query(GaEngineRun).count() == 0

    monkeypatch.setenv("NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED", "true")
    monkeypatch.delenv("NOVA_V3_LIVE_DISCOVERY_ENABLED", raising=False)
    first = EngineScheduleLoop(lambda: db).run_once(now=DAY)
    assert first["status"] == "scheduled"
    assert first["organizations"] == 1
    assert first["messages_sent"] == 0
    assert first["live_send"] is False
    assert first["cost_usd"] == 0
    assert db.query(GaEngineRun).count() == 4
    again = EngineScheduleLoop(lambda: db).run_once(now=DAY + timedelta(minutes=20))
    assert again["organizations"] == 1
    assert db.query(GaEngineRun).count() == 4


def test_mailbox_rehearsal_isolates_replies_and_recovers_without_smtp(db, monkeypatch):
    monkeypatch.delenv("NOVA_GROWTH_AUTHORIZED_EMAIL", raising=False)
    opened: list[str] = []

    def _refuse_smtp(*args, **kwargs):
        opened.append("smtp")
        raise AssertionError("rehearsal must not open SMTP")

    monkeypatch.setattr("app.core.nova.growth_agent.authorized_mail.smtplib.SMTP", _refuse_smtp)
    status = mailbox_connection_status()
    assert status["sent"] is False
    assert status["probed"] is False
    assert opened == []

    class _Flaky:
        name = "amicor_smtp"
        live = True

        def __init__(self) -> None:
            self.calls = 0

        def send(self, *, channel, payload):
            self.calls += 1
            if payload.get("marketing_consent") is not True:
                return DeliveryResult(status="suppressed", provider=self.name, error_code="CONSENT_REQUIRED")
            if self.calls == 1:
                return DeliveryResult(status="suppressed", provider=self.name, error_code="timeout")
            return DeliveryResult(status="sent", provider=self.name, cost_estimate_usd=0, external_id="rehearsal")

    flaky = _Flaky()
    engine = _engine(db, "org-recover-mail")
    other = _engine(db, "org-other-mail")
    engine.mailer = flaky
    engine.run("org-recover-mail", now=DAY, records=None, replies=[], actor_user_id="owner-1")
    other.run("org-other-mail", now=DAY, records=None, replies=[], actor_user_id="owner-2")
    harbor = db.query(GaEngineProspect).filter_by(organization_id="org-recover-mail", company_name="Harbor Clinics").one()
    other_harbor = db.query(GaEngineProspect).filter_by(organization_id="org-other-mail", company_name="Harbor Clinics").one()
    GrowthAgentService(db).record_consent(
        "org-recover-mail",
        contact_id=harbor.contact_id,
        channel="email",
        purpose="marketing",
        status="opted_in",
        collection_source="owner_recorded_test_consent",
        actor_user_id="owner-1",
    )
    failed = engine.dispatch_ready("org-recover-mail", now=DAY, actor_user_id="owner-1")
    draft = db.query(GaEngineOutreach).filter_by(prospect_id=harbor.id).one()
    assert failed["dispatched"] == 0
    assert failed["messages_sent"] == 0
    assert failed["cost_usd"] == 0
    assert draft.status == "delivery_retry"
    engine.set_pause("org-recover-mail", paused=True, actor_user_id="owner-1")
    paused = engine.dispatch_ready("org-recover-mail", now=DAY, actor_user_id="owner-1")
    assert paused["status"] == "paused"
    assert flaky.calls == 1
    engine.set_pause("org-recover-mail", paused=False, actor_user_id="owner-1")
    recovered = engine.dispatch_ready("org-recover-mail", now=DAY, actor_user_id="owner-1")
    assert recovered["dispatched"] == 1
    assert recovered["messages_sent"] == 1
    assert recovered["live_send"] is True
    assert recovered["cost_usd"] == 0
    assert opened == []
    engine.mailbox = ReplyMailbox([{"email": harbor.email, "text": "We are interested in a consultation"}])
    tracked = engine.collect_replies("org-recover-mail", now=DAY, actor_user_id="owner-1")
    assert tracked["replies"] == 1
    db.refresh(harbor)
    db.refresh(other_harbor)
    assert harbor.reply_class == "interested"
    assert other_harbor.reply_text == ""
    assert other_harbor.reply_class == ""
    duplicate = engine.run(
        "org-recover-mail",
        now=DAY + timedelta(days=1),
        records=None,
        replies=[],
        actor_user_id="owner-1",
    )
    assert duplicate["duplicates"] >= 1
    assert db.query(GaEngineOutreach).filter_by(organization_id="org-recover-mail").count() == 2


def test_scheduler_restart_keeps_the_window_quiet_hours_and_cap(db, monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED", "true")
    monkeypatch.delenv("NOVA_V3_LIVE_DISCOVERY_ENABLED", raising=False)
    engine = _engine(db, "org-restart-schedule")
    first = engine.scheduled_tick("org-restart-schedule", now=DAY, actor_user_id="owner-1")
    assert first["status"] == "scheduled"
    assert first["discover"]["qualified"] == 2
    assert first["discover"]["cap"] == 20
    assert first["messages_sent"] == 0
    restarted = GrowthEngine(db, Directory(), source=engine.source, mailbox=engine.mailbox, mailer=engine.mailer)
    second = restarted.scheduled_tick(
        "org-restart-schedule",
        now=DAY + timedelta(minutes=10),
        actor_user_id="owner-1",
    )
    assert second["discover"]["duplicate"] is True
    assert second["follow_up"]["duplicate"] is True
    assert second["messages_sent"] == 0
    assert second["cost_usd"] == 0
    quiet = restarted.dispatch_ready("org-restart-schedule", now=QUIET, actor_user_id="owner-1")
    assert quiet["dispatched"] == 0
    assert quiet["messages_sent"] == 0


def _seed_existing(connection) -> None:
    connection.execute(sa.text("CREATE TABLE alembic_version (version_num VARCHAR(64) NOT NULL)"))
    connection.execute(sa.text(
        "INSERT INTO alembic_version (version_num) VALUES ('20260918_nova_v3_live_infrastructure')"
    ))
    connection.execute(sa.text("CREATE TABLE nova_ops_subscriptions (id TEXT PRIMARY KEY, status TEXT)"))
    connection.execute(sa.text(
        "INSERT INTO nova_ops_subscriptions (id, status) VALUES ('ops-1', 'live')"
    ))
    connection.commit()


def test_standalone_sql_preserves_alembic_history_and_existing_rows(monkeypatch):
    from app.core.nova.growth_agent.engine_release import parse_guards

    sql = SQL_PATH.read_text(encoding="utf-8")
    guards = parse_guards(sql)
    assert guards["database"] == "amicor"
    assert guards["reject_database"] == "nova_ga_490_dispos"
    assert guards["host"] == "dpg-d8uvfcugvqtc73bkgj10-a"
    assert guards["reject_host"] == "dpg-dbqv7mmtlv9c73d7tnb0-a"
    assert guards["stamp"] == "20260918_nova_v3_live_infrastructure"
    assert "BEGIN;" in sql and sql.rstrip().endswith("COMMIT;")
    assert sql.lower().count("count(*) from alembic_version) <> 1") >= 2
    assert "not exists (" not in sql.lower()
    assert ACTIVATION["alembic_stamp"] == "unchanged"
    assert "NOVA_STRIPE_LIVE_ENABLED" in ACTIVATION["required_false"]
    assert ACTIVATION["migration"] == "20261130_nova_ga_engine.sql"
    production_url = f"postgresql://synthetic:fake@{guards['host']}/{guards['database']}"
    identity = {"database_url": production_url}

    class _Untouched:
        calls = 0

        def execute(self, *args, **kwargs):
            self.calls += 1
            raise AssertionError("host verification executed SQL")

        def exec_driver_sql(self, *args, **kwargs):
            self.calls += 1
            raise AssertionError("host verification executed SQL")

    untouched = _Untouched()
    with pytest.raises(RuntimeError, match="database host is not production"):
        apply_standalone_sql(
            untouched,
            database_url=f"postgresql://synthetic:fake@{guards['reject_host']}/{guards['database']}",
        )
    assert untouched.calls == 0
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED", raising=False)
    locked = sa.create_engine("sqlite://")
    with locked.connect() as connection:
        _seed_existing(connection)
        with pytest.raises(RuntimeError, match="owner approval required"):
            apply_standalone_sql(connection, **identity)
        assert connection.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == guards["stamp"]
        assert connection.execute(sa.text("SELECT status FROM nova_ops_subscriptions WHERE id='ops-1'")).scalar() == "live"

    monkeypatch.setenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED", "true")
    refused = sa.create_engine("sqlite://")
    with refused.connect() as connection:
        _seed_existing(connection)
        with pytest.raises(RuntimeError, match="database host is not production"):
            apply_standalone_sql(
                connection,
                database_url=f"postgresql://synthetic:fake@{guards['reject_host']}/{guards['database']}",
            )
        with pytest.raises(RuntimeError, match="database identity is not production amicor"):
            apply_standalone_sql(
                connection,
                database_url=f"postgresql://synthetic:fake@{guards['host']}/{guards['reject_database']}",
            )
        connection.execute(sa.text("UPDATE alembic_version SET version_num = 'other-stamp'"))
        connection.commit()
        with pytest.raises(RuntimeError, match="Alembic stamp must be exactly"):
            apply_standalone_sql(connection, **identity)
        connection.execute(sa.text(
            "UPDATE alembic_version SET version_num = '20260918_nova_v3_live_infrastructure'"
        ))
        connection.execute(sa.text(
            "INSERT INTO alembic_version (version_num) VALUES ('20260918_nova_v3_live_infrastructure')"
        ))
        connection.commit()
        with pytest.raises(RuntimeError, match="Alembic stamp must be exactly"):
            apply_standalone_sql(connection, **identity)
        connection.execute(sa.text(
            "DELETE FROM alembic_version WHERE rowid <> (SELECT MIN(rowid) FROM alembic_version)"
        ))
        connection.commit()
        with pytest.raises(RuntimeError, match="aborted before commit"):
            apply_standalone_sql(connection, stop_before="nova_ga_engine_runs", **identity)
        assert connection.execute(sa.text(
            "SELECT name FROM sqlite_master WHERE name='nova_ga_engine_settings'"
        )).scalar() is None
        assert connection.execute(sa.text("SELECT status FROM nova_ops_subscriptions WHERE id='ops-1'")).scalar() == "live"
        assert connection.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == guards["stamp"]

    approved = sa.create_engine("sqlite://")
    with approved.connect() as connection:
        _seed_existing(connection)
        apply_standalone_sql(connection, **identity)
        connection.execute(sa.text(
            "INSERT INTO nova_ga_engine_settings ("
            "id, organization_id, services_json, ideal_customers_json, geography_json, "
            "approved_channels_json, quiet_hours_json, controls_json, suppression_json, created_at, updated_at"
            ") VALUES ('s1', 'org-1', '[]', '[]', '{}', '[]', '{}', '{}', '[]', '2026-11-30', '2026-11-30')"
        ))
        connection.commit()
        apply_standalone_sql(connection, **identity)
        assert connection.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == guards["stamp"]
        assert connection.execute(sa.text("SELECT status FROM nova_ops_subscriptions WHERE id='ops-1'")).scalar() == "live"
        assert connection.execute(sa.text("SELECT id FROM nova_ga_engine_settings")).scalar() == "s1"
        for name in ENGINE_TABLES:
            assert connection.execute(
                sa.text("SELECT name FROM sqlite_master WHERE name=:name"),
                {"name": name},
            ).scalar() == name


def _load_migration():
    spec = importlib.util.spec_from_file_location("growth_engine_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _upgrade(connection, module):
    operations = Operations(MigrationContext.configure(connection))
    original = module.op
    module.op = operations
    try:
        module.upgrade()
    finally:
        module.op = original


def test_engine_migration_is_additive_and_production_locked(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "production")
    monkeypatch.delenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED", raising=False)
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE alembic_version (version_num VARCHAR(64) NOT NULL)"))
        connection.execute(sa.text(
            "INSERT INTO alembic_version (version_num) VALUES ('20260918_nova_v3_live_infrastructure')"
        ))
        connection.execute(sa.text("CREATE TABLE nova_ops_subscriptions (id TEXT PRIMARY KEY, status TEXT)"))
        connection.execute(sa.text(
            "INSERT INTO nova_ops_subscriptions (id, status) VALUES ('ops-1', 'live')"
        ))
        module = _load_migration()
        with pytest.raises(RuntimeError, match="owner approval required"):
            _upgrade(connection, module)
        assert connection.execute(sa.text(
            "SELECT version_num FROM alembic_version"
        )).scalar() == "20260918_nova_v3_live_infrastructure"
        assert connection.execute(sa.text(
            "SELECT status FROM nova_ops_subscriptions WHERE id='ops-1'"
        )).scalar() == "live"
        assert connection.execute(sa.text(
            "SELECT name FROM sqlite_master WHERE name='nova_ga_engine_prospects'"
        )).scalar() is None

    monkeypatch.setenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED", "true")
    approved = sa.create_engine("sqlite://")
    with approved.begin() as connection:
        connection.execute(sa.text("CREATE TABLE alembic_version (version_num VARCHAR(64) NOT NULL)"))
        connection.execute(sa.text(
            "INSERT INTO alembic_version (version_num) VALUES ('20260918_nova_v3_live_infrastructure')"
        ))
        connection.execute(sa.text("CREATE TABLE nova_ops_subscriptions (id TEXT PRIMARY KEY, status TEXT)"))
        connection.execute(sa.text(
            "INSERT INTO nova_ops_subscriptions (id, status) VALUES ('ops-1', 'live')"
        ))
        module = _load_migration()
        _upgrade(connection, module)
        _upgrade(connection, module)
        assert connection.execute(sa.text(
            "SELECT version_num FROM alembic_version"
        )).scalar() == "20260918_nova_v3_live_infrastructure"
        assert connection.execute(sa.text(
            "SELECT status FROM nova_ops_subscriptions WHERE id='ops-1'"
        )).scalar() == "live"
        for name in (
            "nova_ga_engine_settings",
            "nova_ga_engine_prospects",
            "nova_ga_engine_outreach",
            "nova_ga_engine_proposals",
            "nova_ga_engine_runs",
        ):
            assert connection.execute(sa.text(
                "SELECT name FROM sqlite_master WHERE name=:name"
            ), {"name": name}).scalar() == name
    with pytest.raises(RuntimeError, match="downgrade is disabled"):
        module.downgrade()


def test_emergency_pause_blocks_schedule_queue_and_durable_claims(db, monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_ENABLED", "true")
    monkeypatch.setenv("NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED", "true")
    monkeypatch.delenv("NOVA_V3_LIVE_DISCOVERY_ENABLED", raising=False)
    engine = _engine(db, "org-pause-all")
    engine.set_pause("org-pause-all", paused=True, actor_user_id="owner-1")

    direct = engine.run("org-pause-all", now=DAY, records=None, replies=[], actor_user_id="owner-1")
    assert direct["status"] == "paused"
    assert direct["claimed"] is False
    assert direct["messages_sent"] == 0
    assert db.query(GaEngineRun).filter_by(organization_id="org-pause-all").count() == 0

    tick = engine.scheduled_tick("org-pause-all", now=DAY, actor_user_id="owner-1")
    assert tick["status"] == "paused"
    assert tick["claimed"] is False
    assert tick["discover"]["status"] == "paused"
    assert tick["monitor"]["status"] == "paused"
    assert tick["follow_up"]["status"] == "paused"
    assert db.query(GaEngineRun).filter_by(organization_id="org-pause-all").count() == 0

    durable = engine.durable(
        "org-pause-all",
        "monitor:pause-check",
        DAY,
        lambda: {"status": "should_not_run"},
    )
    assert durable["status"] == "paused"
    assert durable["claimed"] is False
    assert db.query(GaEngineRun).filter_by(window_key="monitor:pause-check").count() == 0

    loop = EngineScheduleLoop(lambda: db).run_once(now=DAY)
    assert loop["organizations"] == 0
    assert loop["skipped"] >= 1
    assert db.query(GaEngineProspect).filter_by(organization_id="org-pause-all").count() == 0

    engine.set_pause("org-pause-all", paused=False, actor_user_id="owner-1")
    resumed = engine.run("org-pause-all", now=DAY, records=None, replies=[], actor_user_id="owner-1")
    assert resumed["status"] in {"reported", "completed_without_report_publish"}
    assert resumed.get("paused") is not True


def test_mailbox_readiness_and_compliant_delivery_prep_never_send(db, monkeypatch):
    from app.core.nova.growth_agent.authorized_mail import (
        compliant_delivery_prep,
        mailbox_readiness,
        reply_monitoring_status,
    )
    from app.core.nova.growth_agent.engine_mail import prepare_reply_and_delivery

    opened: list[str] = []

    def _refuse_smtp(*args, **kwargs):
        opened.append("smtp")
        raise AssertionError("readiness must not open SMTP unless probe requested")

    monkeypatch.delenv("NOVA_GROWTH_AUTHORIZED_EMAIL", raising=False)
    monkeypatch.delenv("NOVA_GROWTH_AUTHORIZED_INBOX", raising=False)
    monkeypatch.setenv("MARKETING_SMTP_HOST", "smtp.amicor.example")
    monkeypatch.setenv("MARKETING_SMTP_FROM", "business@amicor.example")
    monkeypatch.setenv("MARKETING_SMTP_USER", "business@amicor.example")
    monkeypatch.setattr("app.core.nova.growth_agent.authorized_mail.smtplib.SMTP", _refuse_smtp)

    ready = mailbox_readiness(probe=False)
    assert ready["configured"] is True
    assert ready["authorized_send"] is False
    assert ready["live_send_enabled"] is False
    assert ready["sent"] is False
    assert ready["probed"] is False
    assert opened == []

    class _Smtp:
        def __init__(self, *args, **kwargs):
            opened.append("connected")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            return True

        def starttls(self, context=None):
            return True

        def login(self, user, password):
            opened.append("login")

        def send_message(self, message):
            raise AssertionError("probe must never send")

    monkeypatch.setattr("app.core.nova.growth_agent.authorized_mail.smtplib.SMTP", _Smtp)
    probed = mailbox_readiness(probe=True)
    assert probed["probed"] is True
    assert probed["connected"] is True
    assert probed["authenticated"] is True
    assert probed["sent"] is False
    assert probed["live_send_enabled"] is False
    assert "login" in opened

    delivery = compliant_delivery_prep()
    assert delivery["live_send"] is False
    assert delivery["consent_required"] is True
    assert delivery["sent"] is False

    replies = reply_monitoring_status()
    assert replies["live_send"] is False
    assert replies["messages_sent"] == 0

    engine = _engine(db, "org-mail-prep")
    prepared = prepare_reply_and_delivery(engine, "org-mail-prep")
    assert prepared["status"] == "prepared"
    assert prepared["live_send"] is False
    assert prepared["compliant_delivery"]["live_send_enabled"] is False

    flags = live_flags()
    assert flags["REAL_EMAIL_SEND"] is False
    assert flags["ENGINE_LIVE_OUTREACH"] is False
    assert flags["ENTERPRISE_593_DEFERRED"] is True
    assert flags["CENTRAL_INTELLIGENCE_PREPARED"] is True


def test_work_revenue_shared_ids_and_duplicate_prevention(db):
    from app.core.nova.growth_agent.engine_central_intelligence import shared_opportunity_id

    blocked = Directory(blocked={"Harbor Clinics"})
    blocked.ids["Harbor Clinics"] = "NWO-harbor-1"
    engine = _engine(db, "org-wr-shared", directory=blocked)
    report = engine.run("org-wr-shared", now=DAY, records=None, replies=[], actor_user_id="owner-1")
    assert report["work_revenue"]["duplicates"] >= 1
    assert report["duplicates"] >= 1
    harbor = db.query(GaEngineProspect).filter_by(
        organization_id="org-wr-shared", company_name="Harbor Clinics"
    ).one_or_none()
    assert harbor is None
    shared = shared_opportunity_id(
        organization_id="org-wr-shared",
        company_name="Harbor Clinics",
        opportunity_title="CRM support solicitation",
        source_url="https://osp.admin.mn.gov/notice/harbor-clinics",
    )
    ids = report.get("work_revenue_ids") or []
    assert any(item.get("shared_opportunity_id") == shared for item in ids)
    assert any(item.get("opportunity_id") == "NWO-harbor-1" for item in ids)


def test_operations_fulfillment_and_central_intelligence_prep(db):
    from app.core.nova.growth_agent.engine_central_intelligence import coordination_status
    from app.core.nova.growth_agent.models import GaEngineProposal

    engine = _engine(db, "org-ops-ci")
    engine.run("org-ops-ci", now=DAY, records=None, replies=[], actor_user_id="owner-1")
    prospect = (
        db.query(GaEngineProspect)
        .filter_by(organization_id="org-ops-ci", company_name="Harbor Clinics")
        .one()
    )
    GrowthAgentService(db).record_consent(
        "org-ops-ci",
        contact_id=prospect.contact_id,
        channel="email",
        purpose="marketing",
        status="opted_in",
        collection_source="owner_recorded_test_consent",
        actor_user_id="owner-1",
    )
    # Seed a proposal so fulfillment can mark handoff status.
    proposal = GaEngineProposal(
        id="prop-ops-ci-1",
        organization_id="org-ops-ci",
        prospect_id=prospect.id,
        summary="Draft consultation proposal",
        status="owner_approval_required",
        price_approved=False,
        charge=False,
        handoff_status="not_requested",
    )
    db.add(proposal)
    db.commit()

    denied = engine.prepare_operations_fulfillment(
        "org-ops-ci",
        prospect_id=prospect.id,
        now=DAY,
        actor_user_id="owner-1",
        owner_approved=False,
    )
    assert denied["status"] == "owner_approval_required"
    assert denied["operations_connected"] is False
    assert denied["live_email"] is False

    prepared = engine.prepare_operations_fulfillment(
        "org-ops-ci",
        prospect_id=prospect.id,
        now=DAY,
        actor_user_id="owner-1",
        owner_approved=True,
    )
    assert prepared["status"] == "prepared"
    assert prepared["operations_connected"] is True
    assert prepared["operations_agent"] == "nova_operations_agent"
    assert prepared["opportunity_id"] == prospect.fingerprint
    assert prepared["live_email"] is False
    assert prepared["charge"] is False
    assert prepared["enterprise_issue_593"] == "deferred"
    db.refresh(prospect)
    db.refresh(proposal)
    assert prospect.status == "operations_prepared"
    assert proposal.handoff_status == "operations_fulfillment_prepared"

    engine.set_pause("org-ops-ci", paused=True, actor_user_id="owner-1")
    paused = engine.prepare_operations_fulfillment(
        "org-ops-ci",
        prospect_id=prospect.id,
        now=DAY,
        actor_user_id="owner-1",
        owner_approved=True,
    )
    assert paused["status"] == "paused"

    ci = coordination_status()
    assert ci["prepared"] is True
    assert ci["issue"] == "542"
    assert ci["enterprise_issue_593"] == "deferred"
    assert "growth_engine" in ci["surfaces"]
    assert "operations_agent" in ci["surfaces"]
    assert engine.central_intelligence_status()["prepared"] is True
    delivery = engine.delivery_prep()
    assert delivery["live_send"] is False
    assert delivery["coordination"]["issue"] == "542"
