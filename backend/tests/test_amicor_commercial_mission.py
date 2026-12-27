"""Commercial discovery, intelligence, acquisition, and rejection gates."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.nova.commercial_revenue.acquisition import acquisition_snapshot, refuse_delivery_without_authorization
from app.core.nova.commercial_revenue.intelligence import build_commercial_intelligence
from app.core.nova.commercial_revenue.market_discovery import (
    DELIVERABLE_CATEGORIES,
    discover_commercial_opportunities,
    evaluate_opportunity,
)
from app.core.nova.work_revenue.models import NovaWorkOpportunity  # noqa: F401
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.payments import reset_fake_client, set_stripe_client_override
from app.core.nova.moneymaker.reporting import clear_ops_reports_for_tests
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.core.nova.moneymaker.service import MoneyMakerService
from app.db.session import Base


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_MONEYMAKER_OPS_REPORT_PATH", str(tmp_path / "mm_ops.json"))
    monkeypatch.setenv("NOVA_MONEYMAKER_SIM_STORE_PATH", str(tmp_path / "mm_sim.json"))
    monkeypatch.setenv("TESTING", "true")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    clear_ops_reports_for_tests()
    set_stripe_client_override(reset_fake_client())
    engine = create_engine(f"sqlite:///{tmp_path / 'mission.db'}")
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


def test_discovery_lists_required_fields_and_prioritizes_first_customer_offers():
    result = discover_commercial_opportunities()
    assert result["fabricated"] is False
    assert result["paid_apis"] is False
    assert result["accepted_count"] >= 4
    first = result["accepted"][0]
    for key in (
        "source",
        "availability",
        "compensation_cents",
        "eligibility",
        "deadline",
        "deliverables",
        "estimated_execution_cost_cents",
        "qualification_score",
    ):
        assert key in first
    assert result["first_customer_priority"]
    assert all(
        row["compensation_cents"] is None or row["compensation_cents"] <= 9900
        for row in result["accepted"]
    )
    custom = next(row for row in result["accepted"] if row["opportunity_id"] == "offer:proposed_custom_quotation")
    assert custom["compensation_disclosed"] is False
    assert custom["compensation_cents"] is None
    assert set(DELIVERABLE_CATEGORIES).issubset(set(result["categories"]))
    assert result["accepted"][0]["first_customer_priority"] is True
    assert result["buyer_lead_count"] >= 0


def test_fee_fraud_and_unsupported_work_are_rejected():
    fee = evaluate_opportunity(
        {
            "title": "Remote contract",
            "description": "Pay application fee before review",
            "category": "software_development",
            "qualification_score": 80,
        }
    )
    license_row = evaluate_opportunity(
        {
            "title": "Clinic platform",
            "eligibility": "medical license required",
            "category": "software_development",
            "qualification_score": 70,
        }
    )
    undeliverable = evaluate_opportunity(
        {
            "title": "Warehouse shift",
            "category": "software_development",
            "deliverable": False,
            "qualification_score": 50,
        }
    )
    warehouse = evaluate_opportunity(
        {
            "title": "Warehouse associate",
            "description": "On-site warehouse associate. Heavy lifting and packing required.",
            "category": "reporting_admin",
            "qualification_score": 40,
            "physical_presence_required": "true",
        }
    )
    large = evaluate_opportunity(
        {
            "title": "Enterprise platform replacement",
            "description": "Remote software development for an internal reporting portal.",
            "category": "software_development",
            "compensation_cents": 50000000,
            "qualification_score": 80,
            "source": "owner_supplied",
            "source_url": "https://example.invalid/jobs/1",
        }
    )
    assert fee["rejected"] is True
    assert "application_fee_or_fraud_signal" in fee["reject_reasons"]
    assert license_row["rejected"] is True
    assert undeliverable["rejected"] is True
    assert warehouse["rejected"] is True
    assert large["rejected"] is False
    assert large["first_customer_priority"] is False


def test_intelligence_does_not_fabricate_outcomes(db):
    report = build_commercial_intelligence(db, "org-intel")
    assert report["fabricated"] is False
    assert report["paid_data_providers"] is False
    assert report["competitor_pricing"]["external_competitor_prices_collected"] is False
    assert report["verified_outcomes"]["actual_revenue_cents"] == 0
    assert report["verified_outcomes"]["paying_customer_recorded"] is False
    assert report["recommendations"]
    assert report["public_trends"]["invented_trend_statistics"] is False
    assert report["competitor_services"]["external_services_collected"] is False
    assert report["conversion"]["invented_conversion_rate"] is False
    assert report["service_matches"] is not None


def test_acquisition_distinguishes_prospects_from_paying_customers(db):
    service = MoneyMakerService(db)
    org = "org-acq"
    service.discover(org)
    prospect = service.qualify(org)["qualified"][0]
    before = acquisition_snapshot(db, org)
    assert before["stages"]["paying_customer"] == 0
    assert before["automatic_outreach_authorized"] is False
    assert before["stages"]["prospective_customer"] >= 1
    service.record_inbound_authorization(org, prospect["id"], consent=True, customer_email=prospect["email"])
    after = acquisition_snapshot(db, org)
    assert after["stages"]["consented_contact"] >= 1
    assert after["stages"]["paying_customer"] == 0
    refused = refuse_delivery_without_authorization(opted_out=True)
    assert refused["sent"] is False
    assert refused["failure_class"] == "opt_out"
    assert after["prepared_proposals"]
    assert all(row["sent"] is False for row in after["prepared_proposals"])
    assert after["appointment_scheduling"]["live_calendar_actions"] is False
    assert after["lead_conversion"]["paying_customers"] == 0


def test_stored_work_revenue_opportunity_keeps_required_fields(db):
    from datetime import datetime, timezone

    from app.helpers import uuid4

    db.add(
        NovaWorkOpportunity(
            id=uuid4(),
            opportunity_id="WRTEST0001",
            organization_id="org-work",
            owner_user_id="owner-1",
            source="owner_manual",
            source_url="https://example.com/jobs/spreadsheet-cleanup",
            source_type="manual",
            company_name="Example Buyer",
            opportunity_title="Spreadsheet cleanup and weekly reporting",
            description="Remote spreadsheet cleanup, data analysis, and weekly reporting for a small business.",
            location="Remote",
            remote_status="remote",
            engagement_type="contract",
            compensation_amount=250.0,
            currency="usd",
            requirements="Spreadsheet and reporting experience",
            physical_presence_required="false",
            application_deadline=datetime(2026, 12, 31, tzinfo=timezone.utc),
            category="spreadsheet_services",
        )
    )
    db.commit()
    result = discover_commercial_opportunities(db=db, organization_id="org-work")
    work_rows = [row for row in result["accepted"] if str(row["opportunity_id"]).startswith("work:")]
    assert work_rows
    row = work_rows[0]
    assert row["source"] == "owner_manual"
    assert row["compensation_cents"] == 25000
    assert row["deadline"]
    assert row["deliverables"]
    assert "spreadsheet" in row["category"] or row["category"] == "spreadsheet_services"


def _http_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, owner: bool):
    monkeypatch.setenv("NOVA_MONEYMAKER_OPS_REPORT_PATH", str(tmp_path / "mm_ops_http.json"))
    monkeypatch.setenv("NOVA_MONEYMAKER_SIM_STORE_PATH", str(tmp_path / "mm_sim_http.json"))
    monkeypatch.setenv("NOVA_V3_OWNER_EMAILS", "owner@amicor.test")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    clear_ops_reports_for_tests()
    set_stripe_client_override(reset_fake_client())

    from app.auth import UserContext, get_current_user_context
    from app.core.nova.commercial_revenue.router import router
    from app.core.nova.router import require_nova_access
    from app.db.session import get_db

    engine = create_engine(f"sqlite:///{tmp_path / 'mission_http.db'}")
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
        user_id="owner-1" if owner else "staff-1",
        email="owner@amicor.test" if owner else "staff@amicor.test",
        role="admin",
        organization_id="org-mission-http",
    )
    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def test_http_owner_can_read_discovery_intelligence_and_acquisition(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    owner = _http_client(tmp_path, monkeypatch, owner=True)
    discovery = owner.get("/api/nova/commercial-revenue/discovery")
    intelligence = owner.get("/api/nova/commercial-revenue/intelligence")
    acquisition = owner.get("/api/nova/commercial-revenue/acquisition")
    evaluated = owner.post(
        "/api/nova/commercial-revenue/discovery/evaluate",
        json={
            "title": "Remote contract",
            "description": "Pay application fee before review",
            "category": "software_development",
        },
    )
    assert discovery.status_code == 200, discovery.text
    assert intelligence.status_code == 200, intelligence.text
    assert acquisition.status_code == 200, acquisition.text
    assert evaluated.status_code == 200, evaluated.text
    assert discovery.json()["fabricated"] is False
    assert discovery.json()["first_customer_priority"]
    assert intelligence.json()["paid_data_providers"] is False
    assert acquisition.json()["automatic_outreach_authorized"] is False
    assert acquisition.json()["stages"]["paying_customer"] == 0
    assert evaluated.json()["rejected"] is True

    staff_dir = tmp_path / "staff"
    staff_dir.mkdir()
    staff = _http_client(staff_dir, monkeypatch, owner=False)
    assert staff.get("/api/nova/commercial-revenue/discovery").status_code == 403


def test_commercial_pages_have_accurate_titles():
    moneymaker = Path(__file__).resolve().parents[1] / "static" / "nova-moneymaker" / "index.html"
    commercial = Path(__file__).resolve().parents[1] / "static" / "nova-commercial-revenue" / "index.html"
    work = Path(__file__).resolve().parents[1] / "static" / "nova-work" / "index.html"
    assert "Website Inspection for Private-Sector Buyers" in moneymaker.read_text(encoding="utf-8")
    assert "Private-Sector Offers and Verified Revenue Lanes" in commercial.read_text(encoding="utf-8")
    assert "Find Paid Work and Track Owner-Confirmed Revenue" in work.read_text(encoding="utf-8")
