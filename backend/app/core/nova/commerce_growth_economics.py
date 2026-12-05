"""Prepare-only unit economics and budget decision support; no spending authority."""
from dataclasses import dataclass

@dataclass(frozen=True)
class OpportunityEconomics:
    currency: str
    expected_revenue_minor: int
    direct_cost_minor: int
    labor_cost_minor: int
    platform_fee_minor: int
    refund_reserve_minor: int
    marketing_cost_minor: int
    approved_budget_remaining_minor: int
    estimates_complete: bool = False

def assess_economics(e: OpportunityEconomics, *, minimum_margin_bps=2000):
    if len(e.currency) != 3 or not e.currency.isascii() or not e.currency.isalpha():
        raise ValueError("Invalid currency")
    amounts = (e.expected_revenue_minor, e.direct_cost_minor, e.labor_cost_minor,
               e.platform_fee_minor, e.refund_reserve_minor, e.marketing_cost_minor,
               e.approved_budget_remaining_minor)
    if any(type(x) is not int or x < 0 for x in amounts):
        raise ValueError("Nonnegative integer minor units required")
    if type(minimum_margin_bps) is not int or not 0 <= minimum_margin_bps <= 10000:
        raise ValueError("Invalid margin threshold")
    revenue = e.expected_revenue_minor
    cost = sum(amounts[1:6])
    contribution = revenue - cost
    margin = contribution * 10000 // revenue if revenue else None
    reasons = []
    if e.estimates_complete is not True:
        reasons.append("INCOMPLETE_COST_ESTIMATES")
    if revenue == 0 or contribution <= 0:
        reasons.append("NONPOSITIVE_CONTRIBUTION")
    if margin is not None and margin < minimum_margin_bps:
        reasons.append("BELOW_MARGIN_TARGET")
    if cost > e.approved_budget_remaining_minor:
        reasons.append("BUDGET_EXCEEDED")
    return {"currency": e.currency.upper(), "estimated_revenue_minor": revenue,
            "estimated_total_cost_minor": cost, "estimated_contribution_minor": contribution,
            "estimated_margin_bps": margin, "reasons": reasons,
            "status": "HOLD" if reasons else "OWNER_REVIEW",
            "actual_revenue_verified": False, "spending_authorized": False}

def break_even_units(*, fixed_cost_minor, unit_price_minor, variable_cost_minor):
    amounts = (fixed_cost_minor, unit_price_minor, variable_cost_minor)
    if any(type(x) is not int or x < 0 for x in amounts):
        raise ValueError("Nonnegative integer minor units required")
    contribution = unit_price_minor - variable_cost_minor
    if contribution <= 0:
        return None
    return (fixed_cost_minor + contribution - 1) // contribution
