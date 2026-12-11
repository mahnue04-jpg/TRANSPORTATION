"""Professional opportunity ranking 0–10. Never fabricate budgets or probabilities."""
from __future__ import annotations

from typing import Any


def _clamp(value: float, low: float = 0.0, high: float = 10.0) -> float:
    return max(low, min(high, value))


def _compensation_meta(opportunity: dict[str, Any]) -> dict[str, Any]:
    ctype = str(opportunity.get("compensation_type") or "unknown").lower()
    if ctype not in {"official", "estimated", "unknown", "hourly", "salary", "fixed", "known"}:
        ctype = "unknown"
    if ctype in {"hourly", "salary", "fixed", "known"}:
        # Legacy fields: treat numeric amounts as official only when labeled official/known.
        published = opportunity.get("compensation_amount") is not None
        ctype = "official" if published and ctype in {"known", "official"} else ("estimated" if published else "unknown")
    low = opportunity.get("compensation_low")
    high = opportunity.get("compensation_high")
    amount = opportunity.get("compensation_amount")
    if low is None and high is None and amount is not None:
        low = high = amount
    return {
        "compensation_basis": ctype if ctype in {"official", "estimated", "unknown"} else "unknown",
        "compensation_low": low,
        "compensation_high": high,
        "fabricated": False,
    }


def score_opportunity(
    opportunity: dict[str, Any],
    *,
    qualification: dict[str, Any] | None = None,
    profit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Score 0–10. Mandatory fail closes priority even if other factors look strong."""
    qual = qualification or {}
    profit = profit or {}
    commercial_class = str(qual.get("commercial_class") or "").strip()
    outcome = str(qual.get("outcome") or "").strip()
    evidence_quality = str(opportunity.get("evidence_quality") or "partial").lower()

    demand = 5.0
    if opportunity.get("source_url") and opportunity.get("description"):
        demand = 7.5
    if opportunity.get("procurement_id") or opportunity.get("notice_type"):
        demand = 8.0
    if evidence_quality == "strong":
        demand = min(10.0, demand + 1.0)
    elif evidence_quality == "weak":
        demand = max(0.0, demand - 2.0)

    fit = float(qual.get("capability_fit_score") or 0.0)
    # capability_fit_score historically 0–100 or 0–1; normalize.
    if fit > 10:
        fit = fit / 10.0
    fit = _clamp(fit)

    eligibility = 8.0
    if commercial_class in {"Disqualified", "Expired", "Suspicious or unverifiable", "Duplicate"}:
        eligibility = 0.0
    elif commercial_class == "Insufficient evidence":
        eligibility = 3.0
    elif commercial_class == "Owner action required":
        eligibility = 5.0
    elif commercial_class == "Conditionally qualified":
        eligibility = 7.0
    elif commercial_class == "Subcontract opportunity":
        eligibility = 6.5
    elif commercial_class == "Qualified":
        eligibility = 9.0
    elif outcome in {"NOT_SUITABLE", "PROHIBITED"}:
        eligibility = 0.0
    elif outcome == "INSUFFICIENT_INFORMATION":
        eligibility = 3.0
    elif outcome in {"HUMAN_REQUIRED", "NOVA_WITH_OWNER_REVIEW"}:
        eligibility = 5.5
    elif outcome == "NOVA_CAN_PERFORM":
        eligibility = 8.5

    comp_meta = _compensation_meta(opportunity)
    compensation = 4.0
    if comp_meta["compensation_basis"] == "official":
        compensation = 8.0
    elif comp_meta["compensation_basis"] == "estimated":
        compensation = 6.0
    if opportunity.get("application_fee_required"):
        compensation = 0.0

    profit_score = 5.0
    if profit.get("decision") == "REJECT":
        profit_score = 1.0
    elif profit.get("decision") == "ESCALATE":
        profit_score = 4.0
    elif profit.get("decision") == "ACCEPTABLE":
        margin = profit.get("estimated_profit_margin")
        if isinstance(margin, (int, float)):
            profit_score = _clamp(float(margin) * 10.0)

    competition = 5.0
    if opportunity.get("set_aside"):
        competition = 7.0
    complexity = 6.0
    if opportunity.get("physical_presence_required") == "true":
        complexity = 2.0
    time_req = 6.0
    if opportunity.get("response_deadline"):
        time_req = 7.0
    execution = eligibility
    evidence = {"strong": 9.0, "partial": 6.0, "weak": 3.0}.get(evidence_quality, 5.0)

    components = {
        "verified_buyer_demand": round(demand, 2),
        "capability_fit": round(fit, 2),
        "mandatory_eligibility": round(eligibility, 2),
        "compensation": round(compensation, 2),
        "profit_potential": round(profit_score, 2),
        "competition": round(competition, 2),
        "delivery_complexity": round(complexity, 2),
        "time_requirements": round(time_req, 2),
        "probability_of_successful_execution": round(execution, 2),
        "evidence_quality": round(evidence, 2),
    }
    # Weighted average emphasizing eligibility and demand.
    weights = {
        "verified_buyer_demand": 1.2,
        "capability_fit": 1.2,
        "mandatory_eligibility": 2.0,
        "compensation": 1.0,
        "profit_potential": 1.2,
        "competition": 0.6,
        "delivery_complexity": 0.8,
        "time_requirements": 0.6,
        "probability_of_successful_execution": 1.2,
        "evidence_quality": 1.0,
    }
    total_w = sum(weights.values())
    raw = sum(components[k] * weights[k] for k in components) / total_w
    score = round(_clamp(raw), 2)

    mandatory_pass = (
        eligibility >= 7.0
        and commercial_class
        in {
            "Qualified",
            "Conditionally qualified",
            "Subcontract opportunity",
        }
    ) or (eligibility >= 8.0 and outcome == "NOVA_CAN_PERFORM")
    priority = bool(score >= 8.5 and mandatory_pass and not opportunity.get("application_fee_required"))

    return {
        "score": score,
        "score_scale": "0_to_10",
        "priority_candidate": priority,
        "priority_threshold": 8.5,
        "mandatory_qualifications_satisfied": bool(mandatory_pass),
        "components": components,
        "compensation_meta": comp_meta,
        "fabricated_budget": False,
        "fabricated_probability": False,
        "explanation": (
            f"Score {score}/10. Priority requires ≥8.5 and mandatory qualification pass. "
            f"Eligibility component={eligibility}."
        ),
    }
