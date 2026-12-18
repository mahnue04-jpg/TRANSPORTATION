"""Commercial-first coordination, revenue lanes, past performance, and security."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.nova.commercial_revenue.coordinator import pipeline_items, run_simulated_conversion, snapshot
from app.core.nova.commercial_revenue.government_monitor import government_monitoring_status
from app.core.nova.commercial_revenue.past_performance import (
    PastPerformanceError,
    list_past_performance,
    record_verified_past_performance,
)
from app.core.nova.commercial_revenue.policy import rank_pipeline
from app.core.nova.commercial_revenue.reporting import build_enterprise_strip
from app.core.nova.commercial_revenue.revenue_ledger import revenue_lanes
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import NovaMoneyMakerPayment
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
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_AUTHORIZED", raising=False)
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED", raising=False)
    monkeypatch.delenv("MONEYMAKER_STRIPE_TEST_API", raising=False)
    clear_ops_reports_for_tests()
    set_stripe_client_override(reset_fake_client())
    engine = create_engine(f"sqlite:///{tmp_path / 'commercial.db'}")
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


def test_commercial_first_ranking_keeps_government_monitoring():
    ranked = rank_pipeline(
        [
            {
                "id": "gov",
                "title": "SAM.gov solicitation",
                "sector": "government",
                "stage": "monitoring",
                "monitoring_only": True,
            },
            {
                "id": "buyer",
                "title": "Private buyer",
                "sector": "private_sector",
                "stage": "authorized",
            },
        ]
    )
    assert ranked[0]["id"] == "buyer"
    assert ranked[-1]["id"] == "gov"
    assert ranked[-1]["priority_bucket"] == "government_monitoring"
    status = government_monitoring_status()
    assert status["preserved"] is True
    assert status["fetch_performed"] is False
    assert status["paid_api_calls"] is False
    assert status["sam_gov"]["key_value_returned"] is False


def test_simulated_conversion_does_not_create_actual_revenue_or_past_performance(db):
    org = "org-commercial-sim"
    result = run_simulated_conversion(db, org)
    assert result["status"] == "completed"
    assert result["live_charge"] is False
    assert result["automatic_outreach"] is False
    assert result["fulfillment_delivered"] is True
    assert result["genuine_customer_fulfillment"] is False
    assert result["simulated_fulfillment"] is True
    assert result["past_performance_created"] is False
    assert result["actual_revenue_cents"] == 0
    assert result["simulated_revenue_cents"] == 2900
    assert result["test_revenue_cents"] == 0
    from app.core.nova.moneymaker.db_models import NovaMoneyMakerProspect

    prospect = db.query(NovaMoneyMakerProspect).filter(NovaMoneyMakerProspect.id == result["prospect_id"]).one()
    assert prospect.consent_kind == "simulated"
    assert prospect.customer_authorized is False
    lanes = revenue_lanes(db, org)
    assert lanes["actual_revenue_cents"] == 0
    assert lanes["simulated_revenue_cents"] == 2900
    assert lanes["mix_simulated_into_actual"] is False
    assert list_past_performance(db, org)["verified_count"] == 0
    snap = snapshot(db, org)
    assert snap["pipeline"]["commercial_first"] is True
    assert snap["agents"]["government_monitor"]["preserved"] is True
    assert snap["stripe_live_authorized"] is False
    ranked = pipeline_items(db, org)
    simulated = next(row for row in ranked if row["id"] == result["prospect_id"])
    government = next(row for row in ranked if row["sector"] == "government")
    assert simulated["priority_bucket"] == "simulated_or_test"
    assert int(government["priority"]) < int(simulated["priority"])
    assert any(row["sector"] == "government" for row in ranked)


def test_test_lane_stays_separate_from_actual_and_simulated(db):
    org = "org-commercial-test"
    db.add(
        NovaMoneyMakerPayment(
            id="mmpay_testlane01",
            organization_id=org,
            order_id="mmord_testlane01",
            status="verified",
            amount_cents=2900,
            currency="usd",
            payment_mode="test",
            stripe_checkout_session_id="cs_test_lane",
            stripe_payment_intent_id="pi_test_lane",
            refund_id=None,
            refunded_cents=0,
            verified_at="2026-12-18T00:00:00+00:00",
            created_at="2026-12-18T00:00:00+00:00",
        )
    )
    db.commit()
    lanes = revenue_lanes(db, org)
    assert lanes["test_revenue_cents"] == 2900
    assert lanes["simulated_revenue_cents"] == 0
    assert lanes["actual_revenue_cents"] == 0
    assert lanes["mix_test_into_actual"] is False


def test_past_performance_requires_verified_actual_private_sector_evidence(db):
    org = "org-commercial-pp"
    with pytest.raises(PastPerformanceError) as simulated:
        record_verified_past_performance(
            db,
            org,
            customer_name="Fictional Private Client",
            title="Website inspection",
            evidence_ref="evidence/commercial/sim-001",
            source_lane="SIMULATED",
            verified_by="owner@amicor.test",
            owner_verified=True,
        )
    assert simulated.value.code == "non_actual_lane_rejected"
    with pytest.raises(PastPerformanceError) as unverified:
        record_verified_past_performance(
            db,
            org,
            customer_name="Fictional Private Client",
            title="Website inspection",
            evidence_ref="evidence/commercial/actual-001",
            source_lane="ACTUAL",
            verified_by="owner@amicor.test",
            owner_verified=False,
        )
    assert unverified.value.code == "owner_verification_required"
    recorded = record_verified_past_performance(
        db,
        org,
        customer_name="Fictional Private Client",
        title="Completed private-sector inspection",
        evidence_ref="evidence/commercial/actual-001",
        source_lane="ACTUAL",
        verified_by="owner@amicor.test",
        owner_verified=True,
    )
    assert recorded["verification_status"] == "verified"
    assert recorded["public_claim"] is False
    listed = list_past_performance(db, org)
    assert listed["verified_count"] == 1
    assert listed["public_past_performance_claimed"] is False
    assert list_past_performance(db, "other-org")["verified_count"] == 0


def test_simulated_identity_cannot_enter_past_performance(db):
    from app.core.nova.commercial_revenue.coordinator import run_simulated_conversion

    org = "org-commercial-sim-identity"
    result = run_simulated_conversion(db, org)
    from app.core.nova.moneymaker.db_models import NovaMoneyMakerProspect

    prospect = db.query(NovaMoneyMakerProspect).filter(NovaMoneyMakerProspect.id == result["prospect_id"]).one()
    with pytest.raises(PastPerformanceError) as blocked:
        record_verified_past_performance(
            db,
            org,
            customer_name=prospect.company,
            title="Simulated inspection",
            evidence_ref="evidence/commercial/simulated-consent-001",
            source_lane="ACTUAL",
            verified_by="owner@amicor.test",
            owner_verified=True,
        )
    assert blocked.value.code == "simulated_identity_rejected"
    assert list_past_performance(db, org)["verified_count"] == 0


def test_historical_actual_lane_survives_live_charge_disable(db, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED", raising=False)
    org = "org-commercial-historical-live"
    db.add(
        NovaMoneyMakerPayment(
            id="mmpay_livehist02",
            organization_id=org,
            order_id="mmord_livehist02",
            status="verified",
            amount_cents=2900,
            currency="usd",
            payment_mode="live",
            stripe_checkout_session_id="cs_live_hist_2",
            stripe_payment_intent_id="pi_live_hist_2",
            refund_id=None,
            refunded_cents=0,
            verified_at="2026-12-01T00:00:00+00:00",
            created_at="2026-12-01T00:00:00+00:00",
        )
    )
    db.commit()
    lanes = revenue_lanes(db, org)
    assert lanes["actual_revenue_cents"] == 2900
    assert lanes["stripe_live_charges_enabled"] is False
    assert lanes["lanes"]["ACTUAL"]["verified_cents"] == 2900


def test_enterprise_strip_reports_separated_lanes(db):
    org = "org-commercial-ent"
    run_simulated_conversion(db, org)
    strip = build_enterprise_strip(db, org)
    assert strip["connected"] is True
    assert strip["fabricated"] is False
    assert strip["actual_revenue_cents"] == 0
    assert strip["simulated_revenue_cents"] == 2900
    assert strip["government_monitoring_preserved"] is True
    assert strip["public_past_performance_claimed"] is False
    assert strip["stripe_live_authorized"] is False


def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, owner: bool, override_auth: bool):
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

    engine = create_engine(f"sqlite:///{tmp_path / 'commercial_http.db'}")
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
    if override_auth:
        app.dependency_overrides[require_nova_access] = lambda: None
        app.dependency_overrides[get_current_user_context] = lambda: UserContext(
            user_id="owner-1" if owner else "staff-1",
            email="owner@amicor.test" if owner else "staff@amicor.test",
            role="admin",
            organization_id="org-commercial-http",
        )
    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def test_http_owner_routes_refuse_outreach_and_block_non_owner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    owner = _client(tmp_path, monkeypatch, owner=True, override_auth=True)
    status = owner.get("/api/nova/commercial-revenue/status")
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["policy"]["commercial_first"] is True
    assert body["revenue"]["actual_revenue_cents"] == 0
    refused = owner.post("/api/nova/commercial-revenue/outreach/automatic")
    assert refused.status_code == 403
    converted = owner.post("/api/nova/commercial-revenue/conversions/simulated")
    assert converted.status_code == 200, converted.text
    assert converted.json()["actual_revenue_cents"] == 0
    rejected = owner.post(
        "/api/nova/commercial-revenue/past-performance",
        json={
            "customer_name": "Fictional Private Client",
            "title": "Simulated inspection",
            "evidence_ref": "evidence/commercial/sim-http",
            "source_lane": "SIMULATED",
            "owner_verified": True,
            "sector": "private_sector",
        },
    )
    assert rejected.status_code == 400

    staff_dir = tmp_path / "staff"
    staff_dir.mkdir()
    staff = _client(staff_dir, monkeypatch, owner=False, override_auth=True)
    denied = staff.get("/api/nova/commercial-revenue/status")
    assert denied.status_code == 403


def test_http_unauthenticated_status_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    client = _client(tmp_path, monkeypatch, owner=False, override_auth=False)
    response = client.get("/api/nova/commercial-revenue/status")
    assert response.status_code in {401, 403}
