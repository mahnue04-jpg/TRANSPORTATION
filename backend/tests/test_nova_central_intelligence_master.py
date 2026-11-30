"""Central Intelligence Master Workspace integration (issue #542)."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED"] = "true"
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"

from app.core.nova.central_intelligence.fulfillment import (
    connect_owner_approved_fulfillment,
    ops_tables_ready,
)
from app.core.nova.central_intelligence.service import CentralIntelligenceService
from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.engine_central_intelligence import shared_opportunity_id
from app.core.nova.growth_agent.engine_sources import PermittedResearch, ReplyMailbox
from app.core.nova.growth_agent.models import GaEngineProposal, GaEngineProspect
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService
from app.db import models as db_models
from app.db.session import Base
from tests.test_nova_growth_engine import Directory, _activate

DAY = datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc)

OPS_MODEL_TABLES = [
    db_models.OperationsTask.__table__,
    db_models.OperationsAssignmentEvent.__table__,
    db_models.OperationsAcknowledgementEvent.__table__,
    db_models.OperationsHandoffEvent.__table__,
    db_models.OperationsNotificationEvent.__table__,
    db_models.OperationsResolutionEvent.__table__,
    db_models.OperationsClosureApprovalEvent.__table__,
]


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    ensure_growth_agent_schema(bind=engine)
    Base.metadata.create_all(bind=engine, tables=OPS_MODEL_TABLES)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


def _jobs():
    return [
        {
            "title": "CRM support solicitation",
            "company_name": "Harbor Clinics",
            "description": (
                "Request for proposal for CRM support and customer-support operations "
                "including email drafts, reporting, and website updates across clinic sites."
            ),
            "url": "https://osp.admin.mn.gov/notice/harbor-clinics-ci",
            "source_attribution": "Minnesota OSP",
            "provider_id": "mn_osp",
            "candidate_required_location": "USA",
            "email": "ops@harborclinics.example",
            "job_type": "contract",
            "response_deadline": "2027-06-01",
        }
    ]


def _seed_engine(db, org: str) -> GrowthEngine:
    _activate(db, org)
    source = PermittedResearch(fetch=lambda query, limit: list(_jobs()))
    engine = GrowthEngine(db, Directory(), source=source, mailbox=ReplyMailbox())
    engine.save_settings(
        org,
        {
            "preset": "amicor",
            "approved_channels": ["email"],
            "controls": {
                "research": True,
                "qualification": True,
                "outreach": False,
                "monitoring": True,
                "scheduling": True,
                "proposals": True,
                "operations_handoff": True,
                "daily_report": True,
            },
        },
    )
    return engine


def test_ops_tables_ready_and_page_assets_exist():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "static" / "nova-central-intelligence"
    assert (root / "index.html").is_file()
    assert (root / "master.css").is_file()
    assert (root / "master.js").is_file()
    html = (root / "index.html").read_text(encoding="utf-8")
    assert "Nova Central Intelligence — Master Workspace" in html
    assert "Executive overview" in html
    assert "Approval center" in html
    assert "Conversational Nova" in html


def test_master_workspace_snapshot_labels_synthetic_and_blocks_charges(db):
    org = "org-ci-master"
    engine = _seed_engine(db, org)
    engine.run(org, now=DAY, records=None, replies=[], actor_user_id="owner-1")
    svc = CentralIntelligenceService(db)
    snap = svc.workspace_snapshot(org, actor_user_id="owner-1")
    assert snap["title"].startswith("Nova Central Intelligence")
    assert snap["issue"] == "542"
    assert snap["enterprise_issue_593"] == "deferred"
    assert snap["charge"] is False
    assert snap["live_email"] is False
    assert snap["executive_overview"]["synthetic_prospects"] >= 1
    assert snap["products_independent"]["growth_engine"] is True
    assert any(row["record_kind"] == "simulated" for row in snap["customers_and_opportunities"])
    answer = svc.assistant_reply(org, message="What is the emergency pause state?", actor_user_id="owner-1")
    assert answer["paid_model"] is False
    assert "pause" in answer["answer"].lower() or "OFF" in answer["answer"] or "ON" in answer["answer"]


def test_owner_approved_ops_acceptance_delivery_and_revenue_reconciliation(db):
    org = "org-ci-fulfill"
    assert ops_tables_ready(db) is True
    engine = _seed_engine(db, org)
    engine.run(org, now=DAY, records=None, replies=[], actor_user_id="owner-1")
    prospect = (
        db.query(GaEngineProspect)
        .filter_by(organization_id=org, company_name="Harbor Clinics")
        .one()
    )
    assert prospect.is_synthetic is True
    shared = shared_opportunity_id(
        organization_id=org,
        company_name=prospect.company_name,
        opportunity_title=prospect.title,
        source_url=prospect.source_url or "",
    )
    assert prospect.fingerprint == shared

    GrowthAgentService(db).record_consent(
        org,
        contact_id=prospect.contact_id,
        channel="email",
        purpose="marketing",
        status="opted_in",
        collection_source="owner_recorded_test_consent",
        actor_user_id="owner-1",
    )
    db.add(
        GaEngineProposal(
            id="prop-ci-master-1",
            organization_id=org,
            prospect_id=prospect.id,
            summary="Synthetic consultation draft",
            status="owner_approval_required",
            price_approved=False,
            charge=False,
        )
    )
    db.commit()

    denied = connect_owner_approved_fulfillment(
        db,
        organization_id=org,
        prospect_id=prospect.id,
        actor_user_id="owner-1",
        owner_approved=False,
    )
    assert denied["status"] == "owner_approval_required"

    connected = connect_owner_approved_fulfillment(
        db,
        organization_id=org,
        prospect_id=prospect.id,
        actor_user_id="owner-1",
        owner_approved=True,
        now=DAY,
    )
    assert connected["status"] == "connected"
    assert connected["operations_connected"] is True
    assert connected["operations_task_created"] is True
    assert connected["opportunity_id"] == shared
    assert connected["is_synthetic"] is True
    assert connected["charge"] is False
    assert connected["live_email"] is False
    assert connected["delivery_status"]["accepted"] is True
    assert connected["delivery_status"]["handoff_final_stage"] == "handoff_complete"
    assert connected["delivery_status"]["closure_achieved"] is True
    assert connected["delivery_status"]["approvals"]["dual_approval_satisfied"] is True
    revenue = connected["revenue_reconciliation"]
    assert revenue["expected_charge_usd"] == 0
    assert revenue["actual_charge_usd"] == 0
    assert revenue["reconciled"] is True
    assert revenue["customer_charged"] is False

    task = (
        db.query(db_models.OperationsTask)
        .filter_by(organization_id=org, task_id=connected["task_id"])
        .one()
    )
    assert "[SYNTHETIC]" in task.title
    assert shared in task.description
    assert task.correlation_id == connected["correlation_id"]

    proposal = db.query(GaEngineProposal).filter_by(id="prop-ci-master-1").one()
    assert proposal.handoff_status == "operations_handoff_complete"
    db.refresh(prospect)
    assert prospect.status == "operations_fulfilled_synthetic"


def test_duplicate_work_revenue_blocks_ops_connect(db):
    org = "org-ci-dup"
    engine = _seed_engine(db, org)
    engine.run(org, now=DAY, records=None, replies=[], actor_user_id="owner-1")
    prospect = (
        db.query(GaEngineProspect)
        .filter_by(organization_id=org, company_name="Harbor Clinics")
        .one()
    )
    # Mark WR duplicate by using a directory-backed blocked company through real table.
    from sqlalchemy import text

    fp = prospect.fingerprint
    db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS nova_work_opportunities (
              opportunity_id VARCHAR(40) PRIMARY KEY,
              organization_id VARCHAR(36) NOT NULL,
              company_name VARCHAR(220) NOT NULL,
              opportunity_title VARCHAR(220) NOT NULL,
              source_url VARCHAR(800),
              fingerprint VARCHAR(80)
            )
            """
        )
    )
    db.execute(
        text(
            "INSERT INTO nova_work_opportunities "
            "(opportunity_id, organization_id, company_name, opportunity_title, source_url, fingerprint) "
            "VALUES ('NWO-CI-DUP', :org, :c, :t, :u, :f)"
        ),
        {
            "org": org,
            "c": prospect.company_name,
            "t": prospect.title,
            "u": prospect.source_url,
            "f": fp,
        },
    )
    db.commit()
    blocked = connect_owner_approved_fulfillment(
        db,
        organization_id=org,
        prospect_id=prospect.id,
        actor_user_id="owner-1",
        owner_approved=True,
    )
    assert blocked["status"] == "duplicate_work_revenue"
    assert blocked["duplicate_prevented"] is True
    assert blocked["operations_connected"] is False
    assert blocked["charge"] is False
