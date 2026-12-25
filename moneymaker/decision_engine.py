"""Offline qualification only. No outreach, payments, network or deployment."""
from dataclasses import dataclass
from decimal import Decimal

@dataclass(frozen=True)
class Opportunity:
    reference: str
    price_cents: int
    cost_cents: int
    payment_probability: Decimal
    fit: Decimal
    verified_free_route: bool = False
    capability_verified: bool = False
    customer_authorized: bool = False

def qualify(o: Opportunity) -> dict:
    if not o.reference.strip() or o.price_cents <= 0 or o.cost_cents < 0:
        raise ValueError("Invalid opportunity")
    if not Decimal(0) <= o.payment_probability <= Decimal(1) or not Decimal(0) <= o.fit <= Decimal(10):
        raise ValueError("Invalid probability or fit")
    margin = o.price_cents - o.cost_cents
    expected = o.payment_probability * o.price_cents - o.cost_cents
    eligible = (o.verified_free_route and o.capability_verified
                and o.fit >= Decimal("8.5") and o.cost_cents == 0
                and margin > 0 and expected > 0)
    return {"reference": o.reference,
            "status": ("ready_for_fulfillment_review" if o.customer_authorized
                       else "qualified_for_offer_review") if eligible else "hold",
            "expected_contribution_cents": str(expected),
            "quoted_price_cents": o.price_cents,
            "collected_revenue_cents": 0}
