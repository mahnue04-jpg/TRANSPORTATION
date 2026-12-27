"""Commercial Batch 2 payment readiness, fulfillment, vault, and finance."""

from __future__ import annotations

import json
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
    ingest_signed_webhook,
    past_performance_vault,
    payment_readiness,
    queue_lifecycle_task,
    reconcile_payments,
    record_expense,
)
from app.core.nova.commercial_revenue.deliverables import (
    DeliverableError,
    build_spreadsheet_reconciliation,
    build_website_assessment,
    build_workflow_assessment,
    fetch_public_html,
)
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import NovaMoneyMakerOrder, NovaMoneyMakerPayment
from app.core.nova.moneymaker.payments import stripe_signature_header
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.db.session import Base

INCOMPLETE_HTML = "<html><body><p>Hello</p><img src='logo.png'></body></html>"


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


def _paid_order(db, order_id: str = "ord-1", *, payment_mode: str = "test") -> None:
    db.add(
        NovaMoneyMakerOrder(
            id=order_id,
            organization_id="org-b2",
            offer_id="offer-1",
            prospect_id="prospect-1",
            status="paid",
            payment_status="paid",
            payment_mode=payment_mode,
            amount_cents=2900,
            currency="usd",
            stripe_checkout_session_id=f"cs_{order_id}",
            stripe_payment_intent_id=f"pi_{order_id}",
            created_at="2026-12-18T00:00:00Z",
            updated_at="2026-12-18T00:00:00Z",
        )
    )
    db.add(
        NovaMoneyMakerPayment(
            id=f"pay_{order_id}",
            organization_id="org-b2",
            order_id=order_id,
            status="verified",
            amount_cents=2900,
            currency="usd",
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
    assert "checkout.session.completed" in report["handled_event_types"]


def test_signature_consent_refund_and_webhook_controls(db, monkeypatch: pytest.MonkeyPatch):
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
        session_id = checkout["stripe_checkout_session_id"]
        fake.mark_paid(session_id)
        event = {
            "id": "evt_batch2_checkout_1",
            "object": "event",
            "type": "checkout.session.completed",
            "livemode": False,
            "data": {"object": {"id": session_id}},
        }
        payload = json.dumps(event, separators=(",", ":")).encode("utf-8")
        header = stripe_signature_header(payload, "whsec_batch2_test_only")
        processed = ingest_signed_webhook(db, payload, header)
        replay = ingest_signed_webhook(db, payload, header)
        with pytest.raises(Batch2Error) as bad_sig:
            ingest_signed_webhook(db, payload, "t=1,v1=deadbeef")
        live_event = dict(event)
        live_event["id"] = "evt_batch2_live"
        live_event["livemode"] = True
        live_payload = json.dumps(live_event, separators=(",", ":")).encode("utf-8")
        live_header = stripe_signature_header(live_payload, "whsec_batch2_test_only")
        with pytest.raises(Batch2Error) as live_blocked:
            ingest_signed_webhook(db, live_payload, live_header)
        refund = service.refund_order(org, checkout["id"])
        refund_again = service.refund_order(org, checkout["id"])
        recon = reconcile_payments(db, org)
        assert discovered["automatic_outreach"] is False
        assert processed["duplicate"] is False
        assert processed["signature_verified"] is True
        assert replay["duplicate"] is True
        assert bad_sig.value.code == "invalid_signature"
        assert live_blocked.value.code == "live_stripe_blocked"
        assert refund["status"] == "refunded"
        assert refund_again["duplicate"] is True
        assert recon["duplicate_payment_intents"] == 0
        assert financial_report(db, org)["actual_revenue_cents"] == 0
        assert financial_report(db, org)["net_cents"] == 0
    finally:
        set_stripe_client_override(None)


def test_unpaid_fulfillment_is_refused(db):
    db.add(
        NovaMoneyMakerOrder(
            id="ord-unpaid",
            organization_id="org-b2",
            offer_id="offer-1",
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
            offer_id="proposed_website_assessment_29",
            inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
        )
    assert unpaid.value.code == "unpaid"


def test_deliverable_builders_compute_findings_from_evidence():
    website = build_website_assessment({"url": "https://example.com", "html": INCOMPLETE_HTML})
    sheet = build_spreadsheet_reconciliation(
        {
            "key_field": "id",
            "rows": [
                {"id": "a", "email": "one@example.com"},
                {"id": "a", "email": ""},
                {"id": "b", "email": "two@example.com"},
            ],
        }
    )
    workflow = build_workflow_assessment({"steps": ["intake", "research", "draft"]})
    assert "Missing title element" in website["findings"]
    assert website["fabricated_rankings"] is False
    assert sheet["duplicate_keys"] == ["a"]
    assert sheet["missing_values"]
    assert sheet["cleaned_row_count"] == 2
    assert [row["id"] for row in sheet["cleaned_rows"]] == ["a", "b"]
    assert "email" in sheet["cleaned_csv"] and "id" in sheet["cleaned_csv"]
    assert "one@example.com" in sheet["cleaned_csv"]
    missing_key = build_spreadsheet_reconciliation(
        {"key_field": "id", "rows": [{"id": "", "email": "one@example.com"}]}
    )
    assert missing_key["missing_values"] == ["row 1: missing id"]
    assert "No owner approval step is described" in workflow["gaps"]
    assert workflow["implementation_included"] is False


def test_paid_operations_fulfillment_quality_acceptance_and_lifecycle(db):
    _paid_order(db)
    delivered = fulfill_paid_order(
        db,
        "org-b2",
        "ord-1",
        offer_id="proposed_website_assessment_29",
        inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
    )
    duplicate = fulfill_paid_order(
        db,
        "org-b2",
        "ord-1",
        offer_id="proposed_website_assessment_29",
        inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
    )
    with pytest.raises(Batch2Error) as early_retention:
        queue_lifecycle_task(db, "org-b2", "ord-1", kind="retention")
    accepted = accept_delivery(db, "org-b2", "ord-1", accepted=True)
    accepted_again = accept_delivery(db, "org-b2", "ord-1", accepted=True)
    retention = queue_lifecycle_task(db, "org-b2", "ord-1", kind="retention")
    replay = queue_lifecycle_task(db, "org-b2", "ord-1", kind="retention")
    assert delivered["assigned_agent"] == "operations"
    assert delivered["operations_assignment"]["durable"] is True
    assert delivered["quality"]["passed"] is True
    assert delivered["deliverable"]["source"] == "supplied_html"
    assert duplicate["duplicate"] is True
    assert early_retention.value.code == "acceptance_required"
    assert accepted["customer_accepted"] is True
    assert accepted_again["duplicate"] is True
    assert retention["sent"] is False
    assert replay["duplicate"] is True
    spreadsheet = fulfill_paid_order(
        db,
        "org-b2",
        "ord-1",
        offer_id="proposed_spreadsheet_services_49",
        inputs={
            "key_field": "id",
            "rows": [{"id": "1", "email": "buyer@example.com"}, {"id": "1", "email": ""}],
        },
        recover=True,
    )
    assert spreadsheet["deliverable"]["kind"] == "spreadsheet_reconciliation"
    assert spreadsheet["deliverable"]["duplicate_keys"] == ["1"]
    assert spreadsheet["recovery_count"] >= 1
    _paid_order(db, "ord-workflow")
    workflow = fulfill_paid_order(
        db,
        "org-b2",
        "ord-workflow",
        offer_id="proposed_workflow_assessment_99",
        inputs={"steps": ["intake", "owner review", "customer acceptance"], "gaps": ["no owner sign-off"]},
    )
    _paid_order(db, "ord-research")
    research = fulfill_paid_order(
        db,
        "org-b2",
        "ord-research",
        offer_id="research",
        inputs={"sources": ["https://www.irs.gov/"], "findings": ["Public filing rules only"]},
    )
    assert workflow["quality"]["passed"] is True
    assert research["deliverable"]["kind"] == "research"
    accept_delivery(db, "org-b2", "ord-1", accepted=True)
    for kind in ("referral", "revision", "renewal"):
        queued = queue_lifecycle_task(db, "org-b2", "ord-1", kind=kind)
        assert queued["sent"] is False


def test_failed_quality_enters_recovery(db):
    _paid_order(db, "ord-recover")
    with pytest.raises(Batch2Error) as missing:
        fulfill_paid_order(
            db,
            "org-b2",
            "ord-recover",
            offer_id="proposed_website_assessment_29",
            inputs={"url": "https://example.com"},
        )
    recovered = fulfill_paid_order(
        db,
        "org-b2",
        "ord-recover",
        offer_id="proposed_website_assessment_29",
        inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
        recover=True,
    )
    assert missing.value.code == "html_or_findings_required"
    assert recovered["status"] == "delivered"
    assert recovered["recovery_count"] >= 1


def test_vault_rejects_test_lane_and_finance_records_expenses(db):
    _paid_order(db, "ord-vault", payment_mode="test")
    fulfill_paid_order(
        db,
        "org-b2",
        "ord-vault",
        offer_id="research",
        inputs={"sources": ["https://www.irs.gov/"]},
    )
    accept_delivery(db, "org-b2", "ord-vault", accepted=True)
    with pytest.raises(Batch2Error) as rejected:
        admit_past_performance(
            db,
            "org-b2",
            "ord-vault",
            customer_name="Northwind Clinic",
            title="Research brief",
            evidence_ref="evidence-actual-1",
            verified_by="owner@amicor.test",
            owner_verified=True,
        )
    expense = record_expense(
        db,
        "org-b2",
        amount_cents=400,
        category="research",
        evidence_ref="receipt-1",
        note="Owner-recorded synthetic expense for test isolation",
    )
    duplicate = record_expense(
        db,
        "org-b2",
        amount_cents=400,
        category="research",
        evidence_ref="receipt-1",
    )
    vault = past_performance_vault(db, "org-b2")
    finance = financial_report(db, "org-b2")
    recon = reconcile_payments(db, "org-b2")
    assert rejected.value.code == "non_actual_lane_rejected"
    assert vault["count"] == 0
    assert vault["public_claims"] is False
    assert expense["duplicate"] is False
    assert duplicate["duplicate"] is True
    assert finance["actual_revenue_cents"] == 0
    assert finance["expenses_cents"] == 400
    assert finance["net_cents"] == -400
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
    expense = client.post(
        "/api/nova/commercial-revenue/expenses",
        json={"amount_cents": 250, "category": "ops", "evidence_ref": "http-receipt-1"},
    )
    finance_after = client.get("/api/nova/commercial-revenue/financial-report")
    assert ready.status_code == 200
    assert ready.json()["live_charges_enabled"] is False
    assert ready.json()["webhook_secret_returned"] is False
    assert finance.status_code == 200
    assert finance.json()["actual_revenue_cents"] == 0
    assert vault.json()["public_claims"] is False
    assert recon.json()["reconciled"] is True
    assert expense.status_code == 200
    assert finance_after.json()["expenses_cents"] == 250
    assert finance_after.json()["net_cents"] == -250


def test_actual_refund_is_not_subtracted_twice(db):
    _paid_order(db, "ord-live", payment_mode="LIVE")
    before = financial_report(db, "org-b2")
    payment = db.query(NovaMoneyMakerPayment).filter(NovaMoneyMakerPayment.order_id == "ord-live").one()
    payment.status = "refunded"
    payment.refunded_cents = 2900
    db.commit()
    after = financial_report(db, "org-b2")
    assert before["actual_revenue_cents"] == 2900
    assert before["net_cents"] == 2900
    assert after["actual_revenue_cents"] == 0
    assert after["actual_refunded_cents"] == 2900
    assert after["net_cents"] == 0


def test_commercial_and_work_revenue_expenses_are_both_counted(db):
    from app.core.nova.work_revenue.models import NovaWorkOpportunity
    from app.core.nova.work_revenue.schema_ensure import ensure_work_revenue_schema

    ensure_work_revenue_schema(db.get_bind())
    record_expense(
        db,
        "org-b2",
        amount_cents=400,
        category="research",
        evidence_ref="receipt-combined",
    )
    db.add(
        NovaWorkOpportunity(
            opportunity_id="WR-EXP-1",
            organization_id="org-b2",
            owner_user_id="owner-1",
            company_name="Fictional Expense Co",
            opportunity_title="Owner recorded expense",
            expenses=2.5,
        )
    )
    db.commit()
    finance = financial_report(db, "org-b2")
    assert finance["commercial_expenses_cents"] == 400
    assert finance["work_revenue_expenses_cents"] == 250
    assert finance["expenses_cents"] == 650
    assert finance["net_cents"] == -650
    assert finance["expense_source"] == "commercial_and_work_revenue_owner_recorded_expenses"


def test_failed_recovery_keeps_delivered_status(db):
    _paid_order(db, "ord-keep")
    delivered = fulfill_paid_order(
        db,
        "org-b2",
        "ord-keep",
        offer_id="proposed_website_assessment_29",
        inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
    )
    accepted = accept_delivery(db, "org-b2", "ord-keep", accepted=True)
    with pytest.raises(Batch2Error) as failed:
        fulfill_paid_order(
            db,
            "org-b2",
            "ord-keep",
            offer_id="proposed_website_assessment_29",
            inputs={"url": "https://example.com"},
            recover=True,
        )
    from app.core.nova.commercial_revenue.db_models import NovaCommercialDelivery

    row = db.query(NovaCommercialDelivery).filter(NovaCommercialDelivery.order_id == "ord-keep").one()
    assert delivered["status"] == "delivered"
    assert accepted["customer_accepted"] is True
    assert failed.value.code == "html_or_findings_required"
    assert row.status == "delivered"
    assert row.customer_accepted is True


def test_recovery_retry_limit_applies_without_recover_flag(db):
    _paid_order(db, "ord-limit")
    for _ in range(3):
        with pytest.raises(Batch2Error):
            fulfill_paid_order(
                db,
                "org-b2",
                "ord-limit",
                offer_id="proposed_website_assessment_29",
                inputs={"url": "https://example.com"},
            )
    with pytest.raises(Batch2Error) as limited:
        fulfill_paid_order(
            db,
            "org-b2",
            "ord-limit",
            offer_id="proposed_website_assessment_29",
            inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
        )
    assert limited.value.code == "recovery_limit"


def test_invalid_assessment_port_enters_recovery(db):
    from app.core.nova.commercial_revenue.db_models import NovaCommercialDelivery

    _paid_order(db, "ord-port")
    with pytest.raises(DeliverableError) as bad_port:
        fetch_public_html("https://example.com:abc/")
    with pytest.raises(Batch2Error) as failed:
        fulfill_paid_order(
            db,
            "org-b2",
            "ord-port",
            offer_id="proposed_website_assessment_29",
            inputs={"url": "https://example.com:99999/", "fetch_public_page": True},
        )
    row = db.query(NovaCommercialDelivery).filter(NovaCommercialDelivery.order_id == "ord-port").one()
    assert bad_port.value.code == "url_forbidden"
    assert failed.value.code == "url_forbidden"
    assert row.status == "recovery_required"
    assert row.recovery_count == 1


def test_public_fetch_rejects_private_redirect(monkeypatch: pytest.MonkeyPatch):
    from email.message import EmailMessage
    from urllib.error import HTTPError

    class _RedirectingOpener:
        def open(self, request, timeout=0):
            headers = EmailMessage()
            headers["Location"] = "https://127.0.0.1/secret"
            raise HTTPError(request.full_url, 302, "Found", headers, None)

    monkeypatch.setattr(
        "app.core.nova.commercial_revenue.deliverables.build_opener",
        lambda *_args, **_kwargs: _RedirectingOpener(),
    )
    monkeypatch.setattr(
        "app.core.nova.commercial_revenue.deliverables.socket.getaddrinfo",
        lambda host, port, type=0: [(0, 0, 0, "", ("8.8.8.8", 443))]
        if host == "example.com"
        else [(0, 0, 0, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(DeliverableError) as blocked:
        fetch_public_html("https://example.com/start")
    assert blocked.value.code == "url_forbidden"
