"""AMICOR MoneyMaker commercial workflow, payments, scheduler, and reporting."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.nova.moneymaker.discovery import discover_prospects, load_growth_public_catalog
from app.core.nova.moneymaker.payments import (
    FakeMoneyMakerStripeClient,
    reset_fake_client,
    set_stripe_client_override,
    verify_paid_session,
)
from app.core.nova.moneymaker.reporting import clear_ops_reports_for_tests
from app.core.nova.moneymaker.scheduler import run_window
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.core.nova.moneymaker.service import MoneyMakerError, MoneyMakerService
from app.db.session import Base


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_MONEYMAKER_OPS_REPORT_PATH", str(tmp_path / "mm_ops.json"))
    monkeypatch.setenv("TESTING", "true")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_AUTHORIZED", raising=False)
    clear_ops_reports_for_tests()
    fake = reset_fake_client()
    set_stripe_client_override(fake)
    engine = create_engine(f"sqlite:///{tmp_path / 'mm.db'}")
    Base.metadata.create_all(bind=engine)
    ensure_nova_moneymaker_schema(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        set_stripe_client_override(None)
        clear_ops_reports_for_tests()


def test_growth_catalog_loads_permitted_purchasing_contacts():
    catalog = load_growth_public_catalog()
    purchasing = [row for row in catalog if row.get("contact_role") == "purchasing"]
    media = [row for row in catalog if row.get("contact_role") == "media"]
    assert len(purchasing) >= 7
    assert len(media) >= 4
    discovered = discover_prospects(locality="global")
    assert discovered["discovered_count"] == len(purchasing)
    assert discovered["automatic_outreach"] is False
    assert discovered["fabricated"] is False
    assert all(row["public_source_url"].startswith("https://") for row in discovered["discovered"])


def test_media_and_placeholder_contacts_are_rejected():
    discovered = discover_prospects()
    reasons = {reason for row in discovered["rejected"] for reason in row["reject_reasons"]}
    assert "media_contact_not_purchasing" in reasons


def test_commercial_workflow_payment_fulfillment_refund_and_reporting(db):
    service = MoneyMakerService(db)
    org = "AMICOR-DEFAULT"
    discovered = service.discover(org)
    assert discovered["stored_count"] >= 7
    qualified = service.qualify(org)
    assert qualified["qualified_count"] >= 7
    prospect = qualified["qualified"][0]
    offer = service.prepare_offer(org, prospect["id"])
    assert offer["outreach_sent"] is False
    approved = service.approve_offer(org, offer["id"])
    assert approved["owner_approved"] is True
    authorized = service.record_inbound_authorization(
        org,
        prospect["id"],
        consent=True,
        customer_email=prospect["email"],
    )
    assert authorized["customer_authorized"] is True
    checkout = service.create_checkout(org, offer["id"])
    assert checkout["payment_status"] == "unpaid"
    assert checkout["live_charge"] is False
    unpaid = service.financial_snapshot(org)
    assert unpaid["verified_test_revenue_cents"] == 0
    assert unpaid["simulated_revenue_cents"] == 0
    assert unpaid["actual_revenue_cents"] == 0
    paid = service.complete_simulated_payment(org, checkout["id"])
    assert paid["status"] == "verified"
    assert paid["duplicate"] is False
    duplicate = service.verify_payment(org, checkout["stripe_checkout_session_id"])
    assert duplicate["duplicate"] is True
    finance = service.financial_snapshot(org)
    assert finance["verified_test_revenue_cents"] == 0
    assert finance["simulated_revenue_cents"] == 2900
    assert finance["actual_revenue_cents"] == 0
    assert finance["live_settled_revenue_cents"] is None
    assert finance["mix_simulated_into_test"] is False
    delivered = service.fulfill(
        org,
        checkout["id"],
        url="https://example.com/",
        html='<html><head><title>Example</title></head><body><h1>Hello</h1></body></html>',
    )
    assert delivered["delivered"] is True
    assert delivered["retention"]["status"] == "queued_for_owner_review"
    assert delivered["retention"]["sent"] is False
    again = service.fulfill(
        org,
        checkout["id"],
        url="https://example.com/",
        html="<html></html>",
    )
    assert again["duplicate"] is True
    published = service.publish_enterprise_report(org)
    assert published["enterprise"]["operations_linked"] is True
    assert published["financial"]["verified_test_revenue_cents"] == 0
    assert published["financial"]["simulated_revenue_cents"] == 2900
    assert published["enterprise"]["simulated_revenue_cents"] == 2900
    assert published["enterprise"]["verified_test_revenue_cents"] == 0
    refund = service.refund_order(org, checkout["id"])
    assert refund["status"] == "refunded"
    refund_again = service.refund_order(org, checkout["id"])
    assert refund_again["duplicate"] is True
    after = service.financial_snapshot(org)
    assert after["verified_test_revenue_cents"] == 0
    assert after["simulated_revenue_cents"] == 0
    assert after["actual_revenue_cents"] == 0
    assert after["refunded_cents"] == 2900


def test_unverified_session_cannot_create_revenue(db):
    service = MoneyMakerService(db)
    org = "org-mm-unpaid"
    discovered = service.discover(org)
    qualified = service.qualify(org)
    prospect = qualified["qualified"][0]
    offer = service.prepare_offer(org, prospect["id"])
    service.approve_offer(org, offer["id"])
    service.record_inbound_authorization(org, prospect["id"], consent=True, customer_email=prospect["email"])
    checkout = service.create_checkout(org, offer["id"])
    with pytest.raises(MoneyMakerError):
        service.verify_payment(org, checkout["stripe_checkout_session_id"])
    assert service.financial_snapshot(org)["verified_test_revenue_cents"] == 0
    assert discovered["fabricated"] is False


def test_verify_paid_session_rejects_amount_mismatch():
    check = verify_paid_session(
        {
            "id": "cs_test_x",
            "status": "complete",
            "payment_status": "paid",
            "amount_total": 1,
            "currency": "usd",
            "payment_intent": "pi_test_x",
            "metadata": {"order_id": "mmord_1"},
            "livemode": False,
        },
        order_id="mmord_1",
        amount_cents=2900,
    )
    assert check["verified"] is False
    assert "amount_mismatch" in check["errors"]


def test_live_key_is_blocked(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_" + "x" * 16)
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_AUTHORIZED", raising=False)
    set_stripe_client_override(None)
    from app.core.nova.moneymaker.payments import get_stripe_client

    with pytest.raises(RuntimeError, match="Live Stripe"):
        get_stripe_client()
    set_stripe_client_override(reset_fake_client())


def test_scheduler_duplicate_and_recovery(db):
    org = "org-mm-sched"
    first = run_window(db, org, window_key="mmw_test_1")
    assert first["status"] == "succeeded"
    assert first["duplicate"] is False
    second = run_window(db, org, window_key="mmw_test_1")
    assert second["duplicate"] is True
    failed = run_window(db, org, window_key="mmw_test_fail", fail_for_tests=True)
    assert failed["status"] == "queued"
    assert failed["recovered_pending"] is True
    recovered = run_window(db, org, window_key="mmw_test_fail")
    assert recovered["status"] == "succeeded"
    assert recovered["attempts"] == 2


def test_webhook_duplicate_event_and_live_block(db, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_mm_test")
    service = MoneyMakerService(db)
    org = "org-mm-wh"
    service.discover(org)
    qualified = service.qualify(org)
    prospect = qualified["qualified"][0]
    offer = service.prepare_offer(org, prospect["id"])
    service.approve_offer(org, offer["id"])
    service.record_inbound_authorization(org, prospect["id"], consent=True, customer_email=prospect["email"])
    checkout = service.create_checkout(org, offer["id"])
    fake = reset_fake_client()
    # Recreate session on the active fake client used by the service.
    set_stripe_client_override(fake)
    # Bind the already-created order session onto the new fake client.
    fake.sessions[checkout["stripe_checkout_session_id"]] = {
        "id": checkout["stripe_checkout_session_id"],
        "status": "complete",
        "payment_status": "paid",
        "payment_intent": "pi_test_mm_webhook",
        "amount_total": 2900,
        "currency": "usd",
        "livemode": False,
        "metadata": {"order_id": checkout["id"], "organization_id": org},
    }
    fake._save()
    from app.core.nova.moneymaker.db_models import NovaMoneyMakerOrder

    order = db.query(NovaMoneyMakerOrder).filter(NovaMoneyMakerOrder.id == checkout["id"]).one()
    order.stripe_payment_intent_id = "pi_test_mm_webhook"
    db.commit()

    event = {
        "id": "evt_mm_1",
        "type": "checkout.session.completed",
        "livemode": False,
        "data": {"object": fake.sessions[checkout["stripe_checkout_session_id"]]},
    }
    first = service.process_webhook_event(event)
    assert first["duplicate"] is False
    second = service.process_webhook_event(event)
    assert second["duplicate"] is True

    payload = json.dumps(event).encode("utf-8")
    from app.core.nova.moneymaker.payments import stripe_signature_header, verify_webhook_signature

    header = stripe_signature_header(payload, "whsec_mm_test")
    assert verify_webhook_signature(payload, header)["ok"] is True
    assert verify_webhook_signature(payload, "bad")["ok"] is False
    raw_digest = hmac.new(b"whsec_mm_test", payload, hashlib.sha256).hexdigest()
    assert verify_webhook_signature(payload, raw_digest)["ok"] is False
    stale = stripe_signature_header(payload, "whsec_mm_test", timestamp=1)
    stale_result = verify_webhook_signature(payload, stale)
    assert stale_result["ok"] is False
    assert stale_result["error"] == "signature_timestamp_out_of_range"
    wrong = stripe_signature_header(payload, "whsec_other_secret")
    assert verify_webhook_signature(payload, wrong)["ok"] is False


def test_http_owner_routes_and_outreach_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_MONEYMAKER_OPS_REPORT_PATH", str(tmp_path / "mm_ops_http.json"))
    monkeypatch.setenv("NOVA_V3_OWNER_EMAILS", "owner@amicor.test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'http.db'}")
    clear_ops_reports_for_tests()
    set_stripe_client_override(reset_fake_client())

    from app.auth import UserContext, get_current_user_context
    from app.core.nova.moneymaker.router import public_router, router
    from app.core.nova.router import require_nova_access
    from app.db.session import get_db

    engine = create_engine(f"sqlite:///{tmp_path / 'http.db'}")
    ensure_nova_moneymaker_schema(engine)
    Session = sessionmaker(bind=engine)

    def _db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app = FastAPI()
    app.include_router(router)
    app.include_router(public_router)
    app.dependency_overrides[require_nova_access] = lambda: None
    app.dependency_overrides[get_current_user_context] = lambda: UserContext(
        user_id="owner-1",
        email="owner@amicor.test",
        role="admin",
        organization_id="org-mm-http",
    )
    app.dependency_overrides[get_db] = _db
    client = TestClient(app)
    status = client.get("/api/nova/moneymaker/status")
    assert status.status_code == 200, status.text
    refused = client.post("/api/nova/moneymaker/outreach/automatic")
    assert refused.status_code == 403
    cron = client.post("/api/nova/moneymaker/schedules/cron")
    assert cron.status_code in {401, 503}


def test_enterprise_and_central_reports_include_moneymaker(db):
    from app.core.nova.commercial_products import commercial_products_report
    from app.core.nova.enterprise_financial_intelligence import build_financial_intelligence_strip

    service = MoneyMakerService(db)
    org = "org-mm-ent"
    run_window(db, org, window_key="mmw_ent")
    report = commercial_products_report(None, org, limit=10)
    assert "moneymaker" in report["products"]
    assert report["products"]["moneymaker"]["fabricated"] is False
    assert report["products"]["operations_agent"]["fabricated"] is False
    assert report["products"]["operations_agent"]["automatic_outreach_authorized"] is False
    strip = build_financial_intelligence_strip(
        organization_id=org,
        moneymaker_ops={"report": {"verified_test_revenue_cents": 0, "refunded_cents": 0}},
    )
    assert strip["live_settled"]["available"] is False
    assert strip["moneymaker"]["live_settled_revenue_cents"] is None
    assert strip["fabricated"] is False
    assert service.status(org)["automatic_outreach_authorized"] is False


def test_simulated_sessions_survive_process_restart(db, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    store = tmp_path / "sim_sessions.json"
    monkeypatch.setenv("NOVA_MONEYMAKER_SIM_STORE_PATH", str(store))
    fake = reset_fake_client()
    set_stripe_client_override(fake)
    service = MoneyMakerService(db)
    org = "org-mm-restart"
    service.discover(org)
    qualified = service.qualify(org)
    prospect = qualified["qualified"][0]
    offer = service.prepare_offer(org, prospect["id"])
    service.approve_offer(org, offer["id"])
    service.record_inbound_authorization(org, prospect["id"], consent=True, customer_email=prospect["email"])
    checkout = service.create_checkout(org, offer["id"])
    service.complete_simulated_payment(org, checkout["id"])
    # Simulate process restart: drop in-memory client and reload from disk.
    restarted = reset_fake_client()
    set_stripe_client_override(restarted)
    session = restarted.retrieve_checkout_session(checkout["stripe_checkout_session_id"])
    assert session["payment_status"] == "paid"
    duplicate = service.verify_payment(org, checkout["stripe_checkout_session_id"])
    assert duplicate["duplicate"] is True


def test_live_charges_stay_disabled_when_live_key_authorized(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_" + "y" * 16)
    monkeypatch.setenv("MONEYMAKER_STRIPE_LIVE_AUTHORIZED", "true")
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED", raising=False)
    set_stripe_client_override(None)
    from app.core.nova.moneymaker.payments import get_stripe_client, live_charges_enabled

    assert live_charges_enabled() is False
    client = get_stripe_client()
    with pytest.raises(RuntimeError, match="checkout creation is disabled"):
        client.create_checkout_session(payload={"amount_cents": 2900, "metadata": {}})
    set_stripe_client_override(reset_fake_client())


def test_checkout_urls_use_canonical_production_origin(db):
    from app.core.nova.moneymaker.payments import (
        CANONICAL_PRODUCTION_ORIGIN,
        get_stripe_client,
        moneymaker_checkout_urls,
    )

    urls = moneymaker_checkout_urls()
    assert urls["origin"] == CANONICAL_PRODUCTION_ORIGIN
    assert urls["success_url"] == "https://amicor-health-isf.onrender.com/nova/moneymaker"
    assert urls["cancel_url"] == "https://amicor-health-isf.onrender.com/nova/moneymaker"
    assert "amicor-health-isf-py.onrender.com" not in urls["success_url"]
    assert "amicor-health-isf-py.onrender.com" not in urls["cancel_url"]

    service = MoneyMakerService(db)
    org = "org-mm-urls"
    service.discover(org)
    prospect = service.qualify(org)["qualified"][0]
    offer = service.prepare_offer(org, prospect["id"])
    service.approve_offer(org, offer["id"])
    service.record_inbound_authorization(org, prospect["id"], consent=True, customer_email=prospect["email"])
    checkout = service.create_checkout(org, offer["id"])
    assert checkout["success_url"] == urls["success_url"]
    assert checkout["cancel_url"] == urls["cancel_url"]
    session = get_stripe_client().retrieve_checkout_session(checkout["stripe_checkout_session_id"])
    assert session["success_url"] == urls["success_url"]
    assert session["cancel_url"] == urls["cancel_url"]


def test_test_lane_stays_separate_from_simulated(db):
    from app.core.nova.moneymaker.db_models import NovaMoneyMakerPayment

    org = "org-mm-test-lane"
    db.add(
        NovaMoneyMakerPayment(
            id="mmpay_testonly01",
            organization_id=org,
            order_id="mmord_testonly01",
            status="verified",
            amount_cents=2900,
            currency="usd",
            payment_mode="test",
            stripe_checkout_session_id="cs_test_lane_only",
            stripe_payment_intent_id="pi_test_lane_only",
            refund_id=None,
            refunded_cents=0,
            verified_at="2026-12-18T00:00:00+00:00",
            created_at="2026-12-18T00:00:00+00:00",
        )
    )
    db.commit()
    finance = MoneyMakerService(db).financial_snapshot(org)
    assert finance["verified_test_revenue_cents"] == 2900
    assert finance["simulated_revenue_cents"] == 0
    assert finance["actual_revenue_cents"] == 0
    assert finance["mix_simulated_into_test"] is False


def test_simulated_consent_is_not_a_genuine_customer_record(db):
    service = MoneyMakerService(db)
    org = "org-mm-sim-consent"
    service.discover(org)
    prospect = service.qualify(org)["qualified"][0]
    offer = service.prepare_offer(org, prospect["id"])
    service.approve_offer(org, offer["id"])
    simulated = service.record_simulated_authorization(
        org,
        prospect["id"],
        customer_email=prospect["email"],
    )
    assert simulated["simulated_consent"] is True
    assert simulated["customer_authorized"] is False
    assert simulated["genuine_customer_record"] is False
    assert simulated["outreach_eligible"] is False
    checkout = service.create_checkout(org, offer["id"])
    assert checkout["consent_kind"] == "simulated"
    assert checkout["genuine_customer_record"] is False
    refused = service.refuse_automatic_outreach()
    assert refused["sent"] is False
    assert refused["simulated_identities_excluded"] is True


def test_cross_host_plan_preserves_python_growth_origin():
    from pathlib import Path

    from app.core.nova.moneymaker.cross_host import cross_host_status

    status = cross_host_status()
    assert status["moneymaker_origin"] == "https://amicor-health-isf.onrender.com"
    assert status["growth_enterprise_origin"] == "https://amicor-health-isf-py.onrender.com"
    assert status["website_origin"] == "https://amicor-health-isf-py.onrender.com"
    assert status["growth_redirected"] is False
    assert status["python_origin_preserved"] is True
    assert status["token_rotation_required"] is False
    assert status["live_api_origin_change_allowed"] is False
    assert status["compatibility_mode"] == "read_only_dual_host"
    growth = Path(__file__).resolve().parents[2] / "apps/nova-growth-customer-pilot/lib/pilot-store.js"
    text = growth.read_text(encoding="utf-8")
    assert 'DEFAULT_ENTERPRISE_API_BASE = "https://amicor-health-isf-py.onrender.com"' in text
    assert "amicor-health-isf.onrender.com" not in text.split("DEFAULT_ENTERPRISE_API_BASE", 1)[1][:180]


def test_simulated_clients_are_isolated_between_concurrent_requests(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import threading

    from app.core.nova.moneymaker.payments import get_stripe_client

    monkeypatch.setenv("NOVA_MONEYMAKER_SIM_STORE_PATH", str(tmp_path / "concurrent_sim.json"))
    set_stripe_client_override(None)
    results: dict[str, str] = {}
    errors: list[str] = []

    def _run(label: str) -> None:
        try:
            client = reset_fake_client()
            set_stripe_client_override(client)
            session = get_stripe_client().create_checkout_session(
                payload={"amount_cents": 2900, "metadata": {"request": label}}
            )
            results[label] = str(session["id"])
            seen = get_stripe_client().retrieve_checkout_session(session["id"])
            assert seen["metadata"]["request"] == label
        except Exception as exc:  # pragma: no cover - surfaced by the assertion below
            errors.append(f"{label}:{exc}")
        finally:
            set_stripe_client_override(None)

    threads = [threading.Thread(target=_run, args=(label,)) for label in ("alpha", "beta")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert results["alpha"] != results["beta"]
    assert get_stripe_client().__class__.__name__ == "FakeMoneyMakerStripeClient"


def test_historical_live_revenue_remains_when_live_charging_disabled(db, monkeypatch: pytest.MonkeyPatch):
    from app.core.nova.moneymaker.db_models import NovaMoneyMakerPayment

    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED", raising=False)
    org = "org-mm-historical-live"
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
    finance = MoneyMakerService(db).financial_snapshot(org)
    assert finance["actual_revenue_cents"] == 2900
    assert finance["verified_test_revenue_cents"] == 0
    assert finance["simulated_revenue_cents"] == 0
    assert finance["stripe_live_charges_enabled"] is False


def test_legacy_consent_cannot_authorize_live_checkout(db, monkeypatch: pytest.MonkeyPatch):
    from app.core.nova.moneymaker.db_models import NovaMoneyMakerProspect

    service = MoneyMakerService(db)
    org = "org-mm-legacy"
    service.discover(org)
    prospect = service.qualify(org)["qualified"][0]
    offer = service.prepare_offer(org, prospect["id"])
    service.approve_offer(org, offer["id"])
    row = db.query(NovaMoneyMakerProspect).filter(NovaMoneyMakerProspect.id == prospect["id"]).one()
    row.customer_authorized = True
    row.consent_kind = "none"
    db.commit()
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_" + "z" * 16)
    monkeypatch.setenv("MONEYMAKER_STRIPE_LIVE_AUTHORIZED", "true")
    monkeypatch.delenv("MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED", raising=False)
    set_stripe_client_override(None)
    with pytest.raises(MoneyMakerError) as blocked:
        service.create_checkout(org, offer["id"])
    assert blocked.value.code == "legacy_consent_live_blocked"
    set_stripe_client_override(reset_fake_client())
