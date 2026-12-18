"""Commercial Batch 2 payment readiness, fulfillment, vault, and finance."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.nova.commercial_revenue.batch2 import (
    Batch2Error,
    accept_delivery,
    admit_past_performance,
    consent_gate,
    financial_report,
    fulfill_paid_order,
    past_performance_vault,
    payment_readiness,
    queue_lifecycle_task,
    reconcile_payments,
)
from app.core.nova.commercial_revenue.deliverables import (
    build_spreadsheet_reconciliation,
    build_website_assessment,
)
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import NovaMoneyMakerOrder, NovaMoneyMakerPayment
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.db.session import Base

INCOMPLETE_HTML = "<html><body><p>Hello</p><img src='logo.png'></body></html>"
WEBSITE_OFFER = "proposed_website_assessment_29"


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("STRIPE_MONEYMAKER_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path / 'batch2.db'}")
    Base.metadata.create_all(bind=engine)
    ensure_nova_moneymaker_schema(engine)
    ensure_nova_commercial_revenue_schema(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def _paid_order(
    db,
    order_id: str = "ord-1",
    *,
    offer_id: str = WEBSITE_OFFER,
    organization_id: str = "org-b2",
    payment_mode: str = "test",
    amount_cents: int = 2900,
    currency: str = "usd",
    with_payment: bool = True,
) -> None:
    db.add(
        NovaMoneyMakerOrder(
            id=order_id,
            organization_id=organization_id,
            offer_id=offer_id,
            prospect_id="prospect-1",
            status="paid",
            payment_status="paid",
            payment_mode=payment_mode,
            amount_cents=amount_cents,
            currency=currency,
            stripe_checkout_session_id=f"cs_{order_id}",
            stripe_payment_intent_id=f"pi_{order_id}",
            created_at="2026-12-18T00:00:00Z",
            updated_at="2026-12-18T00:00:00Z",
        )
    )
    if with_payment:
        db.add(
            NovaMoneyMakerPayment(
                id=f"pay_{order_id}",
                organization_id=organization_id,
                order_id=order_id,
                status="verified",
                amount_cents=amount_cents,
                currency=currency,
                payment_mode=payment_mode,
                stripe_checkout_session_id=f"cs_{order_id}",
                stripe_payment_intent_id=f"pi_{order_id}",
                refunded_cents=0,
                verified_at="2026-12-18T00:00:00Z",
                created_at="2026-12-18T00:00:00Z",
            )
        )
    db.commit()


def test_payment_readiness_hides_secret_and_keeps_live_off():
    report = payment_readiness()
    assert report["webhook_secret_returned"] is False
    assert report["signature_verification_required"] is True
    assert report["live_charges_enabled"] is False
    assert report["webhook_secret_configured"] is False
    assert report["blocker"]
    assert report["genuine_consent_required_for_live_checkout"] is True
    assert report["refunds_idempotent"] is True
    assert report["duplicate_event_prevention"] is True


def test_signature_consent_and_refund_controls(db, monkeypatch: pytest.MonkeyPatch):
    from app.core.nova.moneymaker.payments import reset_fake_client, set_stripe_client_override
    from app.core.nova.moneymaker.service import MoneyMakerService

    monkeypatch.setenv("STRIPE_MONEYMAKER_WEBHOOK_SECRET", "whsec_batch2_test_only")
    fake = reset_fake_client()
    set_stripe_client_override(fake)
    try:
        report = payment_readiness()
        genuine = consent_gate(SimpleNamespace(consent_kind="genuine", customer_authorized=True))
        simulated = consent_gate(SimpleNamespace(consent_kind="simulated", customer_authorized=False))
        legacy = consent_gate(SimpleNamespace(consent_kind="legacy_unverified", customer_authorized=True))
        assert report["signature"]["valid_signature_accepted"] is True
        assert report["signature"]["invalid_signature_rejected"] is True
        assert "whsec_batch2_test_only" not in str(report)
        assert genuine["genuine_customer_record"] is True
        assert genuine["live_checkout_allowed"] is False
        assert simulated["simulated_consent"] is True
        assert simulated["live_checkout_allowed"] is False
        assert legacy["legacy_consent"] is True

        service = MoneyMakerService(db)
        org = "org-b2"
        discovered = service.discover(org)
        prospect = service.qualify(org)["qualified"][0]
        offer = service.prepare_offer(org, prospect["id"])
        service.approve_offer(org, offer["id"])
        service.record_inbound_authorization(
            org,
            prospect["id"],
            consent=True,
            customer_email=prospect["email"],
        )
        checkout = service.create_checkout(org, offer["id"])
        service.complete_simulated_payment(org, checkout["id"])
        refund = service.refund_order(org, checkout["id"])
        refund_again = service.refund_order(org, checkout["id"])
        recon = reconcile_payments(db, org)
        assert discovered["automatic_outreach"] is False
        assert refund["status"] == "refunded"
        assert refund_again["duplicate"] is True
        assert recon["organization_scoped"] is True
        assert financial_report(db, org)["actual_revenue_cents"] == 0
        assert financial_report(db, org)["net_cents"] == 0
    finally:
        set_stripe_client_override(None)


def test_unpaid_and_missing_payment_are_refused(db):
    db.add(
        NovaMoneyMakerOrder(
            id="ord-unpaid",
            organization_id="org-b2",
            offer_id=WEBSITE_OFFER,
            prospect_id="prospect-1",
            status="checkout_open",
            payment_status="unpaid",
            payment_mode="test",
            amount_cents=2900,
            currency="usd",
            created_at="2026-12-18T00:00:00Z",
            updated_at="2026-12-18T00:00:00Z",
        )
    )
    db.commit()
    with pytest.raises(Batch2Error) as unpaid:
        fulfill_paid_order(
            db,
            "org-b2",
            "ord-unpaid",
            offer_id=WEBSITE_OFFER,
            inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
        )
    assert unpaid.value.code == "unpaid"
    _paid_order(db, "ord-missing", with_payment=False)
    with pytest.raises(Batch2Error) as missing:
        fulfill_paid_order(
            db,
            "org-b2",
            "ord-missing",
            offer_id=WEBSITE_OFFER,
            inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
        )
    assert missing.value.code == "payment_unverified"


def test_offer_mismatch_refund_and_cross_org_isolation(db):
    _paid_order(db)
    with pytest.raises(Batch2Error) as mismatch:
        fulfill_paid_order(
            db,
            "org-b2",
            "ord-1",
            offer_id="proposed_spreadsheet_services_49",
            inputs={"rows": [{"id": "1"}]},
        )
    assert mismatch.value.code == "offer_mismatch"
    with pytest.raises(Batch2Error) as isolated:
        fulfill_paid_order(
            db,
            "org-other",
            "ord-1",
            offer_id=WEBSITE_OFFER,
            inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
        )
    assert isolated.value.code == "order_not_found"
    order = db.query(NovaMoneyMakerOrder).filter(NovaMoneyMakerOrder.id == "ord-1").one()
    payment = db.query(NovaMoneyMakerPayment).filter(NovaMoneyMakerPayment.order_id == "ord-1").one()
    order.payment_status = "refunded"
    order.status = "refunded"
    payment.status = "refunded"
    db.commit()
    with pytest.raises(Batch2Error) as refunded:
        fulfill_paid_order(
            db,
            "org-b2",
            "ord-1",
            offer_id=WEBSITE_OFFER,
            inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
        )
    assert refunded.value.code == "refunded"


def test_findings_only_website_input_is_refused(db):
    _paid_order(db)
    with pytest.raises(Batch2Error) as refused:
        fulfill_paid_order(
            db,
            "org-b2",
            "ord-1",
            offer_id=WEBSITE_OFFER,
            inputs={"url": "https://example.com", "findings": ["Missing description"]},
        )
    assert refused.value.code == "html_required"


def test_genuine_execution_and_substantive_validation():
    website = build_website_assessment({"url": "https://example.com", "html": INCOMPLETE_HTML})
    sheet = build_spreadsheet_reconciliation(
        {
            "key_field": "id",
            "rows": [{"id": "a", "email": "one@example.com"}, {"id": "a", "email": ""}],
            "duplicate_keys": ["caller-invented"],
        }
    )
    assert website["execution"] == "website_inspection"
    assert "Missing title element" in website["findings"]
    assert sheet["duplicate_keys"] == ["a"]
    assert "caller-invented" not in sheet["duplicate_keys"]


def test_paid_operations_fulfillment_quality_acceptance_and_lifecycle(db):
    _paid_order(db)
    delivered = fulfill_paid_order(
        db,
        "org-b2",
        "ord-1",
        offer_id=WEBSITE_OFFER,
        inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
    )
    duplicate = fulfill_paid_order(
        db,
        "org-b2",
        "ord-1",
        offer_id=WEBSITE_OFFER,
        inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
    )
    with pytest.raises(Batch2Error) as no_evidence:
        accept_delivery(db, "org-b2", "ord-1", accepted=True)
    accepted = accept_delivery(
        db,
        "org-b2",
        "ord-1",
        accepted=True,
        evidence_ref="accept-evidence-1",
    )
    retention = queue_lifecycle_task(db, "org-b2", "ord-1", kind="retention")
    replay = queue_lifecycle_task(db, "org-b2", "ord-1", kind="retention")
    assert delivered["assigned_agent"] == "operations"
    assert delivered["quality"]["passed"] is True
    assert delivered["delivery_class"] == "generated_deliverable"
    assert delivered["generated_deliverable"] is True
    assert delivered["genuine_customer_delivery"] is False
    assert duplicate["duplicate"] is True
    assert no_evidence.value.code == "acceptance_evidence_required"
    assert accepted["customer_accepted"] is True
    assert retention["sent"] is False
    assert replay["duplicate"] is True
    recovered = fulfill_paid_order(
        db,
        "org-b2",
        "ord-1",
        offer_id=WEBSITE_OFFER,
        inputs={"url": "https://example.com", "html": INCOMPLETE_HTML + "<!-- recovered -->"},
        recover=True,
    )
    assert recovered["recovery_count"] >= 1
    _paid_order(db, "ord-sheet", offer_id="proposed_spreadsheet_services_49")
    spreadsheet = fulfill_paid_order(
        db,
        "org-b2",
        "ord-sheet",
        offer_id="proposed_spreadsheet_services_49",
        inputs={"key_field": "id", "rows": [{"id": "1", "email": "a@example.com"}, {"id": "1", "email": ""}]},
    )
    _paid_order(db, "ord-workflow", offer_id="proposed_workflow_assessment_99")
    workflow = fulfill_paid_order(
        db,
        "org-b2",
        "ord-workflow",
        offer_id="proposed_workflow_assessment_99",
        inputs={"steps": ["intake", "owner review", "customer acceptance"], "gaps": ["no owner sign-off"]},
    )
    _paid_order(db, "ord-research", offer_id="research")
    research = fulfill_paid_order(
        db,
        "org-b2",
        "ord-research",
        offer_id="research",
        inputs={"sources": ["https://www.irs.gov/"], "findings": ["Public filing rules only"]},
    )
    assert spreadsheet["deliverable"]["duplicate_keys"] == ["1"]
    assert workflow["quality"]["passed"] is True
    assert research["deliverable"]["kind"] == "research"
    for kind in ("referral", "revision", "renewal"):
        queued = queue_lifecycle_task(db, "org-b2", "ord-1", kind=kind)
        assert queued["sent"] is False


def test_concurrent_fulfillment_is_idempotent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    engine = create_engine(
        f"sqlite:///{tmp_path / 'batch2_concurrent.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    ensure_nova_moneymaker_schema(engine)
    ensure_nova_commercial_revenue_schema(engine)
    Session = sessionmaker(bind=engine)
    setup = Session()
    _paid_order(setup, "ord-concurrent")
    setup.close()

    def _run() -> dict:
        session = Session()
        try:
            return fulfill_paid_order(
                session,
                "org-b2",
                "ord-concurrent",
                offer_id=WEBSITE_OFFER,
                inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
            )
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _run(), range(2)))
    delivered = [row for row in results if row.get("status") == "delivered"]
    assert delivered
    assert any(row.get("duplicate") for row in results) or len({row["id"] for row in delivered}) == 1


def test_vault_rejects_generated_test_delivery(db):
    _paid_order(db, "ord-vault")
    fulfill_paid_order(
        db,
        "org-b2",
        "ord-vault",
        offer_id=WEBSITE_OFFER,
        inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
    )
    accept_delivery(db, "org-b2", "ord-vault", accepted=True, evidence_ref="accept-evidence-vault")
    with pytest.raises(Batch2Error) as rejected:
        admit_past_performance(
            db,
            "org-b2",
            "ord-vault",
            customer_name="Northwind Clinic",
            title="Website assessment",
            evidence_ref="evidence-actual-1",
            verified_by="owner@amicor.test",
            owner_verified=True,
        )
    vault = past_performance_vault(db, "org-b2")
    finance = financial_report(db, "org-b2")
    recon = reconcile_payments(db, "org-b2")
    assert rejected.value.code in {"genuine_delivery_required", "non_actual_lane_rejected"}
    assert vault["count"] == 0
    assert vault["public_claims"] is False
    assert finance["actual_revenue_cents"] == 0
    assert finance["net_cents"] == 0
    assert finance["test_and_simulated_excluded_from_net"] is True
    assert recon["reconciled"] is True


def test_http_batch2_owner_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import UserContext, get_current_user_context
    from app.core.nova.commercial_revenue.router import router
    from app.core.nova.router import require_nova_access
    from app.db.session import get_db

    monkeypatch.setenv("NOVA_V3_OWNER_EMAILS", "owner@amicor.test")
    engine = create_engine(f"sqlite:///{tmp_path / 'batch2_http.db'}")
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
        organization_id="org-b2-http",
    )
    app.dependency_overrides[get_db] = _db
    client = TestClient(app)
    ready = client.get("/api/nova/commercial-revenue/payment-readiness")
    finance = client.get("/api/nova/commercial-revenue/financial-report")
    vault = client.get("/api/nova/commercial-revenue/past-performance-vault")
    recon = client.get("/api/nova/commercial-revenue/payment-reconciliation")
    assert ready.status_code == 200
    assert ready.json()["live_charges_enabled"] is False
    assert ready.json()["webhook_secret_returned"] is False
    assert finance.status_code == 200
    assert finance.json()["actual_revenue_cents"] == 0
    assert finance.json()["net_cents"] == 0
    assert vault.json()["public_claims"] is False
    assert recon.json()["reconciled"] is True
    assert recon.json()["organization_scoped"] is True
