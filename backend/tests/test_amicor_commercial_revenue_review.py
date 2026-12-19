"""Independent-review corrections: isolation, LIVE history, consent, refunds."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.nova.commercial_revenue.agents import agent_board
from app.core.nova.commercial_revenue.coordinator import run_simulated_conversion
from app.core.nova.commercial_revenue.revenue_ledger import revenue_lanes
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.cross_host import cross_host_status
from app.core.nova.moneymaker.db_models import NovaMoneyMakerPayment, NovaMoneyMakerProspect
from app.core.nova.moneymaker.payments import (
    FakeMoneyMakerStripeClient,
    current_stripe_client_override,
    get_stripe_client,
    request_stripe_client,
    reset_fake_client,
    set_stripe_client_override,
)
from app.core.nova.moneymaker.reporting import clear_ops_reports_for_tests
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.core.nova.moneymaker.service import MoneyMakerError, MoneyMakerService, classify_consent
from app.db.session import Base


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_MONEYMAKER_OPS_REPORT_PATH", str(tmp_path / "mm_ops.json"))
    monkeypatch.setenv("NOVA_MONEYMAKER_SIM_STORE_PATH", str(tmp_path / "mm_sim.json"))
    monkeypatch.setenv("TESTING", "true")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_AUTHORIZED", raising=False)
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED", raising=False)
    clear_ops_reports_for_tests()
    set_stripe_client_override(None)
    engine = create_engine(f"sqlite:///{tmp_path / 'review.db'}")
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


def _paid_flow(service: MoneyMakerService, org: str) -> dict:
    prospect = service.ensure_simulated_prospect(org)
    offer = service.prepare_offer(org, prospect["id"])
    service.approve_offer(org, offer["id"])
    service.record_simulated_authorization(org, prospect["id"], customer_email=prospect["email"])
    checkout = service.create_checkout(org, offer["id"])
    paid = service.complete_simulated_payment(org, checkout["id"])
    return {"checkout": checkout, "paid": paid, "prospect": prospect}


def test_stripe_client_override_is_context_scoped():
    set_stripe_client_override(None)
    first = FakeMoneyMakerStripeClient()
    second = FakeMoneyMakerStripeClient()
    seen: dict[str, int] = {}

    def worker(name: str, client: FakeMoneyMakerStripeClient) -> None:
        set_stripe_client_override(client)
        seen[name] = id(get_stripe_client())
        set_stripe_client_override(None)

    threads = [
        threading.Thread(target=worker, args=("a", first)),
        threading.Thread(target=worker, args=("b", second)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert seen["a"] == id(first)
    assert seen["b"] == id(second)
    assert current_stripe_client_override() is None
    left = request_stripe_client()
    right = request_stripe_client()
    assert left is not None and right is not None
    assert left is not right


def test_concurrent_simulated_checkouts_do_not_share_clients(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_MONEYMAKER_SIM_STORE_PATH", str(tmp_path / "shared_sim.json"))
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path / 'concurrent.db'}")
    Base.metadata.create_all(bind=engine)
    ensure_nova_moneymaker_schema(engine)
    Session = sessionmaker(bind=engine)
    results: dict[str, str] = {}
    errors: list[str] = []

    def worker(org: str) -> None:
        session = Session()
        try:
            client = reset_fake_client()
            service = MoneyMakerService(session, stripe_client=client)
            flow = _paid_flow(service, org)
            results[org] = flow["checkout"]["stripe_checkout_session_id"]
            assert flow["paid"]["status"] == "verified"
        except Exception as exc:  # pragma: no cover - surfaced below
            errors.append(f"{org}:{exc}")
        finally:
            session.close()

    threads = [
        threading.Thread(target=worker, args=("org-concurrent-a",)),
        threading.Thread(target=worker, args=("org-concurrent-b",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert results["org-concurrent-a"] != results["org-concurrent-b"]


def test_historical_live_settlement_survives_charge_flags_off(db, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_AUTHORIZED", raising=False)
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED", raising=False)
    org = "org-live-history"
    db.add(
        NovaMoneyMakerPayment(
            id="mmpay_livehist01",
            organization_id=org,
            order_id="mmord_livehist01",
            status="verified",
            amount_cents=2900,
            currency="usd",
            payment_mode="live",
            stripe_checkout_session_id="cs_live_hist",
            stripe_payment_intent_id="pi_live_hist",
            refund_id=None,
            refunded_cents=0,
            verified_at="2026-12-01T00:00:00+00:00",
            created_at="2026-12-01T00:00:00+00:00",
        )
    )
    db.commit()
    lanes = revenue_lanes(db, org)
    assert lanes["actual_revenue_cents"] == 2900
    assert lanes["blocked_live_cents"] == 0
    assert lanes["new_live_charges_authorized"] is False
    assert lanes["stripe_live_charges_enabled"] is False
    finance = MoneyMakerService(db).financial_snapshot(org)
    assert finance["actual_revenue_cents"] == 2900
    assert finance["new_live_charges_authorized"] is False
    assert revenue_lanes(db, "other-org")["actual_revenue_cents"] == 0


def test_legacy_consent_is_not_genuine_and_blocks_live_checkout(db, monkeypatch: pytest.MonkeyPatch):
    service = MoneyMakerService(db, stripe_client=reset_fake_client())
    org = "org-legacy"
    service.discover(org)
    prospect = service.qualify(org)["qualified"][0]
    row = db.query(NovaMoneyMakerProspect).filter(NovaMoneyMakerProspect.id == prospect["id"]).one()
    row.customer_authorized = True
    row.consent_kind = "none"
    db.commit()
    db.refresh(row)
    assert classify_consent(row) == "legacy_unverified"
    assert service._prospect_dict(row)["genuine_customer_record"] is False
    offer = service.prepare_offer(org, prospect["id"])
    service.approve_offer(org, offer["id"])
    monkeypatch.setattr("app.core.nova.moneymaker.service.payment_mode", lambda: "LIVE")
    with pytest.raises(MoneyMakerError) as blocked:
        service.create_checkout(org, offer["id"])
    assert blocked.value.code == "legacy_consent_live_blocked"


def test_genuine_consent_is_required_label_for_live_but_charges_stay_off(db):
    service = MoneyMakerService(db, stripe_client=reset_fake_client())
    org = "org-genuine"
    service.discover(org)
    prospect = service.qualify(org)["qualified"][0]
    offer = service.prepare_offer(org, prospect["id"])
    service.approve_offer(org, offer["id"])
    recorded = service.record_inbound_authorization(
        org, prospect["id"], consent=True, customer_email=prospect["email"]
    )
    assert recorded["consent_kind"] == "genuine"
    assert recorded["genuine_customer_record"] is True
    checkout = service.create_checkout(org, offer["id"])
    assert checkout["genuine_customer_record"] is True
    assert checkout["live_charge"] is False


def test_simulated_conversion_does_not_touch_genuine_prospect_or_fulfillment(db):
    org = "org-isolate"
    service = MoneyMakerService(db, stripe_client=reset_fake_client())
    service.discover(org)
    genuine = service.qualify(org)["qualified"][0]
    service.record_inbound_authorization(org, genuine["id"], consent=True, customer_email=genuine["email"])
    before = db.query(NovaMoneyMakerProspect).filter(NovaMoneyMakerProspect.id == genuine["id"]).one()
    before_kind = before.consent_kind
    before_auth = before.customer_authorized
    result = run_simulated_conversion(db, org)
    db.refresh(before)
    assert before.consent_kind == before_kind == "genuine"
    assert before.customer_authorized is before_auth is True
    assert result["prospect_id"] != genuine["id"]
    assert result["genuine_customer_fulfillment"] is False
    assert result["simulated_fulfillment"] is True
    assert result["actual_revenue_cents"] == 0
    simulated = db.query(NovaMoneyMakerProspect).filter(NovaMoneyMakerProspect.id == result["prospect_id"]).one()
    assert simulated.consent_kind == "simulated"
    assert simulated.customer_authorized is False


def test_refund_reduces_historical_actual_and_duplicate_refund_is_stable(db):
    client = reset_fake_client()
    service = MoneyMakerService(db, stripe_client=client)
    org = "org-refund"
    flow = _paid_flow(service, org)
    payment = db.query(NovaMoneyMakerPayment).filter(NovaMoneyMakerPayment.order_id == flow["checkout"]["id"]).one()
    payment.payment_mode = "live"
    db.commit()
    assert revenue_lanes(db, org)["actual_revenue_cents"] == 2900
    first = service.refund_order(org, flow["checkout"]["id"])
    second = service.refund_order(org, flow["checkout"]["id"])
    assert first["status"] == "refunded"
    assert second["duplicate"] is True
    lanes = revenue_lanes(db, org)
    assert lanes["actual_revenue_cents"] == 0
    assert lanes["actual_refunded_cents"] == 2900
    assert lanes["refunded_count"] == 1
    finance = service.financial_snapshot(org)
    assert finance["actual_revenue_cents"] == 0
    assert finance["actual_refunded_cents"] == 2900


def test_agent_connectivity_is_unverified_without_runtime_evidence():
    board = agent_board("org-no-evidence")
    assert board["fabricated"] is False
    growth = next(row for row in board["agents"] if row["agent_id"] == "growth")
    operations = next(row for row in board["agents"] if row["agent_id"] == "operations")
    assert growth["connected"] is False
    assert operations["connected"] is False
    for row in board["agents"]:
        assert row["automatic_outreach_authorized"] is False
        if row["connected"]:
            assert row["connection_status"] == "verified"
            assert row["runtime_evidence"] not in {"absent", "module_present_only"}
        else:
            assert row["connection_status"] in {"unverified", "unknown"}


def test_financial_strip_keeps_historical_live_without_charge_permission():
    from app.core.nova.enterprise_financial_intelligence import build_financial_intelligence_strip

    strip = build_financial_intelligence_strip(
        organization_id="org-live-history",
        moneymaker_ops={
            "report": {
                "actual_revenue_cents": 2900,
                "live_settled_revenue_cents": 2900,
                "verified_test_revenue_cents": 0,
                "simulated_revenue_cents": 0,
            }
        },
    )
    assert strip["fabricated"] is False
    assert strip["live_settled"]["available"] is True
    assert strip["live_settled"]["settled_revenue_usd"] == 29.0
    assert strip["live_settled"]["new_live_charges_authorized"] is False
    assert strip["moneymaker"]["live_settled_revenue_cents"] == 2900
    assert strip["operations"]["enterprise_grants_stripe_live"] is False


def test_cross_host_origins_stay_separated():
    status = cross_host_status()
    assert status["moneymaker_origin"] == "https://amicor-health-isf.onrender.com"
    assert status["growth_enterprise_origin"] == "https://amicor-health-isf-py.onrender.com"
    assert status["python_origin_preserved"] is True
    assert status["growth_redirected"] is False
    assert status["token_rotation_required"] is False
