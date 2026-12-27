"""Customer-facing commercial offers and checkout readiness.

Prices come from existing product catalogs. This module does not change
prices, enable LIVE checkout, or place charges.
"""

from __future__ import annotations

import os
from typing import Any

from app.core.nova.moneymaker.payments import PRICE_CENTS, live_charges_enabled, payment_mode


def _flag(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def customer_offers() -> list[dict[str, Any]]:
    growth_live = _flag("NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED")
    creative_live = _flag("NOVA_CREATIVE_STRIPE_LIVE_ENABLED")
    moneymaker_live = bool(live_charges_enabled())
    return [
        {
            "offer_id": "moneymaker_website_inspection",
            "name": "Website inspection",
            "owner_agent": "moneymaker",
            "fulfillment_agent": "operations",
            "price_cents": int(PRICE_CENTS),
            "currency": "usd",
            "billing": "one_time",
            "customer_path": "/nova/moneymaker",
            "checkout": "simulated_or_test",
            "live_checkout_authorized": moneymaker_live,
        },
        {
            "offer_id": "growth_website_audit_49",
            "name": "Website audit",
            "owner_agent": "growth",
            "fulfillment_agent": "growth",
            "price_cents": 4900,
            "currency": "usd",
            "billing": "one_time",
            "customer_path": "/nova-growth/",
            "checkout": "growth_signed_in",
            "live_checkout_authorized": growth_live,
        },
        {
            "offer_id": "growth_monthly_marketing_99",
            "name": "Monthly marketing",
            "owner_agent": "growth",
            "fulfillment_agent": "growth",
            "price_cents": 9900,
            "currency": "usd",
            "billing": "subscription_month",
            "customer_path": "/nova-growth/",
            "checkout": "growth_signed_in",
            "live_checkout_authorized": growth_live,
        },
        {
            "offer_id": "creative_studio_commercial_49",
            "name": "30-second Creative Studio commercial",
            "owner_agent": "creative_studio",
            "fulfillment_agent": "creative_studio",
            "price_cents": 4900,
            "currency": "usd",
            "billing": "one_time",
            "customer_path": "/nova/creative",
            "checkout": "studio_signed_in",
            "live_checkout_authorized": creative_live,
        },
        {
            "offer_id": "proposed_website_assessment_29",
            "name": "Website assessment",
            "owner_agent": "growth",
            "fulfillment_agent": "operations",
            "price_cents": 2900,
            "currency": "usd",
            "billing": "one_time",
            "customer_path": "/website-assessment/",
            "checkout": "owner_quote_only",
            "live_checkout_authorized": False,
            "proposed": True,
        },
        {
            "offer_id": "proposed_spreadsheet_services_49",
            "name": "Spreadsheet services",
            "owner_agent": "operations",
            "fulfillment_agent": "operations",
            "price_cents": 4900,
            "currency": "usd",
            "billing": "one_time",
            "customer_path": "/spreadsheet-services/",
            "checkout": "owner_quote_only",
            "live_checkout_authorized": False,
            "proposed": True,
        },
        {
            "offer_id": "proposed_workflow_assessment_99",
            "name": "Workflow assessment",
            "owner_agent": "operations",
            "fulfillment_agent": "operations",
            "price_cents": 9900,
            "currency": "usd",
            "billing": "one_time",
            "customer_path": "/workflow-assessment/",
            "checkout": "owner_quote_only",
            "live_checkout_authorized": False,
            "proposed": True,
        },
        {
            "offer_id": "proposed_custom_quotation",
            "name": "Custom quotation",
            "owner_agent": "growth",
            "fulfillment_agent": "operations",
            "price_cents": 0,
            "currency": "usd",
            "billing": "custom_quote",
            "customer_path": "/commercial-services/",
            "checkout": "owner_quote_only",
            "live_checkout_authorized": False,
            "proposed": True,
        },
    ]


def offer_by_id(offer_id: str) -> dict[str, Any] | None:
    wanted = str(offer_id or "").strip()
    for offer in customer_offers():
        if offer["offer_id"] == wanted:
            return offer
    return None


def checkout_readiness() -> dict[str, Any]:
    creative_mode = "unavailable"
    creative_live_available = False
    try:
        from app.core.nova.creative_studio.studio_checkout import checkout_readiness as studio_ready

        studio = studio_ready()
        creative_mode = str(studio.get("payment_mode") or "unavailable")
        creative_live_available = bool(studio.get("live_checkout_available"))
    except Exception:
        studio = {"payment_mode": "unavailable"}
    return {
        "moneymaker": {
            "payment_mode": payment_mode(),
            "live_charges_enabled": bool(live_charges_enabled()),
            "price_cents": int(PRICE_CENTS),
        },
        "growth": {
            "live_billing_authorized": _flag("NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED"),
            "catalog_prices_cents": [4900, 9900],
        },
        "creative_studio": {
            "payment_mode": creative_mode,
            "live_checkout_available": creative_live_available,
            "price_cents": 4900,
        },
        "operations": {
            "fulfillment_reporting": True,
            "live_sales_verified": False,
            "note": "Operations fulfills paid commercial work. Operations plan prices stay indicative until owner confirmation.",
        },
        "delivery_frozen": True,
        "live_charges_placed": False,
        "automatic_outreach": False,
    }
