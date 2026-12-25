"""Commercial Batch 3 operations, webhook ingest, expenses, vault, and SSRF."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.nova.commercial_revenue.batch2 import (
    Batch2Error,
    accept_delivery,
    admit_past_performance,
    financial_report,
    fulfill_paid_order,
    ingest_signed_webhook,
    past_performance_vault,
    record_expense,
)
from app.core.nova.commercial_revenue.deliverables import DeliverableError, _https_url, fetch_public_html
from app.core.nova.commercial_revenue.ops import CommercialOpsError, run_ops_window, set_emergency_stop
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import NovaMoneyMakerOrder, NovaMoneyMakerPayment, NovaMoneyMakerProspect
from app.core.nova.moneymaker.payments import stripe_signature_header
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.db.session import Base

INCOMPLETE_HTML = "<html><body><p>Hello</p><img src='logo.png'></body></html>"
WEBSITE_OFFER = "proposed_website_assessment_29"


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("STRIPE_MONEYMAKER_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path / 'batch3.db'}")
    Base.metadata.create_all(bind=engine)
    ensure_nova_moneymaker_schema(engine)
    ensure_nova_commercial_revenue_schema(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def _paid_order(db, order_id: str, *, payment_mode: str = "test", prospect_id: str = "prospect-1") -> None:
    db.add(
        NovaMoneyMakerOrder(
            id=order_id,
            organization_id="org-b3",
            offer_id=WEBSITE_OFFER,
            prospect_id=prospect_id,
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
            organization_id="org-b3",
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


def test_ssrf_rejects_private_loopback_and_non_https():
    with pytest.raises(DeliverableError) as loopback:
        _https_url("https://127.0.0.1/")
    with pytest.raises(DeliverableError) as localhost:
        _https_url("https://localhost/")
    with pytest.raises(DeliverableError) as http_scheme:
        fetch_public_html("http://example.com")
    assert loopback.value.code == "url_forbidden"
    assert localhost.value.code == "url_forbidden"
    assert http_scheme.value.code == "url_required"


def test_ssrf_redirect_handler_rejects_private_target():
    from app.core.nova.commercial_revenue.deliverables import _SafeRedirectHandler

    handler = _SafeRedirectHandler({})
    with pytest.raises(DeliverableError) as redirected:
        handler.redirect_request(None, None, 302, "Found", {}, "https://127.0.0.1/secret")
    assert redirected.value.code == "url_forbidden"


def test_ssrf_rejects_private_dns_and_mapped_addresses(monkeypatch: pytest.MonkeyPatch):
    import socket

    def private_dns(host, port, type=0):  # noqa: A002
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", port))]

    def mapped_dns(host, port, type=0):  # noqa: A002
        return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::ffff:127.0.0.1", port, 0, 0))]

    monkeypatch.setattr(socket, "getaddrinfo", private_dns)
    with pytest.raises(DeliverableError) as private:
        fetch_public_html("https://public-looking.example/")
    monkeypatch.setattr(socket, "getaddrinfo", mapped_dns)
    with pytest.raises(DeliverableError) as mapped:
        fetch_public_html("https://mapped.example/")
    assert private.value.code == "url_forbidden"
    assert mapped.value.code == "url_forbidden"


def test_fetch_pins_validated_address_when_dns_changes(monkeypatch: pytest.MonkeyPatch):
    import socket

    lookups = {"count": 0}
    connected: list[tuple[str, int]] = []

    def changing_dns(host, port, type=0):  # noqa: A002
        lookups["count"] += 1
        address = "8.8.8.8" if lookups["count"] == 1 else "127.0.0.1"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    def capture_connection(target, timeout=None, source_address=None):  # noqa: ANN001
        connected.append((target[0], target[1]))
        raise OSError("stop after pinned connect")

    monkeypatch.setattr(socket, "getaddrinfo", changing_dns)
    monkeypatch.setattr(socket, "create_connection", capture_connection)
    with pytest.raises(DeliverableError) as failed:
        fetch_public_html("https://rebind.example/path")
    assert failed.value.code == "fetch_failed"
    assert connected == [("8.8.8.8", 443)]
    assert lookups["count"] == 1


def test_redirect_rejects_http_and_private_hostname(monkeypatch: pytest.MonkeyPatch):
    import socket

    from app.core.nova.commercial_revenue.deliverables import _SafeRedirectHandler

    def mixed_dns(host, port, type=0):  # noqa: A002
        address = "192.168.10.4" if host == "internal.example" else "8.8.8.8"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    monkeypatch.setattr(socket, "getaddrinfo", mixed_dns)
    handler = _SafeRedirectHandler({})
    with pytest.raises(DeliverableError) as insecure:
        handler.redirect_request(None, None, 302, "Found", {}, "http://example.com/next")
    with pytest.raises(DeliverableError) as private_host:
        handler.redirect_request(None, None, 302, "Found", {}, "https://internal.example/secret")
    assert insecure.value.code == "url_required"
    assert private_host.value.code == "url_forbidden"


def test_signed_webhook_ingest_duplicate_and_invalid_signature(db, monkeypatch: pytest.MonkeyPatch):
    from app.core.nova.moneymaker.payments import reset_fake_client, set_stripe_client_override
    from app.core.nova.moneymaker.service import MoneyMakerService

    monkeypatch.setenv("STRIPE_MONEYMAKER_WEBHOOK_SECRET", "whsec_batch3_test_only")
    fake = reset_fake_client()
    set_stripe_client_override(fake)
    try:
        service = MoneyMakerService(db)
        org = "org-b3"
        service.discover(org)
        prospect = service.qualify(org)["qualified"][0]
        offer = service.prepare_offer(org, prospect["id"])
        service.approve_offer(org, offer["id"])
        service.record_inbound_authorization(org, prospect["id"], consent=True, customer_email=prospect["email"])
        checkout = service.create_checkout(org, offer["id"])
        session_id = checkout["stripe_checkout_session_id"]
        fake.mark_paid(session_id)
        event = {
            "id": "evt_batch3_checkout_1",
            "object": "event",
            "type": "checkout.session.completed",
            "livemode": False,
            "data": {"object": {"id": session_id}},
        }
        payload = json.dumps(event, separators=(",", ":")).encode("utf-8")
        header = stripe_signature_header(payload, "whsec_batch3_test_only")
        processed = ingest_signed_webhook(db, payload, header)
        replay = ingest_signed_webhook(db, payload, header)
        with pytest.raises(Batch2Error) as bad:
            ingest_signed_webhook(db, payload, "t=1,v1=deadbeef")
        assert processed["duplicate"] is False
        assert processed["signature_verified"] is True
        assert replay["duplicate"] is True
        assert bad.value.code == "invalid_signature"
    finally:
        set_stripe_client_override(None)


def test_expense_reporting_and_actual_vault_admission(db):
    db.add(
        NovaMoneyMakerProspect(
            id="prospect-actual",
            organization_id="org-b3",
            growth_prospect_id="growth-actual",
            name="Northwind Buyer",
            email="buyer@northwind.example",
            company="Northwind Clinic",
            locality="MN",
            contact_role="purchasing",
            public_source_url="https://example.com/northwind",
            status="authorized",
            qualification_json="{}",
            customer_authorized=True,
            consent_kind="genuine",
            created_at="2026-12-18T00:00:00Z",
            updated_at="2026-12-18T00:00:00Z",
        )
    )
    db.commit()
    _paid_order(db, "ord-actual", payment_mode="live", prospect_id="prospect-actual")
    delivered = fulfill_paid_order(
        db,
        "org-b3",
        "ord-actual",
        offer_id=WEBSITE_OFFER,
        inputs={"url": "https://example.com", "html": INCOMPLETE_HTML},
    )
    accept_delivery(db, "org-b3", "ord-actual", accepted=True, evidence_ref="accept-actual-1")
    admitted = admit_past_performance(
        db,
        "org-b3",
        "ord-actual",
        customer_name="Northwind Clinic",
        title="Website assessment",
        evidence_ref="evidence-actual-99",
        verified_by="owner@amicor.test",
        owner_verified=True,
    )
    expense = record_expense(
        db,
        "org-b3",
        amount_cents=500,
        category="ops",
        evidence_ref="receipt-b3-1",
    )
    duplicate = record_expense(
        db,
        "org-b3",
        amount_cents=500,
        category="ops",
        evidence_ref="receipt-b3-1",
    )
    vault = past_performance_vault(db, "org-b3")
    finance = financial_report(db, "org-b3")
    assert delivered["genuine_customer_delivery"] is True
    assert admitted["vault"] is True
    assert vault["count"] == 1
    assert expense["duplicate"] is False
    assert duplicate["duplicate"] is True
    assert finance["actual_revenue_cents"] == 2900
    assert finance["expenses_cents"] == 500
    assert finance["net_cents"] == 2400
    with pytest.raises(Batch2Error) as conflict:
        record_expense(
            db,
            "org-b3",
            amount_cents=700,
            category="ops",
            evidence_ref="receipt-b3-1",
        )
    assert conflict.value.code == "expense_evidence_conflict"


def test_refund_is_not_subtracted_twice_and_fallback_expense_count_matches(db):
    from app.core.nova.work_revenue.models import NovaWorkOpportunity
    from app.db.session import Base

    Base.metadata.create_all(bind=db.get_bind(), tables=[NovaWorkOpportunity.__table__])

    _paid_order(db, "ord-refund-net", payment_mode="live")
    payment = db.query(NovaMoneyMakerPayment).filter(NovaMoneyMakerPayment.order_id == "ord-refund-net").one()
    payment.status = "refunded"
    payment.refunded_cents = 2900
    db.add(
        NovaWorkOpportunity(
            opportunity_id="opp-b3-expense",
            organization_id="org-b3",
            owner_user_id="owner-b3",
            company_name="Northwind Clinic",
            opportunity_title="Website assessment",
            expenses=5.0,
        )
    )
    db.commit()
    finance = financial_report(db, "org-b3")
    assert finance["actual_revenue_cents"] == 0
    assert finance["actual_refunded_cents"] == 2900
    assert finance["expenses_cents"] == 500
    assert finance["expense_count"] == 1
    assert finance["net_cents"] == -500


def test_recovery_limit_applies_without_recover_flag(db):
    _paid_order(db, "ord-recover-limit")
    for _ in range(3):
        with pytest.raises(Batch2Error):
            fulfill_paid_order(
                db,
                "org-b3",
                "ord-recover-limit",
                offer_id=WEBSITE_OFFER,
                inputs={},
            )
    with pytest.raises(Batch2Error) as limited:
        fulfill_paid_order(
            db,
            "org-b3",
            "ord-recover-limit",
            offer_id=WEBSITE_OFFER,
            inputs={},
        )
    assert limited.value.code == "recovery_limit"


def test_ops_window_idempotency_recovery_and_emergency_stop(db):
    _paid_order(db, "ord-ops")
    first = run_ops_window(db, "org-b3", window_key="cow_test_1")
    second = run_ops_window(db, "org-b3", window_key="cow_test_1")
    failed = run_ops_window(db, "org-b3", window_key="cow_test_fail", fail_for_tests=True)
    recovered = run_ops_window(db, "org-b3", window_key="cow_test_fail")
    set_emergency_stop(db, "org-b3", stopped=True)
    with pytest.raises(CommercialOpsError) as stopped:
        run_ops_window(db, "org-b3", window_key="cow_test_stop")
    assert first["status"] == "succeeded"
    assert "ord-ops" in first["paid_verified_awaiting_inputs"]
    assert first["automatic_outreach"] is False
    assert second["duplicate"] is True
    assert failed["recovered_pending"] is True
    assert recovered["status"] == "succeeded"
    assert recovered["attempts"] == 2
    assert stopped.value.code == "emergency_stop"
