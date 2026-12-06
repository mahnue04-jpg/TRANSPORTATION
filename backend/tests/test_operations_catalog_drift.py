"""Fail closed when Operations catalog amounts or allowances drift.

Synthetic only: no Stripe network, no live sales flags, no production writes.
"""
from __future__ import annotations

from app.core.nova.billing.operations_catalog import (
    LIVE_OPERATIONS_AMOUNTS,
    LIVE_OPERATIONS_PACKAGES,
    LIVE_OPERATIONS_PRICES,
    MANAGED_TASK_PACKAGE_KEYS,
    PAID_PACKAGE_KEYS,
    SUBSCRIPTION_PACKAGE_KEYS,
    catalog_is_reconciled,
)
from app.core.nova.work_revenue.operations_authenticated_checkout import (
    AUTHENTICATED_PACKAGES,
)
from app.core.nova.work_revenue.operations_package_allowances import LIMITS
from app.core.nova.work_revenue.operations_supervised_journey import (
    journey_status_snapshot,
    require_payment_entitlement,
)
from app.modules.marketing.operations_billing import AGENT_PLANS


EXPECTED_PRICES = {
    "starter": "price_1UfWpDBCDlIbm4gm7kY4yIva",
    "starter_49": "price_1URDdoBCDlIbm4gmtQqEQgey",
    "launch_99": "price_1UfWrXBCDlIbm4gmsdgH2js5",
    "business_299": "price_1UfWsqBCDlIbm4gm8dVahkxS",
}
EXPECTED_AMOUNTS = {
    "starter": 999,
    "starter_49": 4900,
    "launch_99": 9900,
    "business_299": 29900,
}
EXPECTED_ALLOWANCES = {
    "starter": 0,
    "starter_49": 1,
    "launch_99": 3,
    "business_299": 10,
}


def test_catalog_constants_match_approved_four_package_matrix():
    assert dict(LIVE_OPERATIONS_PRICES) == EXPECTED_PRICES
    assert dict(LIVE_OPERATIONS_AMOUNTS) == EXPECTED_AMOUNTS
    assert catalog_is_reconciled() is True
    assert PAID_PACKAGE_KEYS == tuple(EXPECTED_PRICES)
    assert SUBSCRIPTION_PACKAGE_KEYS == ("starter", "launch_99", "business_299")
    assert MANAGED_TASK_PACKAGE_KEYS == ("starter_49", "launch_99", "business_299")
    for key, spec in LIVE_OPERATIONS_PACKAGES.items():
        assert spec["amount_cents"] == EXPECTED_AMOUNTS[key]
        assert spec["managed_task_allowance"] == EXPECTED_ALLOWANCES[key]


def test_runtime_surfaces_cannot_drift_from_catalog():
    assert set(AUTHENTICATED_PACKAGES) == set(EXPECTED_PRICES)
    for plan, amount in EXPECTED_AMOUNTS.items():
        assert AUTHENTICATED_PACKAGES[plan]["amount_cents"] == amount
    for plan in ("starter_49", "launch_99", "business_299"):
        assert AGENT_PLANS[plan]["amount_cents"] == EXPECTED_AMOUNTS[plan]
    assert LIMITS == {
        plan: allowance
        for plan, allowance in EXPECTED_ALLOWANCES.items()
        if allowance > 0
    }


def test_canceled_or_unpaid_entitlement_blocks_supervised_intake():
    denied = require_payment_entitlement(
        package="launch_99",
        paid=False,
        entitlement_active=False,
        amount_cents=9900,
    )
    assert denied.allowed is False
    assert denied.reason == "payment_or_entitlement_inactive"

    mismatch = require_payment_entitlement(
        package="launch_99",
        paid=True,
        entitlement_active=True,
        amount_cents=1,
    )
    assert mismatch.allowed is False
    assert mismatch.reason == "amount_mismatch"

    ok = require_payment_entitlement(
        package="launch_99",
        paid=True,
        entitlement_active=True,
        amount_cents=9900,
    )
    assert ok.allowed is True


def test_cancellation_revokes_customer_download_readiness():
    active = journey_status_snapshot(
        package="starter_49",
        paid=True,
        entitlement_active=True,
        amount_cents=4900,
        scope_confirmed="owner-confirmed-client-authorization",
        job_status="APPROVED_FOR_DOWNLOAD",
        delivery_granted=True,
        delivery_revoked=False,
    )
    assert active["ready_for_customer_download"] is True

    canceled = journey_status_snapshot(
        package="starter_49",
        paid=False,
        entitlement_active=False,
        amount_cents=4900,
        scope_confirmed="owner-confirmed-client-authorization",
        job_status="APPROVED_FOR_DOWNLOAD",
        delivery_granted=True,
        delivery_revoked=True,
    )
    assert canceled["ready_for_customer_download"] is False
    assert canceled["steps"]["payment_entitlement"]["complete"] is False
    assert canceled["steps"]["approved_download_or_status"]["reason"] == "revoked"
