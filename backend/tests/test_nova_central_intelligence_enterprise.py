"""Enterprise acceptance suite for Central Intelligence #542 workstreams 1–10."""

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
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ.setdefault("TESTING", "true")

from app.auth import UserContext
from app.core.nova.central_intelligence.fulfillment import connect_owner_approved_fulfillment
from app.core.nova.central_intelligence.growth_readiness import growth_business_development_readiness
from app.core.nova.central_intelligence.health import verify_agent_health
from app.core.nova.central_intelligence.lifecycle import LIFECYCLE_STAGES, build_lifecycle
from app.core.nova.central_intelligence.product_registry import (
    product_connection_matrix,
    product_registry_snapshot,
    register_future_product,
)
from app.core.nova.central_intelligence.release import rehearse_activation
from app.core.nova.central_intelligence.router import require_ci_owner
from app.core.nova.central_intelligence.security import (
    authorize_mutation,
    find_valid_approval,
    grant_owner_approval,
    list_owner_approvals,
)
from app.core.nova.central_intelligence.service import CentralIntelligenceService
from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.engine_sources import PermittedResearch, ReplyMailbox
from app.core.nova.growth_agent.models import GaEngineProposal, GaEngineProspect
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService, _id
from app.db import models as db_models
from app.db.session import Base, get_db
from app.main import app
from tests.test_nova_growth_engine import Directory, _activate

DAY = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)
STATIC = Path(__file__).resolve().parents[1] / "static" / "nova-central-intelligence"
OWNER_ORG = "org-ci-enterprise"
OTHER_ORG = "org-ci-other"
OWNER = UserContext(user_id="owner-ci-ent", email="admin@amicor.local", role="admin", organization_id=OWNER_ORG)
OTHER = UserContext(user_id="owner-other", email="other@amicor.local", role="admin", organization_id=OTHER_ORG)
NON_OWNER = UserContext(user_id="dispatcher-1", email="dispatcher@amicor.local", role="dispatcher", organization_id=OWNER_ORG)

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


@pytest.fixture()
def client(db):
    def _override_db():
        yield db

    previous = dict(app.dependency_overrides)
    app.dependency_overrides.clear()
    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[require_ci_owner] = lambda: OWNER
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
            "url": "https://osp.admin.mn.gov/notice/harbor-clinics-ci-ent",
            "provider_id": "mn_osp",
            "candidate_required_location": "USA",
            "email": "ops@harborclinics.example",
            "job_type": "contract",
            "response_deadline": "2027-06-01",
        }
    ]


def _seed(db, org: str) -> GaEngineProspect:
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


def test_dashboard_has_all_fourteen_sections():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for section in (
        "overview", "master", "agents", "customers", "pipeline", "contracts",
        "operations", "finance", "products", "approvals", "security", "reports",
        "assistant", "settings",
    ):
        assert f'data-section="{section}"' in html
        assert f'data-section-panel="{section}"' in html
    css = (STATIC / "master.css").read_text(encoding="utf-8")
    assert "--bg: #0b0f14" in css
    assert "@media (max-width: 880px)" in css


def test_server_side_owner_auth_rejects_client_flag_and_cross_tenant(db):
    prospect = _seed(db, OWNER_ORG)
    with pytest.raises(HTTPException) as denied:
        authorize_mutation(
            db,
            user=OWNER,
            organization_id=OWNER_ORG,
            prospect_id=prospect.id,
            client_owner_approved=True,
        )
    assert denied.value.status_code == 403

    granted = grant_owner_approval(
        db,
        organization_id=OWNER_ORG,
        actor=OWNER,
        prospect_id=prospect.id,
    )
    assert granted["status"] == "granted"

    with pytest.raises(HTTPException) as cross:
        authorize_mutation(
            db,
            user=OTHER,
            organization_id=OWNER_ORG,
            prospect_id=prospect.id,
            client_owner_approved=True,
        )
    assert cross.value.status_code == 403

    with pytest.raises(HTTPException) as role:
        grant_owner_approval(
            db,
            organization_id=OWNER_ORG,
            actor=NON_OWNER,
            prospect_id=prospect.id,
        )
    assert role.value.status_code == 403


def test_emergency_pause_blocks_fulfillment_and_approvals(db):
    prospect = _seed(db, OWNER_ORG)
    GrowthEngine(db).set_pause(OWNER_ORG, paused=True, actor_user_id=OWNER.user_id)
    with pytest.raises(HTTPException) as paused:
        grant_owner_approval(
            db,
            organization_id=OWNER_ORG,
            actor=OWNER,
            prospect_id=prospect.id,
        )
    assert paused.value.status_code == 423
    result = connect_owner_approved_fulfillment(
        db,
        organization_id=OWNER_ORG,
        prospect_id=prospect.id,
        actor_user_id=OWNER.user_id,
        owner_approved=True,
        now=DAY,
    )
    assert result["status"] == "paused"
    GrowthEngine(db).set_pause(OWNER_ORG, paused=False, actor_user_id=OWNER.user_id)


def test_lifecycle_shared_ids_and_duplicate_ops_prevention(db):
    prospect = _seed(db, OWNER_ORG)
    life = build_lifecycle(db, OWNER_ORG)
    assert life["available"] is True
    assert set(LIFECYCLE_STAGES).issubset(set(life["stages"]))
    grant_owner_approval(db, organization_id=OWNER_ORG, actor=OWNER, prospect_id=prospect.id)
    svc = CentralIntelligenceService(db)
    first = svc.connect_fulfillment(
        OWNER_ORG,
        prospect_id=prospect.id,
        actor=OWNER,
        client_owner_approved=False,
    )
    assert first["status"] == "connected"
    assert first["charge"] is False
    # Second connect needs a fresh durable approval
    grant_owner_approval(db, organization_id=OWNER_ORG, actor=OWNER, prospect_id=prospect.id)
    second = svc.connect_fulfillment(
        OWNER_ORG,
        prospect_id=prospect.id,
        actor=OWNER,
        client_owner_approved=True,
    )
    assert second["status"] == "restart_recovered"
    assert second["duplicate_ops_prevented"] is True
    assert db.query(db_models.OperationsTask).filter_by(organization_id=OWNER_ORG).count() == 1


def test_workspace_sections_finance_registry_health_reports(db):
    _seed(db, OWNER_ORG)
    snap = CentralIntelligenceService(db).workspace_snapshot(OWNER_ORG, actor_user_id=OWNER.user_id)
    for key in (
        "executive_overview", "master_intelligence", "agent_activity",
        "customers_and_opportunities", "sales_pipeline", "contracts_and_proposals",
        "operations_and_deliveries", "financial_intelligence", "product_management",
        "approval_center", "security_and_emergency", "reports_and_analytics",
        "assistant", "system_settings", "growth_readiness",
    ):
        assert key in snap
    assert snap["financial_intelligence"]["lanes_separated"] is True
    assert snap["financial_intelligence"]["real"]["mutable"] is False
    assert snap["agent_activity"]["health"]["assumed_online"] is False
    assert "online" in snap["agent_activity"]["health"]["states"]
    registry = product_registry_snapshot(db=db)
    assert registry["count"] >= 25
    assert "nova_central_intelligence" in {p["id"] for p in registry["products"]}
    assert "amicor_delivery" in {p["id"] for p in registry["products"]}
    matrix = product_connection_matrix(db)
    assert any(row["id"] == "amicor_health" for row in matrix)
    future = register_future_product(
        {"id": "ci_future_widget", "name": "CI Future Widget", "family": "future", "path": "/nova/future-widget"},
        db=db,
        actor_user_id=OWNER.user_id,
    )
    assert future["persisted"] is True
    health = verify_agent_health(db, OWNER_ORG)
    assert health["assumed_online"] is False
    readiness = growth_business_development_readiness(db, OWNER_ORG)
    assert readiness["commercial_service_catalog"]["count"] >= 1
    assert readiness["schedules"]["daily_cap_max"] == 20
    assert readiness["live_email"] is False


def test_assistant_grounds_answers_and_marks_missing(db):
    _seed(db, OWNER_ORG)
    svc = CentralIntelligenceService(db)
    reply = svc.assistant_reply(OWNER_ORG, message="What is our financial performance?", actor_user_id=OWNER.user_id)
    assert reply["accurate_to_snapshot"] is True
    assert reply["paid_model"] is False
    assert "Real authorized revenue" in reply["answer"] or "authorized revenue" in reply["answer"].lower()
    actions = svc.assistant_reply(OWNER_ORG, message="What actions do you recommend?", actor_user_id=OWNER.user_id)
    assert actions["recommended_actions"]


def test_http_security_approvals_and_anonymous_denied(client, db):
    prospect = _seed(db, OWNER_ORG)
    page = client.get("/nova/central-intelligence")
    assert page.status_code == 200
    assert "Master Intelligence" in page.text
    assert "System settings" in page.text

    bare = TestClient(app)
    # Keep owner override on the fixture client; anonymous checks use a clean app path
    # by temporarily clearing overrides only around the bare request.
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
    assert body["security_and_emergency"]["client_approval_flag_trusted"] is False
    assert body["security_and_emergency"]["fixed_authorization_header_trusted"] is False

    blocked = client.post(
        "/api/nova/central-intelligence/fulfillment/connect",
        json={"prospect_id": prospect.id, "owner_approved": True},
    )
    assert blocked.status_code == 403

    approved = client.post(
        "/api/nova/central-intelligence/approvals",
        json={"prospect_id": prospect.id, "purpose": "synthetic_fulfillment"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "granted"
    assert approved.json()["prospect_id"] == prospect.id

    # Verify durable approval is visible on the same DB session before HTTP connect.
    db.expire_all()
    visible = list_owner_approvals(db, OWNER_ORG)
    assert any(item.get("prospect_id") == prospect.id and not item.get("consumed") for item in visible), visible
    assert find_valid_approval(
        db,
        organization_id=OWNER_ORG,
        prospect_id=prospect.id,
        actor_user_id=OWNER.user_id,
    )

    connected = client.post(
        "/api/nova/central-intelligence/fulfillment/connect",
        json={"prospect_id": prospect.id, "owner_approved": False},
    )
    assert connected.status_code == 200, connected.text
    assert connected.json()["status"] in {"connected", "restart_recovered"}
    assert connected.json()["charge"] is False

    assistant = client.post(
        "/api/nova/central-intelligence/assistant",
        json={"message": "Summarize agent health"},
    )
    assert assistant.status_code == 200
    assert assistant.json()["accurate_to_snapshot"] is True


def test_activation_package_lists_identity_and_no_migration():
    report = rehearse_activation({"NOVA_CENTRAL_INTELLIGENCE_ENABLED": "false", "NOVA_STRIPE_LIVE_ENABLED": "false"})
    assert report["ok"] is False
    assert report["identity"]["client_flag_trusted"] is False
    assert report["migration_plan"]["required"] is False
    assert any(
        "durable approvals" in item.lower() or "NOVA_CI_EXECUTIVE_OWNER_EMAILS" in item
        for item in report["exact_production_activation_requirements"]
    )
    assert report["identity"]["generic_admin_or_support_insufficient"] is True
    assert report["synthetic_fulfillment_must_stay_disabled_initially"] is True
