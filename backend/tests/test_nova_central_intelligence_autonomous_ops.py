"""Autonomous business operations + executive visibility acceptance."""

from __future__ import annotations

import os
from pathlib import Path

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ.pop("NOVA_GROWTH_AUTHORIZED_EMAIL", None)
os.environ.pop("NOVA_GROWTH_AUTHORIZED_INBOX", None)
os.environ.setdefault("TESTING", "true")
# Do not force SYNTHETIC_FULFILLMENT off at import time — that pollutes sibling suites.

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.nova.central_intelligence.agent_ops import agent_activity_dashboards
from app.core.nova.central_intelligence.auto_reports import build_automatic_reports
from app.core.nova.central_intelligence.mailbox_ops import (
    business_mailbox_status,
    process_synthetic_mailbox,
)
from app.core.nova.central_intelligence.opportunity_research import opportunity_research_history
from app.core.nova.central_intelligence.service import CentralIntelligenceService
from app.core.nova.central_intelligence.wr_discovery_cycle import (
    evaluate_candidates,
    run_work_revenue_discovery_cycle,
)
from app.core.nova.growth_agent.models import GaEngineRun
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.db import models as db_models
from app.db.session import Base
from tests.test_nova_central_intelligence_final_acceptance import _seed
from uuid import uuid4

STATIC = Path(__file__).resolve().parents[1] / "static" / "nova-central-intelligence"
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


def test_mailbox_synthetic_classification_and_authorization_report():
    result = process_synthetic_mailbox(
        [
            {
                "id": "1",
                "from": "buyer@example.com",
                "subject": "AMICOR Nova website development inquiry",
                "body": "Can you help with pricing for a CRM implementation?",
                "is_synthetic": True,
            },
            {
                "id": "2",
                "from": "buyer@example.com",
                "subject": "Re: AMICOR Nova website development inquiry",
                "body": "Following up with more detail",
                "is_synthetic": True,
            },
            {
                "id": "1",
                "from": "buyer@example.com",
                "subject": "AMICOR Nova website development inquiry",
                "body": "Can you help with pricing for a CRM implementation?",
                "is_synthetic": True,
            },
            {
                "id": "3",
                "from": "clinic@health.example",
                "subject": "Patient dialysis ride request",
                "body": "NEMT appointment transport for tomorrow",
                "is_synthetic": True,
            },
            {
                "id": "4",
                "from": "partner@example.com",
                "subject": "Partnership contract draft",
                "body": "Please review the MSA and statement of work",
                "is_synthetic": True,
            },
            {
                "id": "5",
                "from": "lead@example.com",
                "subject": "Stop contacting me",
                "body": "Please unsubscribe and opt-out",
                "is_synthetic": True,
            },
        ]
    )
    assert result["external_send"] is False
    assert result["live_email"] is False
    assert result["duplicate_prevention"] == "message_level_persistent"
    assert result["new_replies_in_existing_threads_kept"] is True
    assert result["duplicates_prevented"] >= 1
    # New reply in same thread (id=2) must not be discarded as a duplicate.
    assert any(
        row.get("id") == "2" or row.get("message_identity")
        for row in result["messages"]
        if not row.get("duplicate_message") and row.get("thread_continued")
    ) or any(not row.get("duplicate_message") and row.get("thread_continued") for row in result["messages"])
    lanes = {row["lane"] for row in result["messages"]}
    assert "healthcare_separate" in lanes
    assert "nova_business" in lanes
    assert any(row["opt_out"] for row in result["messages"])
    assert any(row["escalate_to_owner"] for row in result["messages"])

    status = business_mailbox_status(probe=False)
    assert status["live_email"] is False
    assert status["external_send"] is False
    assert status["authorized_send"] is False
    assert any(
        item.get("flag") == "NOVA_GROWTH_AUTHORIZED_EMAIL"
        for item in status["authorization_required_for_activation"]
    )


def test_wr_discovery_rejects_fees_awards_duplicates_and_never_submits():
    evaluation = evaluate_candidates(
        [
            {
                "company_name": "City of Test",
                "opportunity_title": "Website development services",
                "description": "Remote website development and CRM implementation support",
                "requirements": "administrative support and reporting",
                "skills_required": ["crm", "research", "admin"],
                "compensation_amount": 2500,
                "compensation_type": "fixed",
                "physical_presence_required": "false",
                "source_url": "https://example.com/a",
                "location": "Minnesota remote",
            },
            {
                "company_name": "Fee Portal",
                "opportunity_title": "Pay to apply listing",
                "description": "Application fee required before bidding",
                "source_url": "https://example.com/fee",
            },
            {
                "company_name": "Awarded Corp",
                "opportunity_title": "Contract award notice",
                "description": "This solicitation was awarded last week",
                "source_url": "https://example.com/award",
            },
            {
                "company_name": "City of Test",
                "opportunity_title": "Website development services",
                "description": "Duplicate of the first listing",
                "source_url": "https://example.com/a",
            },
        ],
        organization_id="org-wr-disc",
    )
    assert evaluation["auto_submit"] is False
    assert evaluation["applications_submitted"] == 0
    assert evaluation["contracts_accepted"] == 0
    assert evaluation["rejected"] >= 2
    reasons = {item["reason"] for item in evaluation["rejected_items"]}
    assert "application_fee" in reasons
    assert "awarded" in reasons
    assert "duplicate_listing" in reasons


def test_agent_dashboards_and_execution_windows_are_evidence_based():
    db = _db()
    org = "org-ci-auto-ops"
    _seed(db, org)
    for idx, status in enumerate(["completed", "failed", "skipped", "completed"]):
        db.add(
            GaEngineRun(
                id=str(uuid4()),
                organization_id=org,
                window_key=f"discover:2026-11-{20 + idx}",
                status=status,
                attempt_number=1,
                result_json={"messages_sent": 0},
                error_code="boom" if status == "failed" else "",
            )
        )
    db.commit()

    dashboards = agent_activity_dashboards(db, org)
    growth = dashboards["by_id"]["growth_engine"]
    assert growth["database_ready_is_not_active_execution"] is True
    assert growth["browser_session_required"] is False
    assert growth["results_obtained"]["execution_windows_recorded"] >= 4
    assert growth["completed_assignments"] >= 2
    assert growth["failed_or_interrupted_assignments"] >= 1
    assert growth["live_email"] is False
    assert "growth_schedule_enabled" in dashboards["scheduling_reliability"]

    research = opportunity_research_history(db, org)
    assert research["duplicate_prevention"]
    assert research["auto_submit"] is False
    assert set(research["filters"]) >= {"qualified", "rejected", "pending_review", "expired"}


def test_automatic_reports_generate_even_when_zero_qualify():
    db = _db()
    org = "org-ci-auto-reports"
    _seed(db, org)
    reports = build_automatic_reports(db, org, persist=True)
    assert reports["manual_chatgpt_summary"] is False
    assert reports["even_when_zero_qualified"] is True
    assert reports["reports"]["daily"]["summary"]
    assert reports["reports"]["opportunity_discovery"]["kind"] == "opportunity_discovery"
    assert reports["reports"]["email_activity"]["external_send"] is False
    assert "daily" in reports["reports"]
    assert "weekly" in reports["reports"]
    assert "monthly" in reports["reports"]


def test_workspace_snapshot_includes_autonomous_ops_surfaces():
    db = _db()
    org = "org-ci-auto-workspace"
    _seed(db, org)
    snapshot = CentralIntelligenceService(db).workspace_snapshot(org, actor_user_id="admin-1")
    assert "dashboards" in snapshot["agent_activity"]
    assert snapshot["agent_activity"]["dashboards"]["by_id"]["growth_engine"]["agent_id"] == "growth_engine"
    assert snapshot["opportunity_research_history"]["available"] is True
    assert snapshot["mailbox_operations"]["external_send"] is False
    # Dashboard retrieves only — it must not claim to have just authored live discovery.
    assert snapshot["automatic_reports"].get("retrieved_only") is True
    assert snapshot["agent_activity"]["work_revenue"]["discovery_cycle"].get("auto_submit") is False
    assert snapshot["system_settings"]["schedules"]["browser_independent"] is True


def test_executive_shell_exposes_agent_and_research_panels():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "master.js").read_text(encoding="utf-8")
    assert 'id="agent-dashboards"' in html
    assert 'id="opportunity-research"' in html
    assert "Opportunity research history" in js
    assert "automatic_reports" in js
    assert "clearWorkspaceDom" in js
    assert "agent-dashboards" in js


def test_discovery_cycle_fixture_mode_safe():
    db = _db()
    org = "org-ci-disc-cycle"
    _seed(db, org)
    result = run_work_revenue_discovery_cycle(
        db,
        org,
        candidates=[
            {
                "company_name": "Expired Co",
                "opportunity_title": "Closed RFP",
                "description": "This opportunity expired yesterday",
                "source_url": "https://example.com/expired",
            }
        ],
        persist_audit=True,
        allow_simulated_fallback=False,
    )
    assert result["live_fetch_executed"] is False
    assert result["simulated_fallback_used"] is False
    assert result["auto_submit"] is False
    assert result["evaluation"]["rejected"] >= 1


def test_discovery_cycle_empty_stays_zero_without_fallback():
    db = _db()
    org = "org-ci-disc-empty"
    _seed(db, org)
    result = run_work_revenue_discovery_cycle(
        db,
        org,
        candidates=[],
        persist_audit=False,
        allow_simulated_fallback=False,
    )
    assert result["source_mode"] == "zero_genuine_results"
    assert result["simulated_fallback_used"] is False
    assert result["evaluation"]["evaluated"] == 0
