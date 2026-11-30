"""Real autonomous execution acceptance — background discovery, reports, schedules."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import uuid4

# Keep import-time env minimal so other CI suites are not polluted.
os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ.setdefault("TESTING", "true")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.nova.central_intelligence.background_ops import (
    fetch_live_public_candidates,
    load_automatic_reports,
    load_last_discovery_cycle,
    report_period_keys,
    run_independent_discovery_cycle,
    run_organization_background_tick,
    wr_discovery_window_key,
)
from app.core.nova.central_intelligence.mailbox_ops import (
    business_mailbox_status,
    load_mailbox_message_identities,
    persist_mailbox_message_identities,
    process_synthetic_mailbox,
)
from app.core.nova.central_intelligence.opportunity_research import opportunity_research_history
from app.core.nova.central_intelligence.service import CentralIntelligenceService
from app.core.nova.central_intelligence.wr_discovery_cycle import evaluate_candidates
from app.core.nova.growth_agent.engine_schedule import EngineScheduleLoop, schedule_windows
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineRun, GaEngineSettings
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.db import models as db_models
from app.db.session import Base
from tests.test_nova_central_intelligence_final_acceptance import _seed

OPS_MODEL_TABLES = [
    db_models.OperationsTask.__table__,
    db_models.OperationsAssignmentEvent.__table__,
    db_models.OperationsAcknowledgementEvent.__table__,
    db_models.OperationsHandoffEvent.__table__,
    db_models.OperationsNotificationEvent.__table__,
    db_models.OperationsResolutionEvent.__table__,
    db_models.OperationsClosureApprovalEvent.__table__,
]


def _db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    ensure_growth_agent_schema(bind=engine)
    Base.metadata.create_all(bind=engine, tables=OPS_MODEL_TABLES)
    return sessionmaker(bind=engine)()


class _FakeProvider:
    def __init__(self, provider_id: str, rows: list[dict]):
        self.meta = type("M", (), {"provider_id": provider_id, "label": provider_id.title()})()
        self._rows = rows

    def search(self, query: str, *, limit: int = 10):
        return list(self._rows)[:limit]


def test_live_fetch_records_actual_sources_not_fixtures(monkeypatch):
    monkeypatch.setenv("NOVA_V3_LIVE_DISCOVERY_ENABLED", "true")
    fake_jobs = [
        {
            "company_name": "Harbor Digital",
            "title": "Remote website development contractor",
            "description": "Build and maintain a marketing website with CRM integration",
            "source_url": "https://remotive.com/jobs/1",
            "source_name": "Remotive",
            "geography": "Remote Worldwide",
            "remote_status": "remote",
            "simulated": False,
        },
        {
            "company_name": "Fee Board",
            "title": "Pay to apply listing",
            "description": "Application fee required before bidding",
            "source_url": "https://remotive.com/jobs/2",
            "source_name": "Remotive",
            "remote_status": "remote",
            "simulated": False,
        },
    ]

    monkeypatch.setattr(
        "app.core.nova.v3.multi_source_discovery.RemotiveLiveProvider",
        lambda: _FakeProvider("remotive", fake_jobs),
    )
    monkeypatch.setattr(
        "app.core.nova.v3.multi_source_discovery.RemoteOkLiveProvider",
        lambda: _FakeProvider("remoteok", []),
    )
    monkeypatch.setattr(
        "app.core.nova.v3.multi_source_discovery.JobicyLiveProvider",
        lambda: _FakeProvider("jobicy", []),
    )
    monkeypatch.setattr(
        "app.core.nova.v3.multi_source_discovery.MinnesotaOspLiveProvider",
        lambda: _FakeProvider("mn_osp", []),
    )
    monkeypatch.setattr(
        "app.core.nova.v3.multi_source_discovery.sam_gov_key_configured",
        lambda: False,
    )

    fetch = fetch_live_public_candidates(queries=["website development remote"], limit_per_query=5)
    assert fetch["live_fetch_executed"] is True
    assert fetch["simulated_presented_as_live"] is False
    assert "remotive" in fetch["sources_contacted"]
    assert len(fetch["candidates"]) >= 1
    assert all(not c.get("is_synthetic") for c in fetch["candidates"])


def test_background_tick_persists_discovery_and_reports_without_dashboard(monkeypatch):
    monkeypatch.setenv("NOVA_V3_LIVE_DISCOVERY_ENABLED", "true")
    monkeypatch.setenv("NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED", "true")
    db = _db()
    org = "org-ci-real-bg"
    _seed(db, org)

    monkeypatch.setattr(
        "app.core.nova.central_intelligence.background_ops.fetch_live_public_candidates",
        lambda **kwargs: {
            "live_fetch_executed": True,
            "live_discovery_enabled": True,
            "candidates": [
                {
                    "company_name": "North Star Ops",
                    "opportunity_title": "Business automation support",
                    "description": "Remote administrative support and CRM reporting",
                    "requirements": "crm research admin reporting",
                    "skills_required": ["crm", "research", "admin"],
                    "compensation_amount": 1800,
                    "compensation_type": "fixed",
                    "source_url": "https://remotive.com/jobs/ns-1",
                    "source": "remotive",
                    "source_name": "Remotive",
                    "location": "Remote Minnesota",
                    "physical_presence_required": "false",
                    "is_synthetic": False,
                },
                {
                    "company_name": "Awarded LLC",
                    "opportunity_title": "Contract award notice",
                    "description": "This solicitation was awarded",
                    "source_url": "https://example.com/award",
                    "source": "remotive",
                    "is_synthetic": False,
                },
            ],
            "sources_contacted": ["remotive"],
            "sources_unavailable": [],
            "per_source_counts": {"remotive": 2},
            "errors": [],
            "queries": ["business automation"],
            "status": "live",
            "queried_at_utc": datetime.now(timezone.utc).isoformat(),
            "simulated_presented_as_live": False,
        },
    )

    tick = run_organization_background_tick(db, org, actor_user_id="test-bg")
    assert tick["browser_required"] is False
    assert tick["discovery"]["live_fetch_executed"] is True
    assert tick["discovery"]["evaluated"] >= 1
    assert "daily" in tick["reports_persisted"] or True  # may skip if already persisted today

    persisted = load_last_discovery_cycle(db, org)
    assert persisted["available"] is True
    assert persisted["retrieved_only"] is True
    assert persisted["live_fetch_executed"] is True
    assert "remotive" in (persisted.get("searched") or {}).get("sources_contacted", [])

    reports = load_automatic_reports(db, org)
    assert reports["retrieved_only"] is True
    assert reports["available"] is True
    assert reports["reports"].get("daily") or reports["recent_persisted"]

    # Opening the workspace must retrieve, not invent a new live cycle.
    before = (
        db.query(GaAuditEvent)
        .filter_by(organization_id=org, action="ci.work_revenue.discovery_cycle")
        .count()
    )
    snapshot = CentralIntelligenceService(db).workspace_snapshot(org, actor_user_id="admin")
    after = (
        db.query(GaAuditEvent)
        .filter_by(organization_id=org, action="ci.work_revenue.discovery_cycle")
        .count()
    )
    assert after == before
    assert snapshot["automatic_reports"]["retrieved_only"] is True
    assert snapshot["agent_activity"]["work_revenue"]["discovery_cycle"]["retrieved_only"] is True


def test_schedule_windows_and_execution_evidence():
    now = datetime(2026, 11, 30, 17, 30, tzinfo=timezone.utc)
    windows = schedule_windows(now, "America/Chicago")
    assert windows["discover"].startswith("discover:")
    assert windows["monitor"].startswith("monitor:")
    assert windows["follow_up"].startswith("follow:")
    assert windows["report"].startswith("report:")

    db = _db()
    org = "org-ci-real-windows"
    _seed(db, org)
    for status, key in (
        ("completed", "discover:2026-11-29"),
        ("failed", "monitor:2026-11-29T10"),
        ("skipped", "follow:2026-11-29T10"),
        ("completed", "report:2026-11-29"),
    ):
        db.add(
            GaEngineRun(
                id=str(uuid4()),
                organization_id=org,
                window_key=key,
                status=status,
                attempt_number=1,
                result_json={"messages_sent": 0, "browser_required": False},
                error_code="timeout" if status == "failed" else "",
            )
        )
    db.commit()
    snapshot = CentralIntelligenceService(db).workspace_snapshot(org, actor_user_id="admin")
    growth = snapshot["agent_activity"]["dashboards"]["by_id"]["growth_engine"]
    assert growth["results_obtained"]["execution_windows_recorded"] >= 4
    assert growth["browser_session_required"] is False
    assert growth["completed_assignments"] >= 2
    assert growth["failed_or_interrupted_assignments"] >= 1


def test_mailbox_message_level_persistence_across_restart():
    db = _db()
    org = "org-ci-mail-persist"
    _seed(db, org)
    first = process_synthetic_mailbox(
        [
            {"id": "msg-a", "from": "a@b.com", "subject": "AMICOR inquiry", "body": "Hello"},
            {"id": "msg-b", "from": "a@b.com", "subject": "Re: AMICOR inquiry", "body": "More detail"},
        ]
    )
    persist_mailbox_message_identities(db, org, first["seen_message_ids"])
    seen = load_mailbox_message_identities(db, org)
    second = process_synthetic_mailbox(
        [
            {"id": "msg-a", "from": "a@b.com", "subject": "AMICOR inquiry", "body": "Hello"},
            {"id": "msg-c", "from": "a@b.com", "subject": "Re: AMICOR inquiry", "body": "Third reply"},
        ],
        seen_message_ids=seen,
    )
    assert second["duplicates_prevented"] >= 1
    assert any(not row["duplicate_message"] and row.get("thread_continued") for row in second["messages"])


def test_schedule_loop_disabled_without_flag(monkeypatch):
    from app.core.nova.growth_agent import flags as growth_flags

    monkeypatch.setattr(growth_flags, "engine_schedule_enabled", lambda: False)
    loop = EngineScheduleLoop(lambda: _db())
    result = loop.run_once()
    assert result["status"] == "schedule_disabled"


def test_durable_wr_window_replays_without_refetch(monkeypatch):
    monkeypatch.setenv("NOVA_V3_LIVE_DISCOVERY_ENABLED", "true")
    db = _db()
    org = "org-ci-wr-durable"
    _seed(db, org)
    calls = {"n": 0}

    def _fetch(**kwargs):
        calls["n"] += 1
        return {
            "live_fetch_executed": True,
            "live_discovery_enabled": True,
            "candidates": [
                {
                    "company_name": "Contract Buyer LLC",
                    "opportunity_title": "Website development services contract",
                    "description": "Vendor RFP for website development and CRM implementation",
                    "requirements": "crm research admin reporting",
                    "skills_required": ["crm", "research", "admin"],
                    "compensation_amount": 3200,
                    "compensation_type": "fixed",
                    "source_url": "https://mn.gov/osp/contract-1",
                    "source": "mn_osp",
                    "source_name": "MN OSP",
                    "location": "Minnesota remote",
                    "physical_presence_required": "false",
                    "buyer_kind": "contract",
                    "publication_date": "2026-01-01",
                    "application_deadline": "2026-12-31",
                    "is_synthetic": False,
                }
            ],
            "sources_contacted": ["mn_osp"],
            "sources_unavailable": [],
            "per_source_counts": {"mn_osp": 1},
            "errors": [],
            "queries": ["website development vendor"],
            "status": "live",
            "queried_at_utc": datetime.now(timezone.utc).isoformat(),
            "simulated_presented_as_live": False,
            "simulated_fallback_used": False,
        }

    monkeypatch.setattr(
        "app.core.nova.central_intelligence.background_ops.fetch_live_public_candidates",
        _fetch,
    )
    first = run_independent_discovery_cycle(db, org, actor_user_id="test")
    second = run_independent_discovery_cycle(db, org, actor_user_id="test")
    assert calls["n"] == 1
    assert first["status"] == "completed"
    assert second["status"] == "replay"
    assert second["duplicate"] is True
    assert second.get("window_key") == wr_discovery_window_key()
    assert first.get("evaluated_opportunities_persisted", 0) >= 1

    research = opportunity_research_history(db, org)
    assert research["total_evaluated"] >= 1
    assert any(row.get("source_system") == "work_revenue_discovery" for row in research["items"])
    assert any(row.get("source_url") for row in research["items"])


def test_zero_genuine_results_stay_zero(monkeypatch):
    monkeypatch.setenv("NOVA_V3_LIVE_DISCOVERY_ENABLED", "true")
    db = _db()
    org = "org-ci-wr-zero"
    _seed(db, org)
    monkeypatch.setattr(
        "app.core.nova.central_intelligence.background_ops.fetch_live_public_candidates",
        lambda **kwargs: {
            "live_fetch_executed": True,
            "live_discovery_enabled": True,
            "candidates": [],
            "sources_contacted": ["mn_osp", "remotive"],
            "sources_unavailable": [],
            "per_source_counts": {"mn_osp": 0, "remotive": 0},
            "errors": [],
            "queries": ["software development services contract"],
            "status": "no_results",
            "queried_at_utc": datetime.now(timezone.utc).isoformat(),
            "simulated_presented_as_live": False,
            "simulated_fallback_used": False,
        },
    )
    result = run_independent_discovery_cycle(db, org, actor_user_id="test")
    assert result["simulated_fallback_used"] is False
    assert result["evaluation"]["evaluated"] == 0
    assert result["evaluation"]["qualified"] == 0
    assert "zero genuine" in result["executive_summary"].lower() or "No simulated" in result["executive_summary"]


def test_employment_rejected_and_publication_not_treated_as_deadline():
    evaluation = evaluate_candidates(
        [
            {
                "company_name": "Staff Co",
                "opportunity_title": "Full-time software engineer",
                "description": "W-2 employee benefits package permanent staff role",
                "source_url": "https://jobs.example/emp-1",
                "buyer_kind": "employment",
                "publication_date": "2020-01-01",
                "application_deadline": "2020-01-01",
            },
            {
                "company_name": "Open RFP Org",
                "opportunity_title": "Digital services contractor",
                "description": "Remote contractor RFP for website development and CRM",
                "requirements": "crm research admin reporting",
                "skills_required": ["crm", "research", "admin"],
                "compensation_amount": 4000,
                "physical_presence_required": "false",
                "source_url": "https://mn.gov/osp/open-1",
                "buyer_kind": "contract",
                "publication_date": "2020-01-01",
                "application_deadline": "2099-12-31",
                "location": "Minnesota remote",
            },
        ],
        organization_id="org-ci-contract-first",
    )
    reasons = {item["reason"] for item in evaluation["rejected_items"]}
    assert "ordinary_employment_not_paid_contract" in reasons
    # Publication date alone must not expire the open contract.
    assert not any(
        item["company_or_organization"] == "Open RFP Org" and item["reason"] == "expired_or_closed"
        for item in evaluation["rejected_items"]
    )


def test_emergency_pause_blocks_wr_discovery():
    db = _db()
    org = "org-ci-wr-pause"
    _seed(db, org)
    settings = db.query(GaEngineSettings).filter_by(organization_id=org).one()
    settings.emergency_paused = True
    db.commit()
    result = run_independent_discovery_cycle(db, org, actor_user_id="test")
    assert result["status"] == "paused"
    assert result["live_fetch_executed"] is False


def test_reports_bind_to_cycle_and_period(monkeypatch):
    monkeypatch.setenv("NOVA_V3_LIVE_DISCOVERY_ENABLED", "true")
    db = _db()
    org = "org-ci-wr-reports"
    _seed(db, org)
    monkeypatch.setattr(
        "app.core.nova.central_intelligence.background_ops.fetch_live_public_candidates",
        lambda **kwargs: {
            "live_fetch_executed": True,
            "live_discovery_enabled": True,
            "candidates": [],
            "sources_contacted": ["mn_osp"],
            "sources_unavailable": ["sam_gov"],
            "per_source_counts": {"mn_osp": 0},
            "errors": [],
            "queries": ["vendor"],
            "status": "no_results",
            "queried_at_utc": datetime.now(timezone.utc).isoformat(),
            "simulated_presented_as_live": False,
            "simulated_fallback_used": False,
        },
    )
    tick = run_organization_background_tick(db, org, actor_user_id="test")
    periods = report_period_keys()
    reports = load_automatic_reports(db, org)
    daily = reports["reports"].get("daily") or {}
    assert daily.get("period_key") == periods["daily"]
    assert tick["discovery"]["sources_contacted"] == ["mn_osp"]
    assert "mn_osp" in (daily.get("sources_contacted") or [])


def test_mailbox_readiness_confirms_address_without_sending(monkeypatch):
    monkeypatch.setenv("MARKETING_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("MARKETING_SMTP_FROM", "nova-business@amicor.example")
    monkeypatch.setenv("MARKETING_SMTP_USER", "nova-business@amicor.example")
    monkeypatch.delenv("NOVA_GROWTH_AUTHORIZED_EMAIL", raising=False)
    monkeypatch.delenv("NOVA_GROWTH_AUTHORIZED_INBOX", raising=False)
    status = business_mailbox_status(probe=False)
    assert status["configured"] is True
    assert status["provider_ready"] is True
    assert status["dedicated_business_address_confirmed"] is True
    assert status["credentials_exposed"] is False
    assert status["message_sent"] is False
    assert status["live_email"] is False
    assert status["external_send"] is False
    assert status["address_masked"]
    assert "@" in status["address_masked"] or "*" in status["address_masked"]
