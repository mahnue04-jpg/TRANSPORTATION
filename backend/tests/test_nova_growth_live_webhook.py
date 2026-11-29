"""Live Growth webhook rules on sqlite. Does not call Stripe."""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.nova.growth_agent.customer_access import customer_workspace
from app.core.nova.growth_agent.errors import CrossTenantError, GrowthAgentError
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.supervised_billing import LIVE_PRICE_ID, SupervisedCommercial
from app.db.session import Base


@pytest.fixture()
def commercial():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    ensure_growth_agent_schema(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield SupervisedCommercial(session)
    finally:
        session.close()


def _session(org: str) -> dict:
    return {
        "id": "cs_live_growth",
        "livemode": True,
        "mode": "subscription",
        "currency": "usd",
        "amount_total": 7900,
        "payment_status": "paid",
        "customer": "cus_growth_live",
        "subscription": {"id": "sub_growth_live", "customer": "cus_growth_live"},
        "metadata": {
            "nova_product": "nova_growth_supervised_intake",
            "nova_growth_package": "supervised_intake",
            "organization_id": org,
            "stripe_price_id": LIVE_PRICE_ID,
            "trial_days": "0",
        },
    }


def test_live_growth_lifecycle_rejects_operations_events(commercial):
    org = "org-live"
    other = "org-other"
    commercial.prepare_checkout(org, "user-1")
    activated = commercial.apply_webhook({
        "id": "evt_live_paid",
        "type": "checkout.session.completed",
        "livemode": True,
        "data": {"object": _session(org)},
    })
    assert activated["result"] == "active" and activated["paid"] is True and activated["charge"] is False
    workspace = customer_workspace(org, None, commercial.public_row(commercial.latest(org), duplicate=False))
    assert workspace["entitled"] is True and workspace["sales_enabled"] is False
    assert workspace["stripe_price_id"] == LIVE_PRICE_ID
    assert customer_workspace(other, None)["entitled"] is False
    duplicate = commercial.apply_webhook({
        "id": "evt_live_paid",
        "type": "checkout.session.completed",
        "livemode": True,
        "data": {"object": _session(org)},
    })
    assert duplicate["duplicate"] is True
    renewed = commercial.apply_webhook({
        "id": "evt_live_renew",
        "type": "invoice.paid",
        "livemode": True,
        "data": {"object": {"subscription": "sub_growth_live", "amount_paid": 7900, "livemode": True}},
    })
    assert renewed["result"] == "renewed"
    failed = commercial.apply_webhook({
        "id": "evt_live_fail",
        "type": "invoice.payment_failed",
        "livemode": True,
        "data": {"object": {"subscription": "sub_growth_live", "livemode": True}},
    })
    assert failed["result"] == "payment_failed"
    commercial.apply_webhook({
        "id": "evt_live_restore",
        "type": "invoice.paid",
        "livemode": True,
        "data": {"object": {"subscription": "sub_growth_live", "amount_paid": 7900, "livemode": True}},
    })
    canceled = commercial.apply_webhook({
        "id": "evt_live_cancel",
        "type": "customer.subscription.deleted",
        "livemode": True,
        "data": {"object": {
            "id": "sub_growth_live",
            "livemode": True,
            "metadata": {"nova_product": "nova_growth_supervised_intake"},
        }},
    })
    assert canceled["result"] == "canceled"
    commercial.apply_webhook({
        "id": "evt_live_restore_2",
        "type": "invoice.paid",
        "livemode": True,
        "data": {"object": {"subscription": "sub_growth_live", "amount_paid": 7900, "livemode": True}},
    })
    refunded = commercial.apply_webhook({
        "id": "evt_live_refund",
        "type": "charge.refunded",
        "livemode": True,
        "data": {"object": {
            "customer": "cus_growth_live",
            "refunded": True,
            "amount_refunded": 7900,
            "livemode": True,
        }},
    })
    assert refunded["result"] == "refunded"
    assert commercial.latest(org).paid is False
    with pytest.raises(CrossTenantError):
        commercial.apply_checkout_session(other, _session(org), actor_user_id="user-2", event_id="evt_cross_tenant")
    assert commercial.latest(org).paid is False
    with pytest.raises(GrowthAgentError) as rejected:
        commercial.apply_webhook({
            "id": "evt_ops",
            "type": "checkout.session.completed",
            "livemode": True,
            "data": {"object": {
                "id": "cs_live_ops",
                "livemode": True,
                "metadata": {"nova_product": "nova_operations", "organization_id": org},
            }},
        })
    assert rejected.value.code == "LIVE_PAYMENT_REJECTED"
    assert commercial.latest(other) is None
