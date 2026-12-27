"""Phase 2 commercial pipeline, duplicates, quotes, fulfillment, and monitoring."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.nova.commercial_products import commercial_products_report
from app.core.nova.commercial_revenue.agents import SEVEN_AGENTS, agent_board
from app.core.nova.commercial_revenue.catalog import checkout_readiness, customer_offers
from app.core.nova.commercial_revenue.coordinator import snapshot
from app.core.nova.commercial_revenue.government_monitor import probe_permitted_monitoring
from app.core.nova.commercial_revenue.pipeline import (
    PipelineError,
    advance_opportunity,
    create_opportunity,
    list_pipeline,
    run_simulated_pipeline,
    schedule_follow_up,
)
from app.core.nova.commercial_revenue.reporting import build_enterprise_strip
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.payments import reset_fake_client, set_stripe_client_override
from app.core.nova.moneymaker.reporting import clear_ops_reports_for_tests
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.db.session import Base


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_MONEYMAKER_OPS_REPORT_PATH", str(tmp_path / "mm_ops.json"))
    monkeypatch.setenv("NOVA_MONEYMAKER_SIM_STORE_PATH", str(tmp_path / "mm_sim.json"))
    monkeypatch.setenv("TESTING", "true")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("NOVA_GROWTH_STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_STRIPE_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_AUTHORIZED", raising=False)
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED", raising=False)
    monkeypatch.delenv("SAM_GOV_API_KEY", raising=False)
    clear_ops_reports_for_tests()
    set_stripe_client_override(reset_fake_client())
    engine = create_engine(f"sqlite:///{tmp_path / 'commercial_phase2.db'}")
    Base.metadata.create_all(bind=engine)
    ensure_nova_moneymaker_schema(engine)
    ensure_nova_commercial_revenue_schema(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        set_stripe_client_override(None)
        clear_ops_reports_for_tests()


def test_catalog_prices_and_checkout_stay_off_live():
    offers = {row["offer_id"]: row for row in customer_offers()}
    assert offers["moneymaker_website_inspection"]["price_cents"] == 2900
    assert offers["growth_website_audit_49"]["price_cents"] == 4900
    assert offers["growth_monthly_marketing_99"]["price_cents"] == 9900
    assert offers["creative_studio_commercial_49"]["price_cents"] == 4900
    assert all(row["live_checkout_authorized"] is False for row in offers.values())
    ready = checkout_readiness()
    assert ready["live_charges_placed"] is False
    assert ready["delivery_frozen"] is True
    assert ready["moneymaker"]["live_charges_enabled"] is False


def test_seven_agent_board_reports_receptionist_honestly():
    board = agent_board("org-agents")
    assert board["agent_count"] == 7
    assert [row["agent_id"] for row in board["agents"]] == list(SEVEN_AGENTS)
    assert board["creative_studio_coordinated"] is True
    receptionist = next(row for row in board["agents"] if row["agent_id"] == "receptionist")
    assert receptionist["automatic_outreach_authorized"] is False
    assert receptionist["live_telephony"] is False
    if not receptionist["present"]:
        assert receptionist["coordination"] == "absent_on_this_branch_owner_follow_up_task_only"
    communications = next(row for row in board["agents"] if row["agent_id"] == "communications")
    assert communications["frozen"] is True
    casting = next(row for row in board["agents"] if row["agent_id"] == "casting")
    assert casting["nested_under"] == "creative_studio"
    growth = next(row for row in board["agents"] if row["agent_id"] == "growth")
    operations = next(row for row in board["agents"] if row["agent_id"] == "operations")
    assert growth["connected"] is False
    assert operations["connected"] is False
    assert growth["runtime_evidence"] == "absent"
    assert operations["runtime_evidence"] == "absent"
    assert receptionist["present"] is True
    assert receptionist["connected"] is True
    assert receptionist["live_telephony"] is False


def test_agent_connectivity_requires_runtime_ops_evidence():
    from app.core.nova.growth_enterprise_ops_report import store_ops_report as store_growth_ops
    from app.core.nova.moneymaker.reporting import store_ops_report as store_mm_ops

    org = "org-runtime-agents"
    store_growth_ops(org, {"status": "ok"})
    store_mm_ops(org, {"status": "reporting"})
    board = agent_board(org)
    growth = next(row for row in board["agents"] if row["agent_id"] == "growth")
    operations = next(row for row in board["agents"] if row["agent_id"] == "operations")
    creative = next(row for row in board["agents"] if row["agent_id"] == "creative_studio")
    assert growth["connected"] is True
    assert growth["runtime_evidence"] == "growth_ops_report"
    assert operations["connected"] is True
    assert operations["runtime_evidence"] == "moneymaker_ops_report"
    assert creative["present"] is True
    assert creative["connected"] is True
    assert creative["runtime_evidence"] == "creative_duration_bands"


def test_duplicate_opportunity_is_not_created_twice(db):
    org = "org-dup"
    first = create_opportunity(
        db,
        org,
        company_name="Fictional Northline Services",
        offer_id="moneymaker_website_inspection",
        need_summary="Website inspection",
        buyer_name="Jordan Hale",
    )
    second = create_opportunity(
        db,
        org,
        company_name="fictional northline services",
        offer_id="moneymaker_website_inspection",
        need_summary="Second intake",
    )
    assert first["created"] is True
    assert second["duplicate"] is True
    assert second["id"] == first["id"]
    assert list_pipeline(db, org)["stage_counts"]["discovery"] == 1
    assert list_pipeline(db, "other-org")["opportunities"] == []


def test_simulated_pipeline_reaches_fulfillment_and_blocks_reference(db):
    org = "org-pipeline"
    result = run_simulated_pipeline(db, org)
    assert result["status"] == "completed"
    assert result["stage"] == "fulfillment"
    assert result["payment_lane"] == "SIMULATED"
    assert result["live_charge"] is False
    assert result["automatic_outreach"] is False
    assert result["approved_reference"] is False
    assert result["approved_reference_blocked"] is True
    assert result["duplicate_prevented"] is True
    assert result["actual_revenue_cents"] == 0
    listed = list_pipeline(db, org)
    assert listed["quote_count"] == 1
    assert listed["fulfillment_count"] == 1
    assert listed["open_follow_ups"] == 1
    assert listed["opportunities"][0]["amount_cents"] == 2900
    assert listed["opportunities"][0]["consent_kind"] == "simulated"
    assert listed["opportunities"][0]["genuine_customer_record"] is False
    replay = run_simulated_pipeline(db, org)
    assert replay["duplicate_replay"] is True
    assert replay["opportunity_id"] == result["opportunity_id"]


def test_live_payment_and_missing_consent_are_refused(db):
    org = "org-gates"
    created = create_opportunity(
        db,
        org,
        company_name="Fictional Consent Co",
        offer_id="creative_studio_commercial_49",
        need_summary="Needs a short commercial",
    )
    advance_opportunity(db, org, created["id"])
    proposal = advance_opportunity(db, org, created["id"])
    assert proposal["stage"] == "proposal"
    assert proposal["quote"]["amount_cents"] == 4900
    assert proposal["quote"]["live_charge"] is False
    with pytest.raises(PipelineError) as consent:
        advance_opportunity(db, org, created["id"], inbound_consent=False)
    assert consent.value.code == "inbound_consent_required"
    accepted = advance_opportunity(db, org, created["id"], inbound_consent=True)
    assert accepted["stage"] == "customer_acceptance"
    assert accepted["follow_up"]["sent"] is False
    assert accepted["handoff"]["to_agent"] == "receptionist"
    assert accepted["handoff"]["status"] == "owner_task"
    with pytest.raises(PipelineError) as live:
        advance_opportunity(db, org, created["id"], inbound_consent=True, payment_lane="LIVE")
    assert live.value.code == "live_payment_blocked"
    paid = advance_opportunity(db, org, created["id"], payment_lane="TEST")
    assert paid["payment_lane"] == "TEST"
    fulfilled = advance_opportunity(db, org, created["id"])
    assert fulfilled["stage"] == "fulfillment"
    assert fulfilled["fulfillment"]["assigned_agent"] == "creative_studio"
    assert fulfilled["fulfillment"]["live_delivery"] is False


def test_follow_up_never_marks_sent(db):
    org = "org-follow"
    created = create_opportunity(
        db,
        org,
        company_name="Fictional Follow Co",
        offer_id="growth_website_audit_49",
        need_summary="Audit request",
    )
    first = schedule_follow_up(db, org, created["id"], note="Owner calls only after inbound request")
    second = schedule_follow_up(db, org, created["id"], note="Duplicate follow-up")
    assert first["sent"] is False
    assert second["duplicate"] is True
    assert second["id"] == first["id"]
    assert second["sent"] is False


def test_government_probe_uses_public_minnesota_and_skips_sam_without_key(monkeypatch: pytest.MonkeyPatch):
    class FakeMinnesota:
        def _load(self):
            return [{"title": "Public facilities solicitation"}]

    monkeypatch.setattr(
        "app.core.nova.v3.multi_source_discovery.MinnesotaOspLiveProvider",
        FakeMinnesota,
    )
    probe = probe_permitted_monitoring(fetch_sam_if_configured=True)
    assert probe["paid_api_calls"] is False
    assert probe["live_submission"] is False
    assert probe["minnesota_probe"]["ok"] is True
    assert probe["minnesota_probe"]["listing_count"] == 1
    assert probe["minnesota_probe"]["requires_fee"] is False
    assert probe["sam_probe"]["key_value_returned"] is False
    assert probe["sam_probe"]["attempted"] is False
    assert probe["sam_probe"]["skipped"] == "api_key_missing"
    blob = str(probe)
    assert "SAM_GOV_API_KEY=" not in blob


def test_both_dashboard_snapshots_include_commercial_pipeline(db):
    org = "org-dash"
    run_simulated_pipeline(db, org)
    strip = build_enterprise_strip(db, org)
    assert strip["sales_opportunity_count"] == 1
    assert strip["quote_count"] == 1
    assert strip["fulfillment_count"] == 1
    assert strip["seven_agent_present_count"] >= 5
    assert strip["creative_studio_coordinated"] is True
    assert strip["actual_revenue_cents"] == 0
    central = commercial_products_report(db, org)
    block = central["products"]["commercial_revenue"]
    assert block["connected"] is True
    assert block["sales_opportunity_count"] == 1
    assert block["stripe_live_authorized"] is False
    assert central["live_payments"] is False
    snap = snapshot(db, org)
    assert snap["sales_pipeline"]["fulfillment_count"] == 1
    assert snap["checkout_readiness"]["live_charges_placed"] is False


def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_V3_OWNER_EMAILS", "owner@amicor.test")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("SAM_GOV_API_KEY", raising=False)
    set_stripe_client_override(reset_fake_client())

    from app.auth import UserContext, get_current_user_context
    from app.core.nova.commercial_revenue.router import router
    from app.core.nova.router import require_nova_access
    from app.db.session import get_db

    engine = create_engine(f"sqlite:///{tmp_path / 'commercial_phase2_http.db'}")
    Base.metadata.create_all(bind=engine)
    ensure_nova_moneymaker_schema(engine)
    ensure_nova_commercial_revenue_schema(engine)
    Session = sessionmaker(bind=engine)

    def _db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_nova_access] = lambda: None
    app.dependency_overrides[get_current_user_context] = lambda: UserContext(
        user_id="owner-1",
        email="owner@amicor.test",
        role="admin",
        organization_id="org-phase2-http",
    )
    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def test_http_pipeline_and_probe_stay_owner_gated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    client = _client(tmp_path, monkeypatch)

    class FakeMinnesota:
        def _load(self):
            return [{"title": "Owner probe listing"}]

    monkeypatch.setattr(
        "app.core.nova.v3.multi_source_discovery.MinnesotaOspLiveProvider",
        FakeMinnesota,
    )
    created = client.post(
        "/api/nova/commercial-revenue/pipeline/opportunities",
        json={
            "company_name": "Fictional HTTP Buyer",
            "offer_id": "moneymaker_website_inspection",
            "need_summary": "Inspection",
            "buyer_name": "Alex Rivera",
        },
    )
    assert created.status_code == 200, created.text
    again = client.post(
        "/api/nova/commercial-revenue/pipeline/opportunities",
        json={
            "company_name": "Fictional HTTP Buyer",
            "offer_id": "moneymaker_website_inspection",
            "need_summary": "Inspection",
        },
    )
    assert again.json()["duplicate"] is True
    simulated = client.post("/api/nova/commercial-revenue/pipeline/simulated")
    assert simulated.status_code == 200, simulated.text
    assert simulated.json()["live_charge"] is False
    offers = client.get("/api/nova/commercial-revenue/offers")
    assert offers.status_code == 200
    assert offers.json()["checkout"]["live_charges_placed"] is False
    agents = client.get("/api/nova/commercial-revenue/agents")
    assert agents.json()["agent_count"] == 7
    probe = client.post("/api/nova/commercial-revenue/government-monitoring/probe")
    assert probe.status_code == 200, probe.text
    assert probe.json()["sam_probe"]["key_value_returned"] is False
    refused = client.post("/api/nova/commercial-revenue/outreach/automatic")
    assert refused.status_code == 403
