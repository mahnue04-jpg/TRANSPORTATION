"""Integration: CRM lifecycle, widget→conversation, workflow dry-run, booking concurrency."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ["NOVA_GROWTH_AGENT_DEMO_MODE"] = "true"

from app.core.nova.growth_agent.demo import run_synthetic_demo
from app.core.nova.growth_agent.errors import ConsentRequiredError, DoubleBookError
from app.core.nova.growth_agent.models import GaContact, GaDeliveryAttempt
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService
from app.db.session import Base


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    ensure_growth_agent_schema(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def _activate(svc: GrowthAgentService, org: str, owner: str = "owner-1"):
    return svc.upsert_profile(
        org,
        owner,
        {
            "business_name": "Test Biz",
            "website": "https://test.example",
            "timezone": "America/Chicago",
            "operating_hours": {"mon_fri": "09:00-17:00"},
            "services": [{"code": "consult", "name": "Consult", "duration_minutes": 30}],
            "faqs": [
                {
                    "id": "faq_hours",
                    "question": "What are your hours?",
                    "keywords": ["hours"],
                    "answer": "Mon–Fri 9–5.",
                }
            ],
            "contact_email": "owner@test.example",
            "handoff_phone": "+15555550123",
            "escalation_settings": {"handoff_on_unknown": True},
        },
        activate=True,
    )


def test_crm_lifecycle_and_widget_flow(db):
    svc = GrowthAgentService(db)
    org = "org-int-1"
    _activate(svc, org)
    widget = svc.create_widget_installation(org, domain="test.example")
    with pytest.raises(ConsentRequiredError):
        svc.widget_chat(
            token=widget["token"],
            origin="https://test.example",
            message="Hello",
            visitor_email="lead@example.com",
            visitor_name="Lead",
            consent_transactional=False,
            consent_marketing=False,
        )
    chat = svc.widget_chat(
        token=widget["token"],
        origin="https://test.example",
        message="What are your hours?",
        visitor_email="lead@example.com",
        visitor_name="Lead",
        consent_transactional=True,
        consent_marketing=False,
    )
    assert chat["grounded"] is True
    assert chat["ai_disclosed"] is True
    leads = svc.list_leads(org)
    assert len(leads) == 1
    updated = svc.update_lead(org, chat["contact_id"], lead_state="contacted", notes="Called")
    assert updated["lead_state"] == "contacted"
    conv = svc.get_conversation(org, chat["conversation_id"])
    assert any(m["role"] == "assistant" for m in conv["messages"])


def test_workflow_dry_run_mock_delivery_and_opt_out(db):
    svc = GrowthAgentService(db)
    org = "org-int-2"
    _activate(svc, org)
    contact = svc._upsert_contact(
        org,
        name="Pat",
        email="pat@example.com",
        consent_transactional=True,
        consent_marketing=True,
        channel="email",
        source="test",
    )
    db.commit()
    preview = svc.preview_workflow(org, workflow_code="inquiry_ack", contact_id=contact.id)
    result = svc.approve_and_execute_workflow(
        org,
        run_id=preview["run_id"],
        dry_run=True,
        idempotency_key="wf-1",
    )
    assert result["live_send"] is False
    assert any(a["status"] == "sent_mock" for a in result["attempts"])

    # replay idempotent
    result2 = svc.approve_and_execute_workflow(
        org,
        run_id=preview["run_id"],
        dry_run=True,
        idempotency_key="wf-1",
    )
    assert result2["run_id"] == result["run_id"]

    svc.record_consent(
        org,
        contact_id=contact.id,
        channel="email",
        purpose="marketing",
        status="opted_out",
        collection_source="test_stop",
        actor_user_id="owner-1",
    )
    mkt = svc.preview_workflow(org, workflow_code="post_service_followup", contact_id=contact.id)
    suppressed = svc.approve_and_execute_workflow(
        org,
        run_id=mkt["run_id"],
        dry_run=True,
        idempotency_key="wf-mkt",
    )
    assert suppressed["status"] == "suppressed" or any(
        a.get("status") == "suppressed" for a in suppressed["attempts"]
    )


def test_booking_concurrency_no_double_book(tmp_path):
    # File-backed SQLite so concurrent sessions are serialized safely (StaticPool is not).
    db_path = tmp_path / "booking_concurrency.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    ensure_growth_agent_schema(bind=engine)
    SessionFactory = sessionmaker(bind=engine, expire_on_commit=False)
    db = SessionFactory()
    try:
        svc = GrowthAgentService(db)
        org = "org-int-3"
        _activate(svc, org)
        contact = svc._upsert_contact(
            org,
            name="Sam",
            email="sam@example.com",
            consent_transactional=True,
            channel="email",
            source="test",
        )
        db.commit()
        day = None
        for offset in range(1, 10):
            candidate = datetime.now(timezone.utc) + timedelta(days=offset)
            if candidate.weekday() < 5:
                day = candidate.strftime("%Y-%m-%d")
                break
        availability = svc.list_availability(org, service_code="consult", day=day)
        assert availability["slots"]
        slot = availability["slots"][0]["starts_at_utc"]
        contact_id = contact.id
    finally:
        db.close()

    def attempt(i: int):
        local_db = SessionFactory()
        try:
            local = GrowthAgentService(local_db)
            out = local.book_appointment(
                org,
                contact_id=contact_id,
                service_code="consult",
                starts_at_utc=slot,
                idempotency_key=f"concurrent-{i}",
            )
            return ("ok", out["id"], f"concurrent-{i}")
        except DoubleBookError:
            return ("double", None, f"concurrent-{i}")
        except Exception as exc:  # noqa: BLE001
            return ("err", str(exc), f"concurrent-{i}")
        finally:
            local_db.close()

    results = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt, i) for i in range(2)]
        for fut in as_completed(futures):
            results.append(fut.result())

    oks = [r for r in results if r[0] == "ok"]
    doubles = [r for r in results if r[0] == "double"]
    errs = [r for r in results if r[0] == "err"]
    assert not errs, errs
    assert len(oks) == 1, results
    assert len(doubles) == 1, results

    winner_id, winner_key = oks[0][1], oks[0][2]
    verify = SessionFactory()
    try:
        svc = GrowthAgentService(verify)
        again = svc.book_appointment(
            org,
            contact_id=contact_id,
            service_code="consult",
            starts_at_utc=slot,
            idempotency_key=winner_key,
        )
        assert again["id"] == winner_id
        with pytest.raises(DoubleBookError):
            svc.book_appointment(
                org,
                contact_id=contact_id,
                service_code="consult",
                starts_at_utc=slot,
                idempotency_key="concurrent-fresh-key",
            )
    finally:
        verify.close()


def test_cancel_rebook_and_reschedule(db):
    svc = GrowthAgentService(db)
    org = "org-int-4"
    _activate(svc, org)
    contact = svc._upsert_contact(
        org,
        name="Jamie",
        email="jamie@example.com",
        consent_transactional=True,
        channel="email",
        source="test",
    )
    db.commit()
    day = None
    for offset in range(1, 10):
        candidate = datetime.now(timezone.utc) + timedelta(days=offset)
        if candidate.weekday() < 5:
            day = candidate.strftime("%Y-%m-%d")
            break
    availability = svc.list_availability(org, service_code="consult", day=day)
    assert len(availability["slots"]) >= 2
    slot_a = availability["slots"][0]["starts_at_utc"]
    slot_b = availability["slots"][1]["starts_at_utc"]

    booked = svc.book_appointment(
        org,
        contact_id=contact.id,
        service_code="consult",
        starts_at_utc=slot_a,
        idempotency_key="book-a",
    )
    cancelled = svc.cancel_appointment(org, booked["id"], actor_user_id="owner-1")
    assert cancelled["status"] == "cancelled"

    rebooked = svc.book_appointment(
        org,
        contact_id=contact.id,
        service_code="consult",
        starts_at_utc=slot_a,
        idempotency_key="book-a-again",
    )
    assert rebooked["status"] == "confirmed"
    assert rebooked["id"] == booked["id"]

    moved = svc.reschedule_appointment(
        org,
        rebooked["id"],
        starts_at_utc=slot_b,
        idempotency_key="resched-1",
        actor_user_id="owner-1",
    )
    assert moved["status"] == "rescheduled"
    assert moved["starts_at_utc"] == slot_b
    replay = svc.reschedule_appointment(
        org,
        rebooked["id"],
        starts_at_utc=slot_b,
        idempotency_key="resched-1",
        actor_user_id="owner-1",
    )
    assert replay["id"] == moved["id"]


def test_synthetic_demo_end_to_end(db):
    report = run_synthetic_demo(db, organization_id="org-demo", owner_user_id="owner-demo")
    assert report["label"].startswith("SYNTHETIC")
    assert report["booking_idempotent_replay"] is True
    assert report["chat"]["duplicate_contact_reused"] is True
    assert report["crm_edit"]["lead_state"] == "qualified"
    assert report["cancel_rebook"]["cancelled_status"] == "cancelled"
    assert report["cancel_rebook"]["reused_same_row"] is True
    assert report["reschedule"]["status"] == "rescheduled"
    assert report["restart_recovery"]["recovered_count"] >= 1
    assert report["marketing_suppressed"]["status"] == "suppressed" or any(
        a.get("status") == "suppressed" for a in report["marketing_suppressed"]["attempts"]
    )
    assert report["export_includes"]["appointments"] >= 1
    assert report["export_includes"]["consent_records"] >= 1
    assert report["double_book_blocked"] in {"DOUBLE_BOOK", "IntegrityError"} or report["double_book_blocked"]
    assert report["handoff"]["handler"] == "human"
    assert report["analytics"]["is_attribution"] is False
    assert report["analytics"]["booked_appointments"] >= 1
    assert report["health"]["live_flags"]["sms"] is False


def test_restart_recovery_reclaims_queued_delivery(db):
    svc = GrowthAgentService(db)
    org = "org-recover"
    _activate(svc, org)
    contact = svc._upsert_contact(
        org,
        name="Riley",
        email="riley@example.com",
        consent_transactional=True,
        consent_marketing=True,
        channel="email",
        source="test",
    )
    db.commit()
    preview = svc.preview_workflow(org, workflow_code="inquiry_ack", contact_id=contact.id)
    queued = GaDeliveryAttempt(
        id="queued-attempt-1",
        organization_id=org,
        workflow_run_id=preview["run_id"],
        channel="email",
        provider="mock",
        status="queued",
        idempotency_key=f"{preview['run_id']}:ack:email",
        cost_estimate_usd=0.0,
        attempt_number=1,
        payload_redacted_json={},
    )
    db.add(queued)
    db.commit()
    recovered = svc.recover_pending_deliveries(org, actor_user_id="owner-1")
    assert recovered["recovered_count"] == 1
    assert recovered["attempts"][0]["status"] == "sent_mock"
    assert recovered["live_send"] is False


def test_channel_opt_out_without_blanket_dnc(db):
    svc = GrowthAgentService(db)
    org = "org-optout"
    _activate(svc, org)
    contact = svc._upsert_contact(
        org,
        name="Casey",
        email="casey@example.com",
        consent_transactional=True,
        consent_marketing=True,
        channel="email",
        source="test",
    )
    db.commit()
    svc.record_consent(
        org,
        contact_id=contact.id,
        channel="email",
        purpose="marketing",
        status="opted_out",
        collection_source="owner_opt_out",
        actor_user_id="owner-1",
    )
    refreshed = svc._org_query(GaContact, org).filter_by(id=contact.id).one()
    assert refreshed.do_not_contact is False
    mkt = svc.preview_workflow(org, workflow_code="post_service_followup", contact_id=contact.id)
    suppressed = svc.approve_and_execute_workflow(
        org,
        run_id=mkt["run_id"],
        dry_run=True,
        idempotency_key="optout-mkt",
    )
    assert suppressed["status"] == "suppressed" or any(
        a.get("status") == "suppressed" for a in suppressed["attempts"]
    )
    # Transactional ack still allowed after channel marketing opt-out
    ack = svc.preview_workflow(org, workflow_code="inquiry_ack", contact_id=contact.id)
    executed = svc.approve_and_execute_workflow(
        org,
        run_id=ack["run_id"],
        dry_run=True,
        idempotency_key="optout-ack",
    )
    assert executed["status"] == "completed"
    assert any(a.get("status") == "sent_mock" for a in executed["attempts"])


def test_cross_tenant_query_isolation(db):
    svc = GrowthAgentService(db)
    _activate(svc, "org-a")
    _activate(svc, "org-b")
    contact = svc._upsert_contact(
        "org-a",
        name="Only A",
        email="a@example.com",
        consent_transactional=True,
        channel="email",
        source="test",
    )
    db.commit()
    assert svc.list_leads("org-b") == []
    with pytest.raises(Exception):
        svc.get_conversation("org-b", "missing")
    # Contact from A must not appear when listing B
    assert all(l["id"] != contact.id for l in svc.list_leads("org-b"))


def test_operations_scope_consent_isolation_and_no_charge(db, monkeypatch):
    from app.core.nova.growth_agent.customer_access import (
        customer_workspace,
        inquiry_handoff_allowed,
        prepare_supervised_checkout,
    )
    from app.core.nova.growth_agent.errors import CrossTenantError, GrowthAgentError
    from app.core.nova.growth_agent.models import GaAuditEvent

    svc = GrowthAgentService(db)
    org = "org-scope"
    other = "org-scope-other"
    _activate(svc, org)
    _activate(svc, other)
    widget = svc.create_widget_installation(org, domain="scope.example")
    chat = svc.widget_chat(
        token=widget["token"],
        origin="https://scope.example",
        message="What are your hours?",
        visitor_email="scope@example.com",
        visitor_name="Scope",
        consent_transactional=True,
        consent_marketing=True,
    )
    svc.record_consent(
        org,
        contact_id=chat["contact_id"],
        channel="email",
        purpose="marketing",
        status="opted_out",
        collection_source="owner_opt_out",
        actor_user_id="owner-1",
    )
    first = svc.request_operations_scope(
        org,
        chat["conversation_id"],
        package="supervised_intake",
        actor_user_id="owner-1",
    )
    second = svc.request_operations_scope(
        org,
        chat["conversation_id"],
        package="supervised_intake",
        actor_user_id="owner-1",
    )
    assert first["charge"] is False and first["duplicate"] is False
    assert second["duplicate"] is True
    assert second["audit_id"] == first["audit_id"]
    assert second["charge"] is False
    with pytest.raises(GrowthAgentError) as missing:
        svc.request_operations_scope(
            other,
            chat["conversation_id"],
            package="supervised_intake",
            actor_user_id="owner-1",
        )
    assert missing.value.code == "NOT_FOUND"
    assert db.query(GaAuditEvent).filter_by(organization_id=other, action="operations.scope_requested").count() == 0
    svc.record_consent(
        org,
        contact_id=chat["contact_id"],
        channel="email",
        purpose="transactional",
        status="opted_out",
        collection_source="owner_opt_out",
        actor_user_id="owner-1",
    )
    with pytest.raises(GrowthAgentError) as opted_out:
        svc.request_operations_scope(
            org,
            chat["conversation_id"],
            package="supervised_intake",
            actor_user_id="owner-1",
        )
    assert opted_out.value.code == "CONSENT_REQUIRED"
    workspace = customer_workspace(org, None)
    assert workspace["entitled"] is False
    assert workspace["charge"] is False
    assert workspace["sales_enabled"] is False
    with pytest.raises(CrossTenantError):
        customer_workspace(org, other)
    monkeypatch.setenv("NOVA_GROWTH_CUSTOMER_SALES_ENABLED", "true")
    checkout = prepare_supervised_checkout()
    assert checkout["stripe_called"] is False
    assert checkout["charge"] is False
    assert checkout["amount_cents"] == 7900
    assert checkout["url"] is None
    assert inquiry_handoff_allowed(
        consent=True, is_synthetic=False, synthetic_enabled=False, customer_enabled=True
    ) is True
    assert inquiry_handoff_allowed(
        consent=False, is_synthetic=False, synthetic_enabled=True, customer_enabled=True
    ) is False


def test_supervised_subscription_inquiry_and_scope_stay_separated(db):
    from app.core.nova.growth_agent.customer_access import customer_workspace
    from app.core.nova.growth_agent.errors import GrowthAgentError
    from app.core.nova.growth_agent.models import GaAuditEvent
    from app.core.nova.growth_agent.supervised_billing import SupervisedCommercial, stripe_submission_allowed
    from app.core.nova.growth_agent.website_inquiries import (
        dismiss_website_inquiry,
        review_website_inquiry,
        website_inquiries,
    )
    from app.auth import UserContext

    assert stripe_submission_allowed() is False
    commercial = SupervisedCommercial(db)
    org = "org-billing"
    other = "org-billing-other"
    prepared = commercial.prepare_checkout(org, "customer-1")
    again = commercial.prepare_checkout(org, "customer-1")
    assert prepared["stripe_called"] is False and prepared["charge"] is False
    assert prepared["amount_cents"] == 7900 and prepared["url"] is None
    assert again["duplicate"] is True and again["checkout_id"] == prepared["checkout_id"]
    assert commercial.latest(other) is None
    with pytest.raises(GrowthAgentError) as unpaid:
        commercial.activate(org, "customer-1")
    assert unpaid.value.code == "PAYMENT_REQUIRED"
    session = {
        "id": "cs_test_growth79",
        "livemode": False,
        "mode": "subscription",
        "currency": "usd",
        "amount_total": 7900,
        "payment_status": "paid",
        "customer": "cus_growth_test",
        "subscription": {"id": "sub_growth_test", "customer": "cus_growth_test"},
        "metadata": {
            "nova_product": "nova_growth_supervised_intake",
            "nova_growth_package": "supervised_intake",
            "organization_id": org,
            "trial_days": "0",
        },
    }
    active = commercial.apply_checkout_session(org, session, actor_user_id="customer-1", event_id="evt_growth_paid")
    assert active["status"] == "active" and active["paid"] is True and active["charge"] is False
    duplicate_payment = commercial.apply_checkout_session(
        org, session, actor_user_id="customer-1", event_id="evt_growth_paid"
    )
    assert duplicate_payment["duplicate"] is True
    workspace = customer_workspace(org, None, active)
    assert workspace["entitled"] is True
    assert workspace["paid"] is True
    assert workspace["monthly_price_usd"] == 79
    assert customer_workspace(other, None)["entitled"] is False
    with pytest.raises(GrowthAgentError):
        commercial.apply_checkout_session(other, session, actor_user_id="customer-1", event_id="evt_growth_other")
    failed = {
        **session,
        "id": "cs_test_growth_fail",
        "payment_status": "unpaid",
        "customer": "cus_growth_failed",
        "subscription": {"id": "sub_growth_failed"},
        "metadata": {**session["metadata"], "organization_id": other},
    }
    commercial.prepare_checkout(other, "customer-2")
    failed_result = commercial.apply_checkout_session(
        other, failed, actor_user_id="customer-2", event_id="evt_growth_failed"
    )
    assert failed_result["status"] == "payment_failed" and failed_result["paid"] is False
    refunded = commercial.apply_webhook({
        "id": "evt_growth_refund",
        "type": "charge.refunded",
        "livemode": False,
        "data": {"object": {"customer": "cus_growth_test", "refunded": True, "amount_refunded": 7900, "livemode": False}},
    })
    assert refunded["result"] == "refunded" and refunded["duplicate"] is False
    assert commercial.apply_webhook({
        "id": "evt_growth_refund",
        "type": "charge.refunded",
        "livemode": False,
        "data": {"object": {"customer": "cus_growth_test", "refunded": True, "amount_refunded": 7900, "livemode": False}},
    })["duplicate"] is True
    assert customer_workspace(org, None, commercial.public_row(commercial.latest(org), duplicate=False))["entitled"] is False
    with pytest.raises(GrowthAgentError):
        commercial.apply_webhook({"id": "evt_live", "type": "checkout.session.completed", "livemode": True, "data": {"object": {}}})

    owner = UserContext(user_id="owner-1", email="owner@example.invalid", role="admin", organization_id=org)
    other_owner = UserContext(user_id="owner-2", email="other@example.invalid", role="admin", organization_id=other)
    from app.core.nova.growth_agent.website_inquiries import InquiryHandoff, InquiryReview

    first = review_website_inquiry(
        InquiryReview(source_key="lead:AMQ-SUPERVISED", name="Ada", consent=True, is_synthetic=True),
        owner,
        db,
    )
    duplicate = review_website_inquiry(
        InquiryReview(source_key="lead:AMQ-SUPERVISED", name="Ada", consent=False, is_synthetic=True),
        owner,
        db,
    )
    assert first["duplicate"] is False and first["consent"] is True
    assert duplicate["duplicate"] is True and duplicate["consent"] is True
    visible = website_inquiries(None, owner, None, db)
    hidden = website_inquiries(None, other_owner, None, db)
    assert visible["state"] == "available"
    assert visible["inquiries"][0]["source_key"] == "lead:AMQ-SUPERVISED"
    assert hidden["state"] == "unavailable"
    dismiss_website_inquiry(InquiryHandoff(source_key="lead:AMQ-SUPERVISED"), owner, db)
    assert website_inquiries(None, owner, None, db)["state"] == "unavailable"

    svc = GrowthAgentService(db)
    _activate(svc, org)
    widget = svc.create_widget_installation(org, domain="billing.example")
    chat = svc.widget_chat(
        token=widget["token"],
        origin="https://billing.example",
        message="What are your hours?",
        visitor_email="billing@example.com",
        visitor_name="Billing",
        consent_transactional=True,
        consent_marketing=False,
    )
    scope = svc.request_operations_scope(
        org,
        chat["conversation_id"],
        package="supervised_intake",
        actor_user_id="owner-1",
    )
    assert scope["charge"] is False
    assert db.query(GaAuditEvent).filter_by(organization_id=other, action="operations.scope_requested").count() == 0


def test_growth_checkout_uses_current_stripe_client(monkeypatch):
    from app.core.nova.growth_agent.supervised_billing import SupervisedCommercial

    calls = {}

    class Sessions:
        def create(self, params, options=None):
            calls["params"] = params
            calls["options"] = options
            return type("Session", (), {
                "id": "cs_test_growth",
                "url": "https://checkout.stripe.com/c/pay/cs_test_growth",
            })()

        def retrieve(self, session_id, params=None):
            calls["retrieve"] = (session_id, params)
            return {"id": session_id}

    class Subscriptions:
        def cancel(self, subscription_id, params=None, options=None):
            calls["cancel"] = subscription_id

    class V1:
        def __init__(self):
            self.checkout = type("Checkout", (), {"sessions": Sessions()})()
            self.subscriptions = Subscriptions()

    class Client:
        def __init__(self, key):
            calls["key_class"] = "test" if str(key).startswith("sk_test_") else "other"
            self.v1 = V1()

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_growth_client")
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "false")
    monkeypatch.setenv("NOVA_GROWTH_CUSTOMER_SALES_ENABLED", "false")
    monkeypatch.setenv("NOVA_GROWTH_SUPERVISED_PRICE_ID", "price_test_growth")
    monkeypatch.setattr("stripe.StripeClient", Client)
    billing = SupervisedCommercial.__new__(SupervisedCommercial)
    created = billing._create_test_session(
        {"mode": "subscription", "line_items": [{"price": "price_test", "quantity": 1}]},
        "checkout-1",
    )
    billing._retrieve_test_session("cs_test_growth")
    billing._cancel_test_subscription(type("Row", (), {"stripe_subscription_id": "sub_test_growth"})())
    assert created == {"id": "cs_test_growth", "url": "https://checkout.stripe.com/c/pay/cs_test_growth"}
    assert calls["options"]["idempotency_key"] == "growth-checkout-1"
    assert calls["params"]["mode"] == "subscription"
    assert calls["retrieve"][0] == "cs_test_growth"
    assert calls["cancel"] == "sub_test_growth"
    assert calls["key_class"] == "test"


def test_analytics_and_diagnostics_ignore_unmigrated_delivery_columns(db):
    svc = GrowthAgentService(db)
    org = "org-schema-lock"
    _activate(svc, org)
    db.commit()
    db.connection().exec_driver_sql("DROP INDEX IF EXISTS ix_nova_ga_delivery_claim")
    for column in ("available_at", "lease_expires_at", "claimed_at", "claimed_by", "max_attempts"):
        db.connection().exec_driver_sql(f"ALTER TABLE nova_ga_delivery_attempts DROP COLUMN {column}")
    db.commit()
    metrics = svc.analytics(org, days=30)
    assert metrics["delivery_success"] == 0
    assert metrics["delivery_failure_or_suppressed"] == 0
    assert metrics["billed"] is False
    diag = svc.diagnostics(org)
    assert diag["jobs"]["pending_queued_retrying_running"] == 0
    assert diag["jobs"]["sent_mock"] == 0
    assert diag["retention_preview"]["categories"]["delivery_attempts"]["eligible_count"] == 0
