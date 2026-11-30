"""Final acceptance and controlled-release suite for Central Intelligence #542."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ.setdefault("TESTING", "true")

from app.auth import UserContext
from app.core.nova.central_intelligence.fulfillment import connect_owner_approved_fulfillment
from app.core.nova.central_intelligence.growth_readiness import growth_business_development_readiness
from app.core.nova.central_intelligence.product_registry import (
    product_connection_matrix,
    product_registry_snapshot,
    register_future_product,
)
from app.core.nova.central_intelligence.release import rehearse_activation
from app.core.nova.central_intelligence.router import require_ci_owner
from app.core.nova.central_intelligence.security import (
    assert_executive_owner,
    authorize_mutation,
    claim_ops_fulfillment_lock,
    consume_approval_atomic,
    find_valid_approval,
    grant_owner_approval,
)
from app.core.nova.central_intelligence.service import CentralIntelligenceService
from app.core.nova.growth_agent.authorized_mail import mailbox_readiness
from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.engine_sources import PermittedResearch, ReplyMailbox
from app.core.nova.growth_agent.models import GaEngineProposal, GaEngineProspect
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService, _id
from app.db import models as db_models
from app.db.session import Base, get_db
from app.main import app
from tests.test_nova_growth_engine import Directory, _activate

DAY = datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc)
STATIC = Path(__file__).resolve().parents[1] / "static" / "nova-central-intelligence"
ORG = "org-ci-final"
EXEC = UserContext(
    user_id="exec-owner-1",
    email="admin@amicor.local",
    role="admin",
    organization_id=ORG,
)
GENERIC_ADMIN = UserContext(
    user_id="generic-admin-1",
    email="generic.admin@example.invalid",
    role="admin",
    organization_id=ORG,
)
SUPPORT = UserContext(
    user_id="support-1",
    email="support@example.invalid",
    role="super_admin_support",
    organization_id=ORG,
)
OTHER = UserContext(
    user_id="other-1",
    email="admin@amicor.local",
    role="admin",
    organization_id="org-other-final",
)

OPS_MODEL_TABLES = [
    db_models.OperationsTask.__table__,
    db_models.OperationsAssignmentEvent.__table__,
    db_models.OperationsAcknowledgementEvent.__table__,
    db_models.OperationsHandoffEvent.__table__,
    db_models.OperationsNotificationEvent.__table__,
    db_models.OperationsResolutionEvent.__table__,
    db_models.OperationsClosureApprovalEvent.__table__,
]

DASHBOARD_SECTIONS = (
    "overview", "master", "agents", "customers", "pipeline", "contracts",
    "operations", "finance", "products", "approvals", "security", "reports",
    "assistant", "settings",
)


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


@pytest.fixture()
def client(db):
    def _override_db():
        yield db

    previous = dict(app.dependency_overrides)
    app.dependency_overrides.clear()
    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[require_ci_owner] = lambda: EXEC
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def _jobs():
    return [
        {
            "title": "CRM support solicitation",
            "company_name": "Harbor Clinics",
            "description": (
                "Request for proposal for CRM support and customer-support operations "
                "including email drafts, reporting, and website updates across clinic sites."
            ),
            "url": "https://osp.admin.mn.gov/notice/harbor-clinics-ci-final",
            "provider_id": "mn_osp",
            "candidate_required_location": "USA",
            "email": "ops@harborclinics.example",
            "job_type": "contract",
            "response_deadline": "2027-06-01",
        }
    ]


def _seed(db, org: str = ORG) -> GaEngineProspect:
    _activate(db, org)
    engine = GrowthEngine(
        db,
        Directory(),
        source=PermittedResearch(fetch=lambda q, limit: list(_jobs())),
        mailbox=ReplyMailbox(),
    )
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
    engine.run(org, now=DAY, records=None, replies=[], actor_user_id="owner-1")
    prospect = db.query(GaEngineProspect).filter_by(organization_id=org, company_name="Harbor Clinics").one()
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
            id=_id(),
            organization_id=org,
            prospect_id=prospect.id,
            summary="Synthetic draft",
            status="owner_approval_required",
            price_approved=False,
            charge=False,
        )
    )
    db.commit()
    return prospect


# ── Phase 1 ──────────────────────────────────────────────────────────────────


def test_persistent_executive_owner_not_generic_admin_or_support():
    assert assert_executive_owner(EXEC).email == "admin@amicor.local"
    with pytest.raises(HTTPException) as generic:
        assert_executive_owner(GENERIC_ADMIN)
    assert generic.value.status_code == 403
    with pytest.raises(HTTPException) as support:
        assert_executive_owner(SUPPORT)
    assert support.value.status_code == 403


def test_approval_atomic_purpose_bound_replay_and_concurrency(db):
    prospect = _seed(db)
    granted = grant_owner_approval(
        db,
        organization_id=ORG,
        actor=EXEC,
        prospect_id=prospect.id,
        purpose="synthetic_fulfillment",
    )
    approval = find_valid_approval(
        db,
        organization_id=ORG,
        prospect_id=prospect.id,
        actor_user_id=EXEC.user_id,
        purpose="synthetic_fulfillment",
    )
    assert approval is not None
    # Wrong purpose is rejected by authorize path.
    with pytest.raises(HTTPException):
        authorize_mutation(
            db,
            user=EXEC,
            organization_id=ORG,
            prospect_id=prospect.id,
            purpose="live_customer_charge",
        )
    first = consume_approval_atomic(
        db,
        organization_id=ORG,
        approval=granted,
        actor_user_id=EXEC.user_id,
        purpose="synthetic_fulfillment",
    )
    assert first["atomic"] is True
    with pytest.raises(HTTPException) as replay:
        consume_approval_atomic(
            db,
            organization_id=ORG,
            approval=granted,
            actor_user_id=EXEC.user_id,
            purpose="synthetic_fulfillment",
        )
    assert replay.value.status_code == 409


def test_emergency_controls_fail_closed_without_security_storage(db):
    prospect = _seed(db)
    # Drop audit visibility by using a fresh engine without growth tables for pause storage check.
    bare = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    empty = sessionmaker(bind=bare)()
    with pytest.raises(HTTPException) as missing:
        grant_owner_approval(
            empty,
            organization_id=ORG,
            actor=EXEC,
            prospect_id=prospect.id,
        )
    assert missing.value.status_code == 503
    empty.close()


def test_cross_tenant_and_simultaneous_ops_duplicate_prevention(db):
    prospect = _seed(db)
    with pytest.raises(HTTPException) as cross:
        grant_owner_approval(
            db,
            organization_id=ORG,
            actor=OTHER,
            prospect_id=prospect.id,
        )
    assert cross.value.status_code == 403

    grant_owner_approval(db, organization_id=ORG, actor=EXEC, prospect_id=prospect.id)
    first = CentralIntelligenceService(db).connect_fulfillment(
        ORG,
        prospect_id=prospect.id,
        actor=EXEC,
    )
    assert first["status"] == "connected"
    assert first["deliverable_evidence"]["artifact_type"] == "synthetic_ops_closure_packet"
    assert first["deliverable_evidence"]["quality_review"]["dual_approval_satisfied"] is True
    assert first["deliverable_evidence"]["customer_delivery"]["actual_customer_delivery"] is False

    lock = claim_ops_fulfillment_lock(
        db,
        organization_id=ORG,
        opportunity_id=first["opportunity_id"],
        prospect_id=prospect.id,
    )
    assert lock["acquired"] is False

    grant_owner_approval(db, organization_id=ORG, actor=EXEC, prospect_id=prospect.id)
    second = CentralIntelligenceService(db).connect_fulfillment(
        ORG,
        prospect_id=prospect.id,
        actor=EXEC,
    )
    assert second["status"] == "restart_recovered"
    assert second["duplicate_ops_prevented"] is True
    assert db.query(db_models.OperationsTask).filter_by(organization_id=ORG).count() == 1


# ── Phase 2 ──────────────────────────────────────────────────────────────────


def test_dashboard_fourteen_sections_desktop_mobile_contract():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "master.css").read_text(encoding="utf-8")
    for section in DASHBOARD_SECTIONS:
        assert f'data-section="{section}"' in html
        assert f'data-section-panel="{section}"' in html
    assert "mobile-nav" in html
    assert "@media (max-width: 880px)" in css
    assert "--bg: #0b0f14" in css
    assert "grid-template-columns: 260px 1fr" in css


def test_workspace_real_records_registry_health_assistant(db, client):
    prospect = _seed(db)
    future = register_future_product(
        {
            "id": "ci_final_future_surface",
            "name": "CI Final Future Surface",
            "family": "future",
            "path": "/nova/ci-final-future",
        },
        db=db,
        actor_user_id=EXEC.user_id,
    )
    assert future["persisted"] is True

    snap = CentralIntelligenceService(db).workspace_snapshot(ORG, actor_user_id=EXEC.user_id)
    for key in (
        "executive_overview", "master_intelligence", "agent_activity",
        "customers_and_opportunities", "sales_pipeline", "contracts_and_proposals",
        "operations_and_deliveries", "financial_intelligence", "product_management",
        "approval_center", "security_and_emergency", "reports_and_analytics",
        "assistant", "system_settings",
    ):
        assert key in snap

    assert snap["security_and_emergency"]["identity_proof"].startswith("persistent_executive_owner")
    assert snap["financial_intelligence"]["lanes_separated"] is True
    assert snap["financial_intelligence"]["period_summaries"]["available"] is False
    assert any(p["id"] == prospect.id for p in snap["customers_and_opportunities"])

    registry = product_registry_snapshot(db=db)
    assert registry["count"] >= 25
    assert any(p["id"] == "ci_final_future_surface" for p in registry["products"])
    matrix = product_connection_matrix(db)
    assert any(row["connection"] in {"future", "preview", "development", "frozen"} for row in matrix)
    incomplete = [row for row in matrix if not row.get("operational_claim")]
    assert incomplete, "expected incomplete product connections to be identified"

    health = snap["agent_activity"]["health"]
    assert health["assumed_online"] is False
    assert set(health["states"]) >= {"online", "degraded", "offline", "disabled", "unverified"}

    reply = CentralIntelligenceService(db).assistant_reply(
        ORG,
        message="What is our financial performance and product readiness?",
        actor_user_id=EXEC.user_id,
    )
    assert reply["accurate_to_snapshot"] is True
    assert "missing_information" in reply
    assert "period_revenue_rollups" in reply["missing_information"] or "unavailable" in reply["answer"].lower()

    page = client.get("/nova/central-intelligence")
    assert page.status_code == 200
    for label in (
        "Executive overview", "Master Intelligence", "Sales pipeline",
        "System settings", "Reports and analytics",
    ):
        assert label in page.text


# ── Phase 3 ──────────────────────────────────────────────────────────────────


def test_synthetic_journey_with_actual_deliverable_evidence(db):
    prospect = _seed(db)
    assert prospect.is_synthetic is True
    life_before = CentralIntelligenceService(db).workspace_snapshot(ORG, actor_user_id=EXEC.user_id)
    assert life_before["opportunity_lifecycle"]["available"] is True

    grant_owner_approval(
        db,
        organization_id=ORG,
        actor=EXEC,
        prospect_id=prospect.id,
        purpose="synthetic_fulfillment",
    )
    result = CentralIntelligenceService(db).connect_fulfillment(
        ORG,
        prospect_id=prospect.id,
        actor=EXEC,
        client_owner_approved=True,  # ignored as identity proof
    )
    assert result["status"] == "connected"
    evidence = result["deliverable_evidence"]
    assert evidence["artifact_type"] == "synthetic_ops_closure_packet"
    assert evidence["task_id"] == result["task_id"]
    assert evidence["test_deliverable"]["description_contains_shared_id"] is True
    assert evidence["quality_review"]["dual_approval_satisfied"] is True
    assert evidence["customer_delivery"]["actual_customer_delivery"] is False
    assert evidence["customer_delivery"]["external_communications"] is False
    assert result["revenue_reconciliation"]["customer_charged"] is False
    assert result["charge"] is False
    assert result["live_email"] is False

    # Duplicate Growth/WR prevention: second connect recovers, no second Ops task.
    grant_owner_approval(db, organization_id=ORG, actor=EXEC, prospect_id=prospect.id)
    recovered = CentralIntelligenceService(db).connect_fulfillment(
        ORG,
        prospect_id=prospect.id,
        actor=EXEC,
    )
    assert recovered["duplicate_ops_prevented"] is True
    assert db.query(db_models.OperationsTask).filter_by(organization_id=ORG).count() == 1

    mailbox = mailbox_readiness(probe=False)
    assert mailbox.get("live_email") in {False, None} or mailbox.get("authorized_send") is False
    readiness = growth_business_development_readiness(db, ORG)
    assert readiness["live_email"] is False
    assert readiness["mailbox"]["external_send_enabled"] is False


# ── Phase 4 ──────────────────────────────────────────────────────────────────


def test_controlled_release_keeps_synthetic_disabled_and_no_migration():
    report = rehearse_activation(
        {
            "NOVA_CENTRAL_INTELLIGENCE_ENABLED": "false",
            "NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED": "false",
            "NOVA_STRIPE_LIVE_ENABLED": "false",
        }
    )
    assert report["release_mode"] == "controlled_private_read_only"
    assert report["synthetic_fulfillment_must_stay_disabled_initially"] is True
    assert report["migration_plan"]["repeat_growth_migration"] is False
    assert report["identity"]["generic_admin_or_support_insufficient"] is True
    assert any("NOVA_CI_EXECUTIVE_OWNER_EMAILS" in item for item in report["exact_production_activation_requirements"])
    assert any("SYNTHETIC_FULFILLMENT_ENABLED unset/false" in item for item in report["exact_production_activation_requirements"])


def test_anonymous_and_restart_auth_gates(client, db):
    _seed(db)
    bare = TestClient(app)
    saved = dict(app.dependency_overrides)
    app.dependency_overrides.pop(require_ci_owner, None)
    denied = bare.get("/api/nova/central-intelligence/workspace")
    assert denied.status_code in {401, 403}
    app.dependency_overrides.clear()
    app.dependency_overrides.update(saved)

    workspace = client.get("/api/nova/central-intelligence/workspace")
    assert workspace.status_code == 200
    body = workspace.json()
    assert body["dashboard_mode"] == "read_only"
    assert body["security_and_emergency"]["fail_closed_when_security_storage_unavailable"] is True
