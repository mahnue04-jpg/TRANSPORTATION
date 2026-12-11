"""Profit protection estimates. Never authorizes purchases or invents revenue."""
from __future__ import annotations

from typing import Any

# Conservative internal unit assumptions (USD). These are estimates, not quotes.
DEFAULT_LABOR_RATE = 65.0
DEFAULT_HOURS_SIMPLE = 8.0
DEFAULT_HOURS_STANDARD = 24.0
DEFAULT_HOURS_COMPLEX = 60.0
MIN_ACCEPTABLE_MARGIN = 0.35
MIN_ACCEPTABLE_GROSS_PROFIT = 150.0


def _estimate_hours(opportunity: dict[str, Any], qualification: dict[str, Any] | None = None) -> float:
    qual = qualification or {}
    if opportunity.get("physical_presence_required") == "true":
        return DEFAULT_HOURS_COMPLEX
    if qual.get("outcome") in {"HUMAN_REQUIRED", "NOVA_WITH_OWNER_REVIEW"}:
        return DEFAULT_HOURS_STANDARD
    title = f"{opportunity.get('opportunity_title') or ''} {opportunity.get('description') or ''}".lower()
    if any(token in title for token in ("audit", "one-time", "spreadsheet", "cleanup")):
        return DEFAULT_HOURS_SIMPLE
    if any(token in title for token in ("implementation", "platform", "migration", "integration")):
        return DEFAULT_HOURS_COMPLEX
    return DEFAULT_HOURS_STANDARD


def estimate_profitability(
    opportunity: dict[str, Any],
    *,
    qualification: dict[str, Any] | None = None,
    authorized_spend_usd: float = 0.0,
) -> dict[str, Any]:
    hours = _estimate_hours(opportunity, qualification)
    labor = round(hours * DEFAULT_LABOR_RATE, 2)

    low = opportunity.get("compensation_low")
    high = opportunity.get("compensation_high")
    amount = opportunity.get("compensation_amount")
    if low is None and high is None and amount is not None:
        low = high = float(amount)
    if low is not None:
        low = float(low)
    if high is not None:
        high = float(high)

    if low is None and high is None:
        gross = None
        compensation_basis = "unknown"
    elif low is not None and high is not None:
        gross = round((low + high) / 2.0, 2)
        basis = str(opportunity.get("compensation_type") or "estimated").lower()
        compensation_basis = "official" if basis in {"official", "known"} else "estimated"
    else:
        gross = float(low if low is not None else high)
        compensation_basis = "estimated"

    software = 0.0
    api_costs = 0.0
    hosting = 0.0
    contractor = 0.0
    transaction_fees = round((gross or 0.0) * 0.03, 2) if gross is not None else 0.0
    materials = 0.0
    travel = 50.0 if opportunity.get("physical_presence_required") == "true" else 0.0

    expenses = {
        "labor": labor,
        "software": software,
        "api_and_processing": api_costs,
        "hosting": hosting,
        "contractor": contractor,
        "transaction_fees": transaction_fees,
        "materials": materials,
        "travel": travel,
    }
    total_expenses = round(sum(expenses.values()), 2)
    if gross is None:
        decision = "ESCALATE"
        gross_profit = None
        margin = None
        reason = "Compensation unknown; escalate before committing delivery resources."
    else:
        gross_profit = round(gross - total_expenses, 2)
        margin = round(gross_profit / gross, 4) if gross else None
        if opportunity.get("application_fee_required"):
            decision = "REJECT"
            reason = "Application fee required; rejected by business operating rules."
        elif gross_profit < MIN_ACCEPTABLE_GROSS_PROFIT or (margin is not None and margin < MIN_ACCEPTABLE_MARGIN):
            decision = "REJECT"
            reason = "Estimated profit below approved protection thresholds."
        elif total_expenses - labor > float(authorized_spend_usd or 0.0):
            decision = "ESCALATE"
            reason = "Non-labor expenses exceed authorized spend; owner authorization required."
        else:
            decision = "ACCEPTABLE"
            reason = "Estimated margin meets protection thresholds. Estimates only — not a quote."

    return {
        "gross_contract_value": gross,
        "compensation_low": low,
        "compensation_high": high,
        "compensation_basis": compensation_basis,
        "labor_hours_estimate": hours,
        "labor_rate_estimate": DEFAULT_LABOR_RATE,
        "expenses": expenses,
        "total_expenses_estimate": total_expenses,
        "estimated_gross_profit": gross_profit,
        "estimated_profit_margin": margin,
        "financial_exposure": total_expenses,
        "authorized_spend_usd": float(authorized_spend_usd or 0.0),
        "purchase_authorization": False,
        "decision": decision,
        "reason": reason,
        "estimate_only": True,
        "fabricated": False,
    }
