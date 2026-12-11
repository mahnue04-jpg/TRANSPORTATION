"""Estimate costs and protect against unprofitable work. Estimates only; never authorizes purchases."""
from __future__ import annotations

from typing import Any

# Conservative defaults used only when the opportunity does not supply estimates.
# Every numeric output is labeled as an estimate.
_DEFAULT_HOURLY_LABOR_DIGITAL = 18.0
_DEFAULT_HOURLY_LABOR_HUMAN = 45.0
_DEFAULT_HOURS_DIGITAL = 8.0
_DEFAULT_HOURS_COMPLEX = 20.0
_DEFAULT_SOFTWARE_API_HOSTING = 10.0
_MIN_ACCEPTABLE_MARGIN_PCT = 20.0
_ESCALATE_MARGIN_PCT = 35.0
_MAX_FEE_EXPOSURE = 0.0  # any required pay-to-apply fee is rejected


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _gross_value(opportunity: dict[str, Any]) -> tuple[float | None, str]:
    amount = _as_float(opportunity.get("compensation_amount"))
    if amount is None:
        return None, "Gross value unknown; no fabricated budget used."
    period = str(opportunity.get("compensation_period") or opportunity.get("compensation_type") or "").lower()
    hours = _as_float(opportunity.get("estimated_hours"))
    if period in {"hour", "hourly"} or str(opportunity.get("compensation_type") or "").lower() == "hourly":
        hours = hours if hours and hours > 0 else _DEFAULT_HOURS_DIGITAL
        return round(amount * hours, 2), (
            f"Estimated gross value from hourly rate × estimated hours ({hours}). Estimate only."
        )
    if period in {"day", "daily"}:
        days = hours / 8.0 if hours and hours > 0 else 1.0
        return round(amount * days, 2), "Estimated gross value from daily rate. Estimate only."
    if period in {"week", "weekly"}:
        return round(amount, 2), "Estimated gross value from weekly rate as stated. Estimate only."
    if period in {"month", "monthly"}:
        return round(amount, 2), "Estimated gross value from monthly rate as stated. Estimate only."
    if period in {"year", "annual", "salary"} or str(opportunity.get("compensation_type") or "").lower() == "salary":
        # Convert annual salary listings to a conservative first-engagement estimate (2 weeks).
        return round(amount / 26.0, 2), (
            "Estimated first-engagement gross from annual salary / 26. Estimate only; not a salary claim."
        )
    if period in {"project", "fixed", "flat", "fixed_price"} or str(opportunity.get("compensation_type") or "").lower() in {
        "fixed",
        "project",
        "flat",
    }:
        return round(amount, 2), "Estimated gross value from fixed project amount. Estimate only."
    return round(amount, 2), "Estimated gross value from stated amount without a clear period. Estimate only."


def _labor_cost(opportunity: dict[str, Any], qualification: dict[str, Any]) -> tuple[float, str]:
    override = _as_float(opportunity.get("estimated_labor_cost"))
    if override is not None:
        return round(override, 2), "Labor cost taken from caller-supplied estimate."
    hours = _as_float(opportunity.get("estimated_hours"))
    matched = list(qualification.get("matched_capabilities") or [])
    owner = list(qualification.get("owner_actions") or [])
    human = list(qualification.get("human_tasks") or [])
    needs_human = bool(human) or str(qualification.get("qualification_classification") or "") in {
        "Subcontract opportunity",
        "Owner action required",
    }
    default_rate = _DEFAULT_HOURLY_LABOR_HUMAN if needs_human else _DEFAULT_HOURLY_LABOR_DIGITAL
    rate = _as_float(opportunity.get("internal_labor_rate")) or default_rate
    if hours is None:
        if human and not matched:
            hours = _DEFAULT_HOURS_COMPLEX
        elif owner and needs_human:
            hours = 12.0
        elif len(matched) >= 2:
            hours = _DEFAULT_HOURS_DIGITAL
        else:
            hours = 10.0
    return round(rate * hours, 2), (
        f"Estimated labor = {hours} h × ${rate}/h internal rate. Estimate only; not a purchase authorization."
    )


def _line_estimate(opportunity: dict[str, Any], key: str, default: float, label: str) -> tuple[float, str]:
    override = _as_float(opportunity.get(key))
    if override is not None:
        return round(override, 2), f"{label} taken from caller-supplied estimate."
    return round(default, 2), f"{label} uses a conservative default estimate. Estimate only."


def estimate_profit_protection(
    opportunity: dict[str, Any],
    qualification: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Estimate economics and reject/escalate unprofitable work.

    Never authorizes purchases. Every monetary figure is an estimate unless the
    caller supplied an explicit estimate field. Missing live market data stays
    labeled unknown rather than fabricated.
    """
    qual = dict(qualification or {})
    explanations: list[str] = []
    gross, gross_note = _gross_value(opportunity)
    explanations.append(gross_note)

    labor, labor_note = _labor_cost(opportunity, qual)
    explanations.append(labor_note)

    software, software_note = _line_estimate(
        opportunity, "estimated_software_api_hosting", _DEFAULT_SOFTWARE_API_HOSTING, "Software/API/hosting"
    )
    explanations.append(software_note)

    contractor_default = 0.0
    if str(qual.get("qualification_classification") or "") == "Subcontract opportunity" or qual.get("human_tasks"):
        contractor_default = max(labor * 0.5, 50.0)
    contractor, contractor_note = _line_estimate(
        opportunity, "estimated_contractor_cost", contractor_default, "Contractor cost"
    )
    explanations.append(contractor_note)

    fee_default = 0.0
    if qual.get("fee_required") is True or qual.get("upfront_fee_required") is True:
        fee_default = _as_float(opportunity.get("application_fee_amount")) or 25.0
    fees, fees_note = _line_estimate(opportunity, "estimated_fees", fee_default, "Fees")
    explanations.append(fees_note)

    materials, materials_note = _line_estimate(opportunity, "estimated_materials", 0.0, "Materials")
    explanations.append(materials_note)

    travel_default = 0.0
    if str(qual.get("physical_presence_required") or "").lower() == "true":
        travel_default = 75.0
    travel, travel_note = _line_estimate(opportunity, "estimated_travel", travel_default, "Travel")
    explanations.append(travel_note)

    delivery_hours = _as_float(opportunity.get("estimated_hours"))
    if delivery_hours is None:
        rate_for_hours = _as_float(opportunity.get("internal_labor_rate")) or (
            _DEFAULT_HOURLY_LABOR_HUMAN
            if labor >= _DEFAULT_HOURLY_LABOR_HUMAN * _DEFAULT_HOURS_DIGITAL
            else _DEFAULT_HOURLY_LABOR_DIGITAL
        )
        delivery_hours = labor / rate_for_hours if rate_for_hours else _DEFAULT_HOURS_DIGITAL
    delivery_time = {
        "estimated_hours": round(delivery_hours, 2),
        "is_estimate": True,
        "explanation": "Delivery time is an estimate from hours or labor assumptions.",
    }

    total_cost = round(labor + software + contractor + fees + materials + travel, 2)
    financial_exposure = round(fees + materials + travel + software, 2)
    explanations.append(
        f"Financial exposure estimate (fees+materials+travel+software/API/hosting) = ${financial_exposure}."
    )

    gross_profit: float | None
    margin_pct: float | None
    if gross is None:
        gross_profit = None
        margin_pct = None
        explanations.append("Gross profit and margin unknown because gross value is unknown.")
    else:
        gross_profit = round(gross - total_cost, 2)
        margin_pct = round((gross_profit / gross) * 100.0, 2) if gross else None
        explanations.append(
            f"Estimated gross profit = ${gross_profit}; estimated margin = {margin_pct}%. Estimate only."
        )

    purchase_authorized = False
    explanations.append("Purchases are not authorized by this estimate.")

    decision = "accept"
    if qual.get("fee_required") is True or qual.get("upfront_fee_required") is True or fees > _MAX_FEE_EXPOSURE:
        decision = "reject"
        explanations.append("Rejected: mandatory money/fee exposure. Fail closed.")
    elif str(qual.get("qualification_classification") or "") in {
        "Disqualified",
        "Expired",
        "Duplicate",
        "Suspicious or unverifiable",
    }:
        decision = "reject"
        explanations.append("Rejected: qualification classification blocks profitable pursuit.")
    elif gross is None:
        decision = "escalate"
        explanations.append("Escalated: cannot verify profitability without live compensation data.")
    elif margin_pct is not None and margin_pct < _MIN_ACCEPTABLE_MARGIN_PCT:
        decision = "reject"
        explanations.append(
            f"Rejected: estimated margin {margin_pct}% is below {_MIN_ACCEPTABLE_MARGIN_PCT}% minimum."
        )
    elif margin_pct is not None and margin_pct < _ESCALATE_MARGIN_PCT:
        decision = "escalate"
        explanations.append(
            f"Escalated: estimated margin {margin_pct}% is below {_ESCALATE_MARGIN_PCT}% comfort threshold."
        )
    elif financial_exposure > 100:
        decision = "escalate"
        explanations.append("Escalated: financial exposure estimate exceeds soft limit.")
    else:
        explanations.append("Estimated economics clear the conservative profit screen.")

    return {
        "is_estimate": True,
        "purchase_authorized": purchase_authorized,
        "decision": decision,
        "estimated_gross_value": gross,
        "estimated_labor_cost": labor,
        "estimated_software_api_hosting": software,
        "estimated_contractor_cost": contractor,
        "estimated_fees": fees,
        "estimated_materials": materials,
        "estimated_travel": travel,
        "estimated_total_cost": total_cost,
        "estimated_gross_profit": gross_profit,
        "estimated_margin_pct": margin_pct,
        "financial_exposure": financial_exposure,
        "delivery_time": delivery_time,
        "min_acceptable_margin_pct": _MIN_ACCEPTABLE_MARGIN_PCT,
        "explanations": explanations,
        "live_market_data_used": False,
        "cannot_verify_without_live_data": gross is None,
    }
