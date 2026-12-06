"""Prepare supervised Growth service offers for owner review only.

Proposed prices are not activated. No payment writes, subscriptions, or
customer billing. Delivery margin and payment scope remain owner decisions.
"""
from dataclasses import dataclass

from .commerce_growth_economics import OpportunityEconomics, assess_economics


# Proposed commercial packages — not live catalog prices.
AUDIT_ONE_TIME_MINOR = 4900  # $49.00 proposed one-time website audit
MONTHLY_MARKETING_MINOR = 9900  # $99.00 proposed supervised monthly pilot


@dataclass(frozen=True)
class OfferCostInputs:
    currency: str
    direct_cost_minor: int
    labor_cost_minor: int
    platform_fee_minor: int
    refund_reserve_minor: int
    marketing_cost_minor: int
    approved_budget_remaining_minor: int
    estimates_complete: bool = False


def _assess_offer(*, offer_id, label, price_minor, costs: OfferCostInputs, minimum_margin_bps):
    economics = assess_economics(
        OpportunityEconomics(
            currency=costs.currency,
            expected_revenue_minor=price_minor,
            direct_cost_minor=costs.direct_cost_minor,
            labor_cost_minor=costs.labor_cost_minor,
            platform_fee_minor=costs.platform_fee_minor,
            refund_reserve_minor=costs.refund_reserve_minor,
            marketing_cost_minor=costs.marketing_cost_minor,
            approved_budget_remaining_minor=costs.approved_budget_remaining_minor,
            estimates_complete=costs.estimates_complete,
        ),
        minimum_margin_bps=minimum_margin_bps,
    )
    return {
        "offer_id": offer_id,
        "label": label,
        "proposed_price_minor": price_minor,
        "currency": economics["currency"],
        "estimated_total_cost_minor": economics["estimated_total_cost_minor"],
        "estimated_contribution_minor": economics["estimated_contribution_minor"],
        "estimated_margin_bps": economics["estimated_margin_bps"],
        "economics_status": economics["status"],
        "economics_reasons": economics["reasons"],
        "activation_status": "OWNER_REVIEW_REQUIRED",
        "payment_writes_authorized": False,
        "subscription_activation_authorized": False,
        "auto_publish_authorized": False,
        "price_live": False,
    }


def prepare_growth_service_offers(*, costs: OfferCostInputs, minimum_margin_bps=2000):
    if not isinstance(costs, OfferCostInputs):
        raise ValueError("Offer cost inputs required")
    audit = _assess_offer(
        offer_id="growth_website_audit_49",
        label="Supervised website growth audit (one-time, proposed)",
        price_minor=AUDIT_ONE_TIME_MINOR,
        costs=costs,
        minimum_margin_bps=minimum_margin_bps,
    )
    monthly = _assess_offer(
        offer_id="growth_monthly_marketing_99",
        label="Supervised monthly marketing pilot (proposed)",
        price_minor=MONTHLY_MARKETING_MINOR,
        costs=costs,
        minimum_margin_bps=minimum_margin_bps,
    )
    blockers = []
    for offer in (audit, monthly):
        if offer["economics_status"] != "OWNER_REVIEW":
            blockers.extend(f"{offer['offer_id']}:{reason}" for reason in offer["economics_reasons"])
    return {
        "status": "OWNER_REVIEW" if not blockers else "HOLD",
        "offers": [audit, monthly],
        "blockers": blockers,
        "delivery_included": {
            "growth_website_audit_49": [
                "Verified site URL and recorded consent",
                "Bounded public-page audit with evidence links",
                "Prioritized fixes",
                "Customer-intent topic list",
                "Three original draft article briefs",
                "30-day marketing calendar",
                "Owner approval gate and exportable report",
            ],
            "growth_monthly_marketing_99": [
                "Monthly supervised content and SEO review cycle",
                "Calendar updates from observed evidence",
                "Owner approval before any customer-facing publish",
                "No automated backlinks or ranking guarantees",
            ],
        },
        "catalog_activation_authorized": False,
        "stripe_live_authorized": False,
        "customer_billing_authorized": False,
        "spending_authorized": False,
        "note": (
            "Proposed $49 audit and $99/mo pilot are prepare-only figures. "
            "Confirm delivery margin and payment scope before any activation."
        ),
    }
