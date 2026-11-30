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

from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.engine_schedule import EngineScheduleLoop, start_runtime_engine_schedule
from app.core.nova.growth_agent.engine_sources import PermittedResearch, ReplyMailbox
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
            "title": "Supervised intake coordinator",
            "company_name": "Harbor Clinics",
            "description": "Clinics need supervised intake across sites.",
            "url": "https://remotive.com/remote-jobs/harbor-clinics",
            "candidate_required_location": "USA",
            "email": "ops@harborclinics.example",
        },
        {
            "title": "Business development coordination",
            "company_name": "Lisbon Works",
            "description": "International team needs business development coordination.",
            "url": "https://remotive.com/remote-jobs/lisbon-works",
            "candidate_required_location": "Portugal",
            "email": "ops@lisbonworks.example",
        },
        {
            "title": "Pastry chef",
            "company_name": "Snack Cart",
            "description": "Bake bread for a local cart.",
            "url": "https://remotive.com/remote-jobs/snack-cart",
            "candidate_required_location": "France",
        },
        {
            "title": "Supervised intake records",
            "company_name": "Secret Co",
            "description": "SSN 123-45-6789 on file for supervised intake.",
            "url": "https://remotive.com/remote-jobs/secret-co",
            "candidate_required_location": "USA",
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
    assert harbor.source_url.startswith("https://remotive.com/")
    lisbon = db.query(GaEngineProspect).filter_by(company_name="Lisbon Works").one()
    assert lisbon.country == "INTL"
    assert lisbon.status == "qualified"


def test_daily_cap_holds_for_independent_discovery(db):
    jobs = [
        {
            "title": "Supervised intake coordinator",
            "company_name": f"Clinic {index}",
            "description": "Needs supervised intake.",
            "url": f"https://remotive.com/remote-jobs/clinic-{index}",
            "candidate_required_location": "Worldwide",
            "email": f"ops@clinic{index}.example",
        }
        for index in range(21)
    ]
    engine = _engine(db, "org-cap", jobs=jobs)
    report = engine.run("org-cap", now=DAY, records=[], replies=[], actor_user_id="owner-1")
    assert report["qualified"] == 20
    assert report["capped"] == 1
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
        captured["query"] = query
        captured["provider_ids"] = list(provider_ids or [])
        captured["include_simulated"] = include_simulated
        return {
            "jobs": [
                {
                    "title": "Supervised intake lead",
                    "company_name": "North Clinic",
                    "description": "National clinics need supervised intake.",
                    "source_url": "https://remoteok.com/jobs/north-clinic",
                    "geography": "United States",
                    "source_attribution": "RemoteOK",
                    "provider_id": "remoteok",
                }
            ],
            "providers_queried": list(provider_ids or []),
        }

    import app.core.nova.v3.multi_source_discovery as discovery

    monkeypatch.setattr(discovery, "search_multi_source_jobs", fake)
    rows, meta = PermittedResearch().discover(SimpleNamespace(services_json=["supervised intake"]))
    assert meta["status"] == "live"
    assert meta["provider"] == "permitted_public"
    assert "remotive" in captured["provider_ids"]
    assert "remoteok" in captured["provider_ids"]
    assert "jobicy" in captured["provider_ids"]
    assert captured["include_simulated"] is False
    assert rows[0]["company_name"] == "North Clinic"
    assert rows[0]["country"] == "US"
    assert rows[0]["source_name"] == "RemoteOK"
    assert "@" not in rows[0]["email"]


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
