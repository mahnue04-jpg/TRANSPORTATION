"""Amicor Nova's approved live Operations catalog.

Price identifiers are public configuration. Amounts and managed-task allowances
are the single source of truth for paid packages; dependents and drift tests
must stay aligned with these constants. Live sales remain default-off.
"""

from __future__ import annotations

LIVE_OPERATIONS_PRICES = {
    "starter": "price_1UfWpDBCDlIbm4gm7kY4yIva",
    "starter_49": "price_1URDdoBCDlIbm4gmtQqEQgey",
    "launch_99": "price_1UfWrXBCDlIbm4gmsdgH2js5",
    "business_299": "price_1UfWsqBCDlIbm4gm8dVahkxS",
}

# Exact customer-facing USD amounts in cents for the four paid packages.
LIVE_OPERATIONS_AMOUNTS_CENTS = {
    "starter": 999,  # $9.99/mo
    "starter_49": 4900,  # $49 one-time task
    "launch_99": 9900,  # $99/mo
    "business_299": 29900,  # $299/mo
}

# Managed-task ceilings. Starter is self-service only (zero managed tasks).
PACKAGE_TASK_ALLOWANCES = {
    "starter": 0,
    "starter_49": 1,
    "launch_99": 3,
    "business_299": 10,
}

LIVE_OPERATIONS_MODES = {
    "starter": "subscription",
    "starter_49": "payment",
    "launch_99": "subscription",
    "business_299": "subscription",
}

LIVE_OPERATIONS_LABELS = {
    "starter": "Starter Plan",
    "starter_49": "Starter Task",
    "launch_99": "Launch Operations",
    "business_299": "Business Operations",
}

PAID_OPERATIONS_PACKAGES = tuple(LIVE_OPERATIONS_PRICES.keys())

# Display strings used by release-gate docs and drift checks.
LIVE_OPERATIONS_DISPLAY_PRICES = {
    "starter": "$9.99",
    "starter_49": "$49",
    "launch_99": "$99",
    "business_299": "$299",
}
