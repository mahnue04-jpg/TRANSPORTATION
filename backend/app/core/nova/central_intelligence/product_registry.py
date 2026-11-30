"""AMICOR product registry for Central Intelligence Master Workspace.

Lists every existing product surface and accepts future product registrations
without migrations. Independent product entry points stay usable on their own.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

# Stable catalog. Future products append via register_future_product().
_PRODUCTS: list[dict[str, Any]] = [
    {
        "id": "nova_central_intelligence",
        "name": "Nova Central Intelligence — Master Workspace",
        "family": "nova",
        "path": "/nova/central-intelligence",
        "status": "prepared",
        "issue": "542",
    },
    {
        "id": "nova_growth",
        "name": "Nova Growth Agent",
        "family": "nova",
        "path": "/nova/growth/owner",
        "customer_path": "/nova/growth",
        "status": "live_capable",
    },
    {
        "id": "nova_work_revenue",
        "name": "Nova Work & Revenue",
        "family": "nova",
        "path": "/nova/work",
        "status": "live_capable",
    },
    {
        "id": "nova_operations",
        "name": "Nova Operations Agent",
        "family": "nova",
        "path": "/nova/anonymous-operations",
        "status": "live_capable",
        "note": "Advisory orchestration tables; execution remains supervised",
    },
    {
        "id": "nova_home",
        "name": "Nova Home",
        "family": "nova",
        "path": "/nova",
        "status": "live_capable",
    },
    {
        "id": "nova_today",
        "name": "Nova Today",
        "family": "nova",
        "path": "/nova/today",
        "status": "live_capable",
    },
    {
        "id": "nova_workspace",
        "name": "Nova Workspace",
        "family": "nova",
        "path": "/nova/workspace",
        "status": "live_capable",
    },
    {
        "id": "nova_synapse",
        "name": "Nova Synapse",
        "family": "nova",
        "path": "/nova/synapse",
        "status": "live_capable",
    },
    {
        "id": "nova_communications",
        "name": "Nova Communications",
        "family": "nova",
        "path": "/nova/communications",
        "status": "live_capable",
    },
    {
        "id": "nova_government",
        "name": "Nova Government",
        "family": "nova",
        "path": "/nova/government",
        "status": "live_capable",
    },
    {
        "id": "nova_business",
        "name": "Nova Business",
        "family": "nova",
        "path": "/nova/business",
        "status": "live_capable",
    },
    {
        "id": "nova_creative",
        "name": "Nova Creative",
        "family": "nova",
        "path": "/nova/creative",
        "status": "live_capable",
    },
    {
        "id": "nova_marketplace",
        "name": "Nova Marketplace",
        "family": "nova",
        "path": "/nova/marketplace",
        "status": "live_capable",
    },
    {
        "id": "nova_accounting",
        "name": "Nova Accounting",
        "family": "nova",
        "path": "/nova/accounting",
        "status": "live_capable",
    },
    {
        "id": "nova_payments",
        "name": "Nova Payments Readiness",
        "family": "nova",
        "path": "/nova/payments/readiness",
        "status": "live_capable",
    },
    {
        "id": "nova_freight",
        "name": "Nova Freight",
        "family": "nova",
        "path": "/nova/freight",
        "status": "live_capable",
    },
    {
        "id": "nova_voice",
        "name": "Nova Voice",
        "family": "nova",
        "path": "/nova/voice",
        "status": "live_capable",
    },
    {
        "id": "nova_signup",
        "name": "Nova Signup / Early Access",
        "family": "nova",
        "path": "/nova/signup",
        "status": "live_capable",
    },
    {
        "id": "amicor_health_isf",
        "name": "AMICOR Health ISF",
        "family": "health",
        "path": "/health-isf",
        "status": "production_frozen_surface",
        "note": "Shared Health backend preserved; hostname amicor-health-isf",
    },
    {
        "id": "amicor_delivery",
        "name": "AMICOR Delivery",
        "family": "delivery",
        "path": "/ops-shell",
        "status": "production_freeze",
        "note": "Delivery ops-shell branding/navigation frozen; Driver 001 protected",
    },
]

_FUTURE: list[dict[str, Any]] = []


def register_future_product(product: dict[str, Any]) -> dict[str, Any]:
    """Register a future product for Master Workspace discovery. No DB write."""
    required = {"id", "name", "family", "path"}
    missing = required - set(product)
    if missing:
        raise ValueError(f"future product missing fields: {sorted(missing)}")
    entry = {
        "status": "future",
        "registered_at": "runtime",
        **{k: product[k] for k in product},
    }
    existing = {item["id"] for item in _PRODUCTS} | {item["id"] for item in _FUTURE}
    if entry["id"] in existing:
        raise ValueError(f"product already registered: {entry['id']}")
    _FUTURE.append(entry)
    return deepcopy(entry)


def list_products(*, include_future: bool = True) -> list[dict[str, Any]]:
    rows = [deepcopy(item) for item in _PRODUCTS]
    if include_future:
        rows.extend(deepcopy(item) for item in _FUTURE)
    return rows


def product_registry_snapshot() -> dict[str, Any]:
    products = list_products(include_future=True)
    by_family: dict[str, int] = {}
    for item in products:
        family = str(item.get("family") or "other")
        by_family[family] = by_family.get(family, 0) + 1
    return {
        "count": len(products),
        "by_family": by_family,
        "products": products,
        "future_supported": True,
        "independent_usable": True,
        "register_api": "register_future_product",
    }
