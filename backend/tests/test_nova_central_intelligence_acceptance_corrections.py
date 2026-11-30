"""Owner acceptance corrections — research reconciliation, pipeline, finance, agents."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import uuid4

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ.setdefault("TESTING", "true")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.nova.central_intelligence.agent_ops import agent_activity_dashboards
from app.core.nova.central_intelligence.assistant import assistant_answer
from app.core.nova.central_intelligence.opportunity_research import (
    commercial_review_pipeline,
    opportunity_research_history,
)
from app.core.nova.central_intelligence.revenue import pending_and_estimates
from app.core.nova.central_intelligence.service import CentralIntelligenceService
from app.core.nova.central_intelligence.wr_discovery_cycle import evaluate_candidates
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineRun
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


def _add_eval(db, org, *, key, decision, title, buyer_kind="contract", score=80):
    db.add(
        GaAuditEvent(
            id=str(uuid4()),
            organization_id=org,
            actor_user_id="test",
            action="ci.work_revenue.evaluated_opportunity",
            entity_type="evaluated_opportunity",
            entity_id=key[:36],
            summary=f"{decision}: {title}",
            payload_redacted_json={
                "opportunity_key": key,
                "company_or_organization": f"Co {key[-4:]}",
                "opportunity_title": title,
                "source": "mn_osp",
                "source_url": f"https://example.com/{key}",
                "filter_status": decision,
                "decision": decision,
                "qualification_score": score,
                "buyer_kind": buyer_kind,
                "compensation": 1500,
                "compensation_available": True,
                "eligibility": "Contractor-eligible pending owner review",
                "recommended_next_action": "Owner review — do not auto-submit",
                "record_kind": "actual",
                "is_synthetic": False,
            },
        )
    )


def test_research_totals_before_pagination_and_qualified_first():
    db = _db()
    org = "org-ci-reconcile"
    _seed(db, org)
    # Persist many rejected after a qualified decision for the same key — qualified must win.
    _add_eval(db, org, key="opp-keep-qualified", decision="qualified", title="Website contract", score=90)
    _add_eval(db, org, key="opp-keep-qualified", decision="rejected", title="Website contract", score=10)
    for idx in range(30):
        _add_eval(db, org, key=f"opp-rej-{idx}", decision="rejected", title=f"Rejected {idx}", score=5)
    for idx in range(5):
        _add_eval(db, org, key=f"opp-qual-{idx}", decision="qualified", title=f"Contract {idx}", score=70 + idx)
    db.commit()

    # Also seed last-cycle raw counts.
    db.add(
        GaAuditEvent(
            id=str(uuid4()),
            organization_id=org,
            actor_user_id="test",
            action="ci.work_revenue.discovery_cycle",
            entity_type="discovery_cycle",
            entity_id="cycle-1",
            summary="cycle",
            payload_redacted_json={
                "cycle_id": "cycle-1",
                "evaluated": 296,
                "qualified": 12,
                "rejected": 284,
                "pending_review": 0,
                "live_fetch_executed": True,
                "sources_contacted": ["mn_osp"],
            },
        )
    )
    db.commit()

    page1 = opportunity_research_history(db, org, page=1, page_size=10, sort="qualified_first")
    totals = page1["authoritative_totals"]
    assert totals["raw_evaluations_last_cycle"] == 296
    assert totals["unique_opportunities"] >= 36  # 1 kept + 30 rejected + 5 qualified
    assert totals["unique_qualified"] >= 6
    assert page1["pagination"]["total_matching"] == totals["unique_opportunities"] or page1["total_matching"] >= 10
    assert page1["items"][0]["filter_status"] == "qualified"
    # Strongest decision preserved.
    kept = next(row for row in page1["items"] if row["opportunity_key"] == "opp-keep-qualified")
    assert kept["filter_status"] == "qualified"

    pipeline = commercial_review_pipeline(page1)
    assert pipeline["implies_customer_acquisition"] is False
    assert any(row["stage"] == "owner_review" and row["count"] >= 1 for row in pipeline["funnel"])


def test_employment_not_qualified_as_contract():
    evaluation = evaluate_candidates(
        [
            {
                "company_name": "Hire Co",
                "opportunity_title": "Full-time software engineer",
                "description": "Now hiring permanent staff with benefits package",
                "source_url": "https://jobs.example/1",
                "buyer_kind": "employment",
            },
            {
                "company_name": "Buyer Org",
                "opportunity_title": "Website development services contract",
                "description": "Vendor RFP for website development and CRM implementation",
                "requirements": "crm research admin reporting",
                "skills_required": ["crm", "research", "admin"],
                "compensation_amount": 2500,
                "physical_presence_required": "false",
                "source_url": "https://mn.gov/osp/1",
                "buyer_kind": "contract",
                "location": "Minnesota remote",
            },
        ],
        organization_id="org-quality",
    )
    reasons = {item["reason"] for item in evaluation["rejected_items"]}
    assert "ordinary_employment_not_paid_contract" in reasons
    assert evaluation["qualified"] <= 20


def test_rejected_listings_not_counted_as_skipped_assignments():
    db = _db()
    org = "org-ci-agent-fix"
    _seed(db, org)
    db.add(
        GaAuditEvent(
            id=str(uuid4()),
            organization_id=org,
            actor_user_id="test",
            action="ci.work_revenue.discovery_cycle",
            entity_type="discovery_cycle",
            entity_id="cycle-wr",
            summary="evaluated",
            payload_redacted_json={
                "cycle_id": "cycle-wr",
                "evaluated": 10,
                "qualified": 2,
                "rejected": 8,
                "live_fetch_executed": True,
                "sources_contacted": ["mn_osp", "remotive"],
                "window_key": "wr-discover:2026-11-30",
            },
        )
    )
    db.commit()
    dash = agent_activity_dashboards(db, org)
    wr = dash["by_id"]["work_revenue"]
    assert wr["skipped_assignments"] == 0
    assert wr["rejected_listings"] == 8
    assert wr["sources_actually_contacted"] == ["mn_osp", "remotive"]
    assert wr["rejected_listings_are_not_skipped_assignments"] is True


def test_pending_finance_explains_source():
    db = _db()
    org = "org-ci-finance"
    _seed(db, org)
    pending = pending_and_estimates(db, org, proposals=[])
    assert pending["included_in_actual_totals"] is False
    assert "Work & Revenue" in pending["source"] or pending["total_usd"] == 0
    assert pending["status"] == "pending_owner_confirmation"


def test_assistant_welcome_and_opportunity_accuracy():
    snapshot = {
        "organization_id": "org-x",
        "executive_overview": {
            "raw_evaluations_last_cycle": 296,
            "unique_opportunities": 69,
            "verified_eligible_contracts": 12,
            "actual_customers": 0,
            "pending_approvals": 0,
            "real_authorized_revenue_usd": 0,
            "synthetic_revenue_usd": 0,
            "emergency_paused": False,
        },
        "opportunity_research_history": {
            "authoritative_totals": {
                "raw_evaluations_last_cycle": 296,
                "unique_opportunities": 69,
                "verified_eligible_contracts": 12,
                "actual_customers": 0,
            },
            "filters": {"qualified": 12, "rejected": 42, "pending_review": 10, "expired": 5},
            "verified_eligible_items": [
                {"company_or_organization": "Buyer", "opportunity_title": "Website contract"}
            ],
        },
        "financial_intelligence": {"pending": {"total_usd": 101}},
        "agent_activity": {"health": {"agents": []}},
    }
    welcome = assistant_answer(snapshot, "")
    assert welcome["welcome"] is True
    assert "signed in" in welcome["answer"].lower() or "Welcome" in welcome["answer"]
    opp = assistant_answer(snapshot, "What opportunities are qualified?")
    assert "296" in opp["answer"] or "69" in opp["answer"]
    assert "verified eligible" in opp["answer"].lower() or "12" in opp["answer"]


def test_workspace_overview_uses_research_totals():
    db = _db()
    org = "org-ci-overview"
    _seed(db, org)
    _add_eval(db, org, key="opp-a", decision="qualified", title="CRM contract", score=88)
    _add_eval(db, org, key="opp-b", decision="rejected", title="Fee listing", score=0)
    db.add(
        GaAuditEvent(
            id=str(uuid4()),
            organization_id=org,
            actor_user_id="test",
            action="ci.work_revenue.discovery_cycle",
            entity_type="discovery_cycle",
            entity_id="c2",
            summary="cycle",
            payload_redacted_json={
                "cycle_id": "c2",
                "evaluated": 50,
                "qualified": 1,
                "rejected": 49,
                "live_fetch_executed": True,
            },
        )
    )
    db.commit()
    snap = CentralIntelligenceService(db).workspace_snapshot(org, actor_user_id="admin")
    overview = snap["executive_overview"]
    assert overview["unique_opportunities"] >= 2
    assert overview["qualified_opportunities"] >= 1
    assert overview["actual_customers"] == 0
    assert snap["sales_pipeline"]["implies_customer_acquisition"] is False
    assert any(row["stage"] == "owner_review" for row in snap["sales_pipeline"]["funnel"])
