"""Lifecycle events apply while public sales stay closed. No Stripe network or charges."""
import asyncio
import hashlib
import hmac
import json
import time
from types import SimpleNamespace

from sqlalchemy.sql import operators

from app.core.nova.billing.operations_catalog import LIVE_OPERATIONS_PRICES
from app.core.nova.work_revenue.operations_commercial_mode import (
    resolve_operations_lifecycle_mode,
    resolve_operations_mode,
)
from app.core.nova.work_revenue.operations_customer_delivery import customer_delivery_mode
from app.core.nova.work_revenue.operations_revenue_recording import record_operations_revenue_event
from app.core.nova.work_revenue.operations_authenticated_checkout import public_sales_enabled
from app.modules.marketing import routes
from app.modules.marketing.operations_billing import AGENT_PRODUCT


SECRET = "whsec_lifecycle_synthetic_ci_only"


class LeadDb:
    def __init__(self, leads):
        self.leads = list(leads)
        self.commits = 0

    def query(self, model):
        return LeadQuery(self.leads)

    def commit(self):
        self.commits += 1

    def rollback(self):
        return None


class LeadQuery:
    def __init__(self, leads):
        self.leads = list(leads)

    def filter(self, *conditions):
        selected = []
        for lead in self.leads:
            if all(_matches(lead, condition) for condition in conditions):
                selected.append(lead)
        return LeadQuery(selected)

    def with_for_update(self):
        return self

    def populate_existing(self):
        return self

    def limit(self, count):
        return LeadQuery(self.leads[:count])

    def all(self):
        return list(self.leads)

    def one_or_none(self):
        return self.leads[0] if len(self.leads) == 1 else None


def _matches(lead, condition) -> bool:
    value = getattr(lead, condition.left.key, None)
    if condition.operator == operators.eq:
        return value == condition.right.value
    if condition.operator == operators.in_op:
        return value in condition.right.value
    raise AssertionError(f"unexpected filter {condition.operator}")


class Request:
    def __init__(self, body):
        self.data = body

    async def body(self):
        return self.data


def signed(payload):
    data = json.dumps(payload, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    digest = hmac.new(SECRET.encode(), timestamp.encode() + b"." + data, hashlib.sha256).hexdigest()
    return data, f"t={timestamp},v1={digest}"


def post(db, payload):
    data, signature = signed(payload)
    return asyncio.run(routes.nova_agent_stripe_webhook(Request(data), stripe_signature=signature, db=db))


def _lead(**changes):
    lead = SimpleNamespace(
        id="lead-launch", lead_type="anonymous_operations", service_plan="launch_99",
        payment_status="paid", status="qualified", stripe_checkout_session_id="cs_launch",
        stripe_customer_id="cus_launch", stripe_subscription_id="sub_launch",
        starter_paid_session_id=None, starter_entitlement_state=None,
        starter_payment_intent_id=None,
    )
    for key, value in changes.items():
        setattr(lead, key, value)
    return lead


def _event(event_type, obj, event_id="evt_lifecycle_closed_sales"):
    return {
        "id": event_id, "object": "event", "type": event_type, "livemode": True,
        "data": {"object": obj},
    }


def _production_closed(monkeypatch):
    monkeypatch.setenv("STRIPE_NOVA_AGENT_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "production")
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "true")
    monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED", "false")
    monkeypatch.setenv("NOVA_OPERATIONS_STARTER_BINDING_LIVE_ENABLED", "true")
    monkeypatch.setenv("NOVA_OPERATIONS_SUBSCRIPTION_WEBHOOK_LIVE_ENABLED", "true")
    monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_DELIVERY_LIVE_ENABLED", "true")
    monkeypatch.setattr(routes, "agent_checkout_mode", lambda: "live")
    monkeypatch.setattr(routes, "ensure_marketing_schema", lambda: None)


def test_sales_stay_closed_while_lifecycle_mode_is_live(monkeypatch):
    _production_closed(monkeypatch)
    assert public_sales_enabled() is False
    assert customer_delivery_mode() is None
    assert resolve_operations_mode(
        staging_flags=("NOVA_OPERATIONS_SUBSCRIPTION_WEBHOOK_STAGING_ENABLED",),
        live_flags=("NOVA_OPERATIONS_SUBSCRIPTION_WEBHOOK_LIVE_ENABLED",),
    ) is None
    assert resolve_operations_lifecycle_mode(
        staging_flags=("NOVA_OPERATIONS_SUBSCRIPTION_WEBHOOK_STAGING_ENABLED",),
        live_flags=("NOVA_OPERATIONS_SUBSCRIPTION_WEBHOOK_LIVE_ENABLED",),
    ) == "live"


def test_refund_and_cancellation_apply_without_opening_sales(monkeypatch):
    _production_closed(monkeypatch)
    starter = _lead(
        id="lead-starter", service_plan="starter_49", payment_status="paid",
        stripe_checkout_session_id="cs_starter", starter_paid_session_id="cs_starter",
        stripe_customer_id="cus_starter", stripe_subscription_id=None,
        starter_payment_intent_id="pi_starter", starter_entitlement_state="active",
    )
    launch = _lead()
    business = _lead(
        id="lead-business", service_plan="business_299", stripe_customer_id="cus_business",
        stripe_subscription_id="sub_business", stripe_checkout_session_id="cs_business",
    )
    db = LeadDb([starter, launch, business])
    refund = post(db, _event("charge.refunded", {
        "id": "ch_starter", "payment_intent": "pi_starter", "customer": "cus_starter",
        "amount_refunded": 4900, "livemode": True, "currency": "usd",
    }, event_id="evt_refund_closed"))
    assert refund["result"] == "starter_entitlement_blocked"
    assert starter.starter_entitlement_state == "refunded"
    scheduled = post(db, _event("customer.subscription.updated", {
        "id": "sub_launch", "object": "subscription", "status": "active",
        "customer": "cus_launch", "livemode": True, "cancel_at_period_end": True,
        "metadata": {"nova_product": AGENT_PRODUCT, "nova_agent_plan": "launch_99"},
    }, event_id="evt_schedule_closed"))
    assert scheduled["result"] == "cancel_scheduled"
    assert launch.payment_status == "paid"
    disputed = post(db, _event("charge.dispute.created", {
        "id": "dp_business", "payment_intent": "pi_business", "customer": "cus_business",
        "amount": 29900, "livemode": True, "currency": "usd",
    }, event_id="evt_dispute_closed"))
    assert disputed["result"] == "subscription_access_revoked"
    assert business.payment_status == "disputed"
    cancelled = post(db, _event("customer.subscription.deleted", {
        "id": "sub_launch", "object": "subscription", "status": "canceled",
        "customer": "cus_launch", "livemode": True,
        "metadata": {"nova_product": AGENT_PRODUCT, "nova_agent_plan": "launch_99"},
    }, event_id="evt_cancel_closed"))
    assert cancelled["result"] == "subscription_access_revoked"
    assert launch.payment_status == "canceled"
    replay = post(db, _event("customer.subscription.updated", {
        "id": "sub_launch", "object": "subscription", "status": "active",
        "customer": "cus_launch", "livemode": True, "cancel_at_period_end": False,
        "metadata": {"nova_product": AGENT_PRODUCT, "nova_agent_plan": "launch_99"},
    }, event_id="evt_update_closed"))
    assert replay["result"] == "subscription_update_ignored"
    assert launch.payment_status == "canceled"
    renewal = post(db, _event("invoice.paid", {
        "object": "invoice", "id": "in_renewal_closed", "billing_reason": "subscription_cycle",
        "status": "paid", "currency": "usd", "paid_out_of_band": False,
        "subscription": "sub_launch", "customer": "cus_launch", "livemode": True,
        "amount_paid": 9900,
        "lines": {"has_more": False, "data": [{
            "quantity": 1, "currency": "usd", "amount": 9900, "type": "subscription",
            "subscription": "sub_launch", "proration": False,
            "price": LIVE_OPERATIONS_PRICES["launch_99"],
        }]},
    }, event_id="evt_renewal_webhook"))
    assert renewal["result"] == "renewal_processed"
    assert launch.payment_status == "canceled"
    assert public_sales_enabled() is False
    assert customer_delivery_mode() is None


def test_paid_checkout_cannot_restore_revoked_subscription(monkeypatch):
    _production_closed(monkeypatch)
    launch = _lead(payment_status="canceled")
    db = LeadDb([launch])
    result = post(db, _event("checkout.session.completed", {
        "id": "cs_launch", "customer": "cus_launch", "mode": "subscription",
        "currency": "usd", "amount_total": 9900, "payment_status": "paid",
        "livemode": True, "subscription": "sub_launch",
        "metadata": {
            "nova_product": AGENT_PRODUCT, "nova_agent_plan": "launch_99",
            "nova_agent_lead_id": "lead-launch",
        },
        "client_reference_id": "lead-launch",
    }, event_id="evt_checkout_after_cancel"))
    assert result["result"] == "subscription_access_revoked"
    assert launch.payment_status == "canceled"


def test_renewal_is_recorded_once_and_does_not_restore_access(monkeypatch):
    _production_closed(monkeypatch)
    monkeypatch.setenv("NOVA_OPERATIONS_REVENUE_RECORDING_LIVE_ENABLED", "true")
    launch = _lead(payment_status="canceled")

    class Revenue:
        def __init__(self):
            self.rows = []

        def query(self, model):
            return self

        def filter(self, *args):
            return self

        def first(self):
            return self.rows[0] if self.rows else None

        def add(self, row):
            self.rows.append(row)

    database = Revenue()
    invoice = {
        "object": "invoice", "id": "in_renewal_closed", "billing_reason": "subscription_cycle",
        "status": "paid", "currency": "usd", "paid_out_of_band": False,
        "subscription": "sub_launch", "customer": "cus_launch", "livemode": True,
        "amount_paid": 9900, "payment_status": "paid",
        "lines": {"has_more": False, "data": [{
            "quantity": 1, "currency": "usd", "amount": 9900, "type": "subscription",
            "subscription": "sub_launch", "proration": False,
            "price": LIVE_OPERATIONS_PRICES["launch_99"],
        }]},
    }
    assert record_operations_revenue_event(
        database, event_id="evt_renewal_closed", event_type="invoice.paid",
        lead_id=launch.id, plan="launch_99", obj=invoice, amount_cents=9900, lifecycle=True,
    ) is True
    assert record_operations_revenue_event(
        database, event_id="evt_renewal_closed", event_type="invoice.paid",
        lead_id=launch.id, plan="launch_99", obj=invoice, amount_cents=9900, lifecycle=True,
    ) is False
    assert len(database.rows) == 1
    assert database.rows[0].amount_cents == 9900
    assert launch.payment_status == "canceled"


def test_refund_revenue_is_negative_and_not_duplicated(monkeypatch):
    _production_closed(monkeypatch)
    monkeypatch.setenv("NOVA_OPERATIONS_REVENUE_RECORDING_LIVE_ENABLED", "true")

    class Revenue:
        def __init__(self):
            self.rows = []

        def query(self, model):
            return self

        def filter(self, *args):
            return self

        def first(self):
            return self.rows[0] if self.rows else None

        def add(self, row):
            self.rows.append(row)

    database = Revenue()
    obj = {"id": "ch_refund", "amount_refunded": 4900, "currency": "usd", "customer": "cus_starter"}
    assert record_operations_revenue_event(
        database, event_id="evt_refund_amount", event_type="charge.refunded",
        lead_id="lead-starter", plan="starter_49", obj=obj, lifecycle=True,
    ) is True
    assert record_operations_revenue_event(
        database, event_id="evt_refund_amount", event_type="charge.refunded",
        lead_id="lead-starter", plan="starter_49", obj=obj, lifecycle=True,
    ) is False
    assert database.rows[0].amount_cents == -4900
