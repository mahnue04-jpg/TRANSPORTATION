"""Evidence-based product intelligence — no hardcoded commercial allowlist."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_CI_OWNER_HEADER_REQUIRED"] = "true"
os.environ.setdefault("TESTING", "true")

from app.auth import UserContext
from app.core.nova.central_intelligence.product_intelligence import (
    MRR_TARGET_USD,
    commercial_capability_assessment,
    executive_commercial_dashboard,
    product_management_intelligence,
)
from app.core.nova.central_intelligence.product_registry import list_products, product_registry_snapshot
from app.core.nova.central_intelligence.router import require_ci_owner
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.db.session import get_db
from app.main import app

OWNER_ORG = "org-prod-intel"
OWNER_USER = UserContext(
    user_id="owner-prod-1",
    email="admin@amicor.local",
    role="admin",
    organization_id=OWNER_ORG,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    ensure_growth_agent_schema(bind=engine)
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


def test_registry_has_exactly_29_catalog_products():
    products = list_products(include_future=False)
    assert len(products) == 29
    ids = {p["id"] for p in products}
    for required in {
        "nova_central_intelligence",
        "nova_operations",
        "nova_growth",
        "nova_work_revenue",
        "nova_creative",
        "ask_nova",
        "nova_today",
        "amicor_health",
        "amicor_delivery",
    }:
        assert required in ids


def test_no_hardcoded_three_product_commercial_allowlist():
    products = {p["id"]: p for p in list_products(include_future=False)}
    # Operations must not be forced inactive solely by exclusion from an allowlist
    # when it is connected/commercial — classification is evidence-based.
    ops = products["nova_operations"]
    assert ops["connection"] == "connected"
    assert "commercial_operation_class" in ops
    assert ops["commercial_operation_class"] != "hardcoded_allowlist"
    # Health/Delivery remain protected and never active commercial from CI.
    assert products["amicor_health"]["active_commercial_operation"] is False
    assert products["amicor_delivery"]["active_commercial_operation"] is False
    # Preview/future never active.
    assert products["nova_master_demo"]["active_commercial_operation"] is False
    assert products["lifesaver_ai_care_cloud"]["active_commercial_operation"] is False


def test_executive_dashboard_and_mrr_target_not_earned_revenue(db):
    dash = executive_commercial_dashboard(db=db, organization_id=OWNER_ORG, authorized_revenue_usd=0)
    assert dash["total_registered_products"] >= 29
    assert dash["protected_production_products"] >= 2
    progress = dash["mrr_target_progress"]
    assert progress["target_monthly_recurring_usd"] == MRR_TARGET_USD
    assert "business objective" in (progress.get("note") or "").lower()
    assert progress["authorized_recurring_or_verified_revenue_usd"] == 0
    # Individual product audits include required fields.
    sample = dash["products"][0]
    for key in (
        "development_status",
        "functional_health",
        "customer_accessibility",
        "central_intelligence_integration",
        "commercial_availability",
        "payment_and_fulfillment_readiness",
        "outstanding_blockers",
        "last_verification_timestamp",
        "evidence_references",
        "recommended_next_action",
        "working_product_access_link",
    ):
        assert key in sample


def test_commercial_capability_assessment_covers_four_agents(db):
    assessment = commercial_capability_assessment(db=db, organization_id=OWNER_ORG)
    for key in ("nova_growth", "nova_operations", "nova_work_revenue", "nova_central_intelligence"):
        assert key in assessment["products"]
        row = assessment["products"][key]
        assert row["reuse_existing_software"] is True
        assert isinstance(row["existing_capabilities"], list)
        assert isinstance(row["missing_or_unverified_functions"], list)


def test_workspace_exposes_product_intelligence(client: TestClient):
    res = client.get("/api/nova/central-intelligence/workspace")
    assert res.status_code == 200, res.text
    body = res.json()
    registry = ((body.get("product_management") or {}).get("registry") or {})
    assert registry.get("count") >= 29
    assert registry.get("hardcoded_commercial_allowlist_removed") is True
    intel = registry.get("intelligence") or {}
    assert "executive_commercial_dashboard" in intel
    assert "commercial_capability_assessment" in intel
    overview = body.get("executive_overview") or {}
    assert "mrr_target_progress" in overview or "commercial_dashboard" in overview
    # No secret-like fields
    assert "ya29." not in res.text


def test_ops_payment_fulfillment_not_not_applicable(db):
    intel = product_management_intelligence(db=db, organization_id=OWNER_ORG)
    dash = intel["executive_commercial_dashboard"]
    assert dash.get("safe_functional_probes_executed") is True
    assert "distinction" in dash
    ops = next(p for p in dash["products"] if p["id"] == "nova_operations")
    payment = ops["payment_and_fulfillment_readiness"]
    assert payment["status"] == "supervised_fulfillment_gated"
    assert payment["status"] != "not_applicable"
    assert payment.get("live_charges") is False
    assert ops["last_verification_timestamp"]
    assert "product_probes" in str(ops.get("evidence_references") or [])
    # Future/preview/protected classifications preserved.
    future = next(p for p in dash["products"] if p["id"] == "lifesaver_ai_care_cloud")
    assert (future.get("functional_health") or {}).get("status") == "not_built"
    protected = next(p for p in dash["products"] if p["id"] == "amicor_health")
    assert (protected.get("functional_health") or {}).get("status") == "protected_production"
    preview = next(p for p in dash["products"] if p["id"] == "nova_master_demo")
    assert preview.get("connection") == "preview"
    assert preview.get("active_commercial_operation") is False


def test_product_health_tick_uses_existing_schedule(db):
    from app.core.nova.central_intelligence.background_ops import (
        product_health_window_key,
        run_product_health_tick,
    )
    from app.core.nova.growth_agent.models import GaEngineSettings
    from uuid import uuid4

    db.add(
        GaEngineSettings(
            id=str(uuid4()),
            organization_id=OWNER_ORG,
            emergency_paused=False,
        )
    )
    db.commit()
    first = run_product_health_tick(db, OWNER_ORG, actor_user_id="test")
    assert first["status"] == "completed"
    assert first["window_key"] == product_health_window_key()
    assert first.get("mutating_actions") is False
    assert first.get("charge") is False
    assert first.get("probed_count", 0) >= 29
    replay = run_product_health_tick(db, OWNER_ORG, actor_user_id="test")
    assert replay["status"] == "replay"
    assert replay.get("duplicate") is True
