"""Fail closed when Operations catalog amounts, allowances, or docs drift.

Synthetic only: no Stripe network, no live sales flags, no production writes.
"""
from __future__ import annotations

import re
from pathlib import Path

from app.core.nova.billing.operations_catalog import (
    LIVE_OPERATIONS_AMOUNTS_CENTS,
    LIVE_OPERATIONS_DISPLAY_PRICES,
    LIVE_OPERATIONS_LABELS,
    LIVE_OPERATIONS_MODES,
    LIVE_OPERATIONS_PRICES,
    PACKAGE_TASK_ALLOWANCES,
    PAID_OPERATIONS_PACKAGES,
)
from app.core.nova.billing.starter_self_service import (
    LIVE_STARTER_PRICE,
    MANAGED_TASKS_INCLUDED,
)
from app.core.nova.billing.subscription_reversal_evidence import AMOUNTS
from app.core.nova.work_revenue.operations_authenticated_checkout import (
    AUTHENTICATED_PACKAGES,
)
from app.core.nova.work_revenue.operations_customer_fulfillment import (
    PACKAGES,
    customer_fulfillment,
)
from app.core.nova.work_revenue.operations_package_allowances import LIMITS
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
EXPECTED_DISPLAY = {
    "starter": "$9.99",
    "starter_49": "$49",
    "launch_99": "$99",
    "business_299": "$299",
}


def test_catalog_constants_match_approved_four_package_matrix():
    assert dict(LIVE_OPERATIONS_PRICES) == EXPECTED_PRICES
    assert dict(LIVE_OPERATIONS_AMOUNTS_CENTS) == EXPECTED_AMOUNTS
    assert dict(PACKAGE_TASK_ALLOWANCES) == EXPECTED_ALLOWANCES
    assert dict(LIVE_OPERATIONS_DISPLAY_PRICES) == EXPECTED_DISPLAY
    assert LIVE_OPERATIONS_MODES == {
        "starter": "subscription",
        "starter_49": "payment",
        "launch_99": "subscription",
        "business_299": "subscription",
    }
    assert PAID_OPERATIONS_PACKAGES == tuple(EXPECTED_PRICES)
    assert set(LIVE_OPERATIONS_LABELS) == set(EXPECTED_PRICES)


def test_runtime_surfaces_cannot_drift_from_catalog():
    assert AUTHENTICATED_PACKAGES.keys() == EXPECTED_PRICES.keys()
    for plan, amount in EXPECTED_AMOUNTS.items():
        assert AUTHENTICATED_PACKAGES[plan]["amount_cents"] == amount
        assert AUTHENTICATED_PACKAGES[plan]["label"] == LIVE_OPERATIONS_LABELS[plan]
    for plan in ("starter_49", "launch_99", "business_299"):
        assert AGENT_PLANS[plan]["amount_cents"] == EXPECTED_AMOUNTS[plan]
        assert AGENT_PLANS[plan]["mode"] == LIVE_OPERATIONS_MODES[plan]
    assert AMOUNTS == {
        "starter": 999,
        "launch_99": 9900,
        "business_299": 29900,
    }
    assert LIVE_STARTER_PRICE == EXPECTED_PRICES["starter"]
    assert MANAGED_TASKS_INCLUDED == 0
    assert LIMITS == {
        plan: allowance
        for plan, allowance in EXPECTED_ALLOWANCES.items()
        if allowance > 0
    }
    assert PACKAGES == PAID_OPERATIONS_PACKAGES
    for plan, allowance in EXPECTED_ALLOWANCES.items():
        assert customer_fulfillment(plan)["managed_task_allowance"] == allowance


def test_release_gate_doc_lists_exact_catalog_prices_and_allowances():
    doc = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "NOVA_FOUR_PLAN_RELEASE_GATE.md"
    ).read_text(encoding="utf-8")
    for price_id in EXPECTED_PRICES.values():
        assert price_id in doc
    for cents in EXPECTED_AMOUNTS.values():
        assert re.search(rf"\b{cents}\b", doc)
    for display in EXPECTED_DISPLAY.values():
        assert display in doc
    assert "zero managed tasks" in doc.lower() or "0 managed" in doc.lower()
    assert "Up to 3" in doc or "3 tasks" in doc
    assert "Up to 10" in doc or "10 tasks" in doc
    assert "One small scoped task" in doc or "one small" in doc.lower()
