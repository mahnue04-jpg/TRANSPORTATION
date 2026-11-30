"""Release readiness for Central Intelligence Master Workspace (#542)."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED"] = "true"
os.environ["NOVA_CI_OWNER_HEADER_REQUIRED"] = "true"
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ.setdefault("TESTING", "true")

from app.auth import UserContext
from app.core.nova.central_intelligence.fulfillment import connect_owner_approved_fulfillment
from app.core.nova.central_intelligence.security import grant_owner_approval
from app.core.nova.central_intelligence.health import verify_agent_health
from app.core.nova.central_intelligence.product_registry import (
    list_products,
    product_registry_snapshot,
    register_future_product,
)
from app.core.nova.central_intelligence.release import rehearse_activation
from app.core.nova.central_intelligence.revenue import financial_intelligence
from app.core.nova.central_intelligence.router import require_ci_owner
from app.core.nova.central_intelligence.service import CentralIntelligenceService
from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.engine_sources import PermittedResearch, ReplyMailbox
from app.core.nova.growth_agent.models import GaCustomerSubscription, GaEngineProposal, GaEngineProspect
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService, _id
from app.db import models as db_models
from app.db.session import Base, get_db
from app.main import app
from tests.test_nova_growth_engine import Directory, _activate

OWNER_ORG = "org-ci-browser"
OWNER_USER = UserContext(
    user_id="owner-ci-1",
    email="admin@amicor.local",
    role="admin",
    organization_id=OWNER_ORG,
)

DAY = datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc)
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
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[require_ci_owner] = lambda: OWNER_USER
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(require_ci_owner, None)


def _jobs():
    return [
        {
            "title": "CRM support solicitation",
            "company_name": "Harbor Clinics",
            "description": (
                "Request for proposal for CRM support and customer-support operations "
                "including email drafts, reporting, and website updates across clinic sites."
            ),
            "url": "https://osp.admin.mn.gov/notice/harbor-clinics-ci-release",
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


def test_dashboard_desktop_and_mobile_design_contract():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "master.css").read_text(encoding="utf-8")
    assert "Nova Central Intelligence — Master Workspace" in html
    for label in (
        "Executive overview",
        "Master Intelligence",
        "Agent activity and controls",
        "Customers and opportunities",
        "Sales pipeline",
        "Contracts and proposals",
        "Operations and deliveries",
        "Financial intelligence",
        "Product management",
        "Approval center",
        "Security and emergency",
        "Reports and analytics",
        "Conversational Nova",
        "System settings",
    ):
        assert label in html
    assert "mobile-nav" in html
    assert "read-only" in html.lower() or "Read-only" in html
    assert "@media (max-width: 880px)" in css
    assert "grid-template-columns: 260px 1fr" in css
    assert "--bg: #0b0f14" in css


def test_product_registry_covers_existing_and_future_products():
    products = list_products()
    ids = {item["id"] for item in products}
    for required in {
        "nova_central_intelligence",
        "nova_growth",
        "nova_work_revenue",
        "nova_operations",
        "amicor_health",
        "amicor_delivery",
        "nova_freight",
        "nova_marketplace",
        "nova_accounting",
        "ask_nova",
        "nova_creative",
    }:
        assert required in ids
    future = register_future_product(
        {
            "id": "nova_future_demo_542",
            "name": "Future Demo Product",
            "family": "nova",
            "path": "/nova/future-demo",
        }
    )
    assert future["status"] == "future"
    snap = product_registry_snapshot()
    assert snap["future_supported"] is True
    assert any(item["id"] == "nova_future_demo_542" for item in snap["products"])


def test_verified_health_not_assumed_online(db):
    org = "org-ci-health"
    _seed(db, org)
    health = verify_agent_health(db, org)
    assert health["assumed_online"] is False
    growth = next(item for item in health["agents"] if item["id"] == "growth_engine")
    assert growth["verified"] is True
    assert growth["state"] == "online"
    assert growth.get("activity_level") in {"idle", "active", "ready"}
    assert set(health["states"]) >= {"online", "degraded", "offline", "disabled", "unverified"}


def test_real_and_synthetic_revenue_lanes_separated(db):
    org = "org-ci-rev"
    _seed(db, org)
    db.add(
        GaCustomerSubscription(
            id=_id(),
            organization_id=org,
            actor_user_id="owner-1",
            package="supervised_intake",
            product="nova_growth_supervised_intake",
            status="active",
            amount_cents=7900,
            currency="usd",
            pricing_status="proposed",
            stripe_called=False,
            charge=False,
            paid=False,
            livemode=False,
        )
    )
    db.commit()
    finance = financial_intelligence(db, org, proposals=[])
    assert finance["lanes_separated"] is True
    assert finance["synthetic"]["actual_charge_usd"] == 0
    assert finance["synthetic"]["customer_charged"] is False
    assert finance["real"]["growth_subscriptions"]["subscription_count"] == 1
    assert finance["real"]["authorized_total_usd"] == 0.0


def test_persistent_shared_ids_and_duplicate_ops_restart_recovery(db):
    org = "org-ci-persist"
    prospect = _seed(db, org)
    first = connect_owner_approved_fulfillment(
        db,
        organization_id=org,
        prospect_id=prospect.id,
        actor_user_id="owner-1",
        owner_approved=True,
        now=DAY,
    )
    assert first["status"] == "connected"
    task_id = first["task_id"]
    opportunity_id = first["opportunity_id"]
    # Simulate restart: second connect must recover, not create another Ops task.
    second = connect_owner_approved_fulfillment(
        db,
        organization_id=org,
        prospect_id=prospect.id,
        actor_user_id="owner-1",
        owner_approved=True,
        now=DAY,
    )
    assert second["status"] == "restart_recovered"
    assert second["duplicate_ops_prevented"] is True
    assert second["task_id"] == task_id
    assert second["opportunity_id"] == opportunity_id
    count = db.query(db_models.OperationsTask).filter_by(organization_id=org).count()
    assert count == 1
    db.refresh(prospect)
    assert prospect.fingerprint == opportunity_id


def test_browser_page_and_security_gates(client: TestClient, db):
    page = client.get("/nova/central-intelligence")
    assert page.status_code == 200
    assert "Master Workspace" in page.text
    assert "mobile-nav" in page.text

    # Unauthenticated gate (no owner override).
    app.dependency_overrides.pop(require_ci_owner, None)
    denied = client.get("/api/nova/central-intelligence/workspace")
    assert denied.status_code in {401, 403}
    app.dependency_overrides[require_ci_owner] = lambda: OWNER_USER

    _activate(db, OWNER_ORG)

    workspace = client.get("/api/nova/central-intelligence/workspace")
    assert workspace.status_code == 200, workspace.text
    body = workspace.json()
    assert body["dashboard_mode"] == "read_only"
    assert body["organization_id"] == OWNER_ORG
    assert body["financial_intelligence"]["lanes_separated"] is True
    assert body["agent_activity"]["health"]["assumed_online"] is False
    assert body["request_tenant"] == OWNER_ORG

    # Client owner_approved flag alone is not identity proof — durable approval required.
    missing_approval = client.post(
        "/api/nova/central-intelligence/fulfillment/connect",
        json={"prospect_id": "prospect-missing-1", "owner_approved": True},
    )
    assert missing_approval.status_code == 403

    granted = grant_owner_approval(
        db,
        organization_id=OWNER_ORG,
        actor=OWNER_USER,
        prospect_id="prospect-missing-1",
    )
    assert granted["status"] == "granted"
    with_approval = client.post(
        "/api/nova/central-intelligence/fulfillment/connect",
        json={"prospect_id": "prospect-missing-1", "owner_approved": False},
    )
    # Durable approval accepted; missing prospect fails closed without creating Ops work.
    assert with_approval.status_code == 200
    assert with_approval.json()["status"] == "prospect_missing"
    assert db.query(db_models.OperationsTask).filter_by(organization_id=OWNER_ORG).count() == 0

    assistant = client.post(
        "/api/nova/central-intelligence/assistant",
        json={"message": "What agents are verified online?"},
    )
    assert assistant.status_code == 200
    payload = assistant.json()
    assert payload["accurate_to_snapshot"] is True
    assert "verified" in payload["answer"].lower() or "online" in payload["answer"].lower()
    assert payload["sources"]


def test_anonymous_ci_api_denied_without_override():
    """Security regression: real auth dependency rejects anonymous workspace reads."""
    bare = TestClient(app)
    denied = bare.get("/api/nova/central-intelligence/workspace")
    assert denied.status_code in {401, 403}


def test_assistant_reports_workspace_facts(db):
    org = "org-ci-assistant"
    _seed(db, org)
    svc = CentralIntelligenceService(db)
    snap = svc.workspace_snapshot(org, actor_user_id="owner-1")
    reply = svc.assistant_reply(org, message="How many products are registered?", actor_user_id="owner-1")
    assert str(snap["product_management"]["registry"]["count"]) in reply["answer"]
    money = svc.assistant_reply(org, message="What is the real revenue summary?", actor_user_id="owner-1")
    assert "authorized" in money["answer"].lower() and "revenue" in money["answer"].lower()
    assert money["accurate_to_snapshot"] is True


def test_activation_rehearsal_lists_exact_requirements():
    report = rehearse_activation(
        {
            "NOVA_CENTRAL_INTELLIGENCE_ENABLED": "false",
            "NOVA_STRIPE_LIVE_ENABLED": "false",
        }
    )
    assert report["ok"] is False
    assert "NOVA_CENTRAL_INTELLIGENCE_ENABLED" in report["missing_true"]
    assert any("manual deploy" in item for item in report["exact_production_activation_requirements"])
    assert report["enterprise_issue_593"] == "deferred"
    assert report["charge"] is False
