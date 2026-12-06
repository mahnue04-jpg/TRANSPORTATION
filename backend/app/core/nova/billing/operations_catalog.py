"""Amicor Nova's approved live Operations catalog.

Price identifiers are public configuration. Amounts are the single source of
truth for checkout payloads, entitlement gates, and synthetic acceptance.
No live Stripe calls or sales enablement happen here.
"""

from __future__ import annotations

from typing import Any

# Owner-confirmed live Stripe price IDs (November 2026). Public config only.
LIVE_OPERATIONS_PRICES = {
    "starter": "price_1UfWpDBCDlIbm4gm7kY4yIva",
    "starter_49": "price_1URDdoBCDlIbm4gmtQqEQgey",
    "launch_99": "price_1UfWrXBCDlIbm4gmsdgH2js5",
    "business_299": "price_1UfWsqBCDlIbm4gm8dVahkxS",
}

# Exact USD cents for the approved commercial catalog.
LIVE_OPERATIONS_AMOUNTS = {
    "starter": 999,          # $9.99/mo self-service
    "starter_49": 4900,      # $49 one-time supervised task
    "launch_99": 9900,       # $99/mo
    "business_299": 29900,   # $299/mo
}

LIVE_OPERATIONS_PACKAGES: dict[str, dict[str, Any]] = {
    "starter": {
        "label": "Starter Plan",
        "amount_cents": LIVE_OPERATIONS_AMOUNTS["starter"],
        "mode": "subscription",
        "interval": "month",
        "lane": "saas",
        "managed_task_allowance": 0,
    },
    "starter_49": {
        "label": "Starter Task",
        "amount_cents": LIVE_OPERATIONS_AMOUNTS["starter_49"],
        "mode": "payment",
        "lane": "marketing",
        "managed_task_allowance": 1,
    },
    "launch_99": {
        "label": "Launch Operations",
        "amount_cents": LIVE_OPERATIONS_AMOUNTS["launch_99"],
        "mode": "subscription",
        "interval": "month",
        "lane": "marketing",
        "managed_task_allowance": 3,
    },
    "business_299": {
        "label": "Business Operations",
        "amount_cents": LIVE_OPERATIONS_AMOUNTS["business_299"],
        "mode": "subscription",
        "interval": "month",
        "lane": "marketing",
        "managed_task_allowance": 10,
    },
}

PAID_PACKAGE_KEYS = tuple(LIVE_OPERATIONS_PACKAGES.keys())
SUBSCRIPTION_PACKAGE_KEYS = ("starter", "launch_99", "business_299")
MANAGED_TASK_PACKAGE_KEYS = ("starter_49", "launch_99", "business_299")


def package_amount_cents(package: str) -> int:
    """Return the exact catalog amount or raise for unknown packages."""
    try:
        return int(LIVE_OPERATIONS_AMOUNTS[package])
    except KeyError as exc:
        raise ValueError(f"Unknown Operations package: {package}") from exc


def package_price_id(package: str) -> str:
    """Return the live catalog price id or raise for unknown packages."""
    try:
        return LIVE_OPERATIONS_PRICES[package]
    except KeyError as exc:
        raise ValueError(f"Unknown Operations package: {package}") from exc


def catalog_is_reconciled() -> bool:
    """True when amounts, prices, and package metadata cover the same four offers."""
    return (
        set(LIVE_OPERATIONS_PRICES)
        == set(LIVE_OPERATIONS_AMOUNTS)
        == set(LIVE_OPERATIONS_PACKAGES)
        == set(PAID_PACKAGE_KEYS)
        and LIVE_OPERATIONS_AMOUNTS["starter"] == 999
        and LIVE_OPERATIONS_AMOUNTS["starter_49"] == 4900
        and LIVE_OPERATIONS_AMOUNTS["launch_99"] == 9900
        and LIVE_OPERATIONS_AMOUNTS["business_299"] == 29900
    )
