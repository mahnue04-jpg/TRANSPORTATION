"""Qualify Growth-discovered prospects with the tested MoneyMaker pilot."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.core.nova.moneymaker.paths import ensure_repo_root_on_path

ensure_repo_root_on_path()

from moneymaker.decision_engine import Opportunity, qualify  # noqa: E402
from moneymaker.website_inspection import inspect_html  # noqa: E402

OFFER_PRICE_CENTS = 2900  # tested pilot quote; TEST catalog only
OFFER_COST_CENTS = 0
PLANNING_PAYMENT_PROBABILITY = Decimal("0.5")
PURCHASING_FIT = Decimal("9")
MEDIA_FIT = Decimal("3")


def qualify_prospect(prospect: dict[str, Any], *, customer_authorized: bool = False) -> dict[str, Any]:
    role = str(prospect.get("contact_role") or "").lower()
    source_ok = str(prospect.get("public_source_url") or "").startswith("https://")
    purchasable = bool(prospect.get("purchasable")) and role in {"purchasing", "procurement"}
    opportunity = Opportunity(
        reference=str(prospect.get("growth_prospect_id") or prospect.get("id") or "").strip() or "unknown",
        price_cents=OFFER_PRICE_CENTS,
        cost_cents=OFFER_COST_CENTS,
        payment_probability=PLANNING_PAYMENT_PROBABILITY,
        fit=PURCHASING_FIT if purchasable and source_ok else MEDIA_FIT,
        verified_free_route=source_ok and purchasable,
        capability_verified=True,
        customer_authorized=bool(customer_authorized),
    )
    result = qualify(opportunity)
    result.update(
        {
            "growth_prospect_id": prospect.get("growth_prospect_id") or prospect.get("id"),
            "company": prospect.get("company"),
            "public_source_url": prospect.get("public_source_url"),
            "planning_payment_probability": str(PLANNING_PAYMENT_PROBABILITY),
            "customer_authorized": bool(customer_authorized),
            "automatic_outreach": False,
            "collected_revenue_cents": 0,
            "fabricated": False,
        }
    )
    return result


def inspect_supplied_html(url: str, html: str) -> dict[str, Any]:
    findings = inspect_html(url, html)
    findings["crawled"] = False
    findings["customer_site_changed"] = False
    return findings
