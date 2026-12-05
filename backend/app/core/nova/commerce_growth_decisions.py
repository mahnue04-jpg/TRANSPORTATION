"""Combine buyer-intent and economics gates without external side effects."""
from dataclasses import dataclass
from .commerce_growth_intent import BuyerSignal, prioritize
from .commerce_growth_economics import OpportunityEconomics, assess_economics

@dataclass(frozen=True)
class OpportunityReview:
    signal: BuyerSignal
    economics: OpportunityEconomics | None = None

def review_opportunities(reviews, *, now, limit=20, minimum_margin_bps=2000):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid limit")
    if type(minimum_margin_bps) is not int or not 0 <= minimum_margin_bps <= 10000:
        raise ValueError("Invalid margin threshold")
    groups = {}
    for review in reviews:
        key = review.signal.opportunity_id.strip().casefold()
        if not key:
            raise ValueError("Opportunity identifier required")
        groups.setdefault(key, []).append(review)
    decisions = []
    for key, rows in groups.items():
        if any(row != rows[0] for row in rows):
            decisions.append({"opportunity_id": key, "status": "HOLD", "reasons": ["CONFLICTING_RECORDS"]})
            continue
        row = rows[0]
        qualified = prioritize([row.signal], now=now, limit=1)
        if not qualified:
            decisions.append({"opportunity_id": key, "status": "EXCLUDED", "reasons": ["BUYER_INTENT_GATE"]})
            continue
        result = qualified[0]
        if row.economics is None:
            decisions.append({**result, "status": "HOLD", "reasons": ["ECONOMICS_REQUIRED"]})
            continue
        financial = assess_economics(row.economics, minimum_margin_bps=minimum_margin_bps)
        decisions.append({**result, "status": financial["status"], "reasons": financial["reasons"], "economics": financial})
    eligible = sorted((d for d in decisions if d["status"] == "OWNER_REVIEW"),
                      key=lambda d: (-d["score"], -d["economics"]["estimated_margin_bps"], d["opportunity_id"]))
    held = sorted((d for d in decisions if d["status"] != "OWNER_REVIEW"), key=lambda d: d["opportunity_id"])
    return {"review_queue": eligible[:limit], "deferred_count": max(0, len(eligible)-limit),
            "held_or_excluded": held, "external_action": False, "spending_authorized": False,
            "aggregate_budget_reserved": False, "source_authentication_performed": False}
