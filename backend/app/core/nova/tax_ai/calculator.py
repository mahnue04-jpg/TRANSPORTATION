"""Deterministic 2026 tax calculator for supported synthetic scenarios."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.core.nova.tax_ai.rules_2026 import (
    FEDERAL_RATE_SCHEDULE,
    FEDERAL_SOURCE,
    FEDERAL_STANDARD_DEDUCTION_DOLLARS,
    MINNESOTA_BRACKETS,
    MINNESOTA_SOURCE,
    MINNESOTA_STANDARD_DEDUCTION_DOLLARS,
    SUPPORTED_FEDERAL,
    UNSUPPORTED_BLOCKERS,
)


class TaxCalculationError(Exception):
    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.message = message
        self.code = code


def whole_dollars(cents: int) -> int:
    amount = Decimal(int(cents)) / Decimal(100)
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _round_tax_dollars(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def federal_rate_schedule_tax(taxable_dollars: int, filing_status: str) -> int:
    schedule = FEDERAL_RATE_SCHEDULE.get(filing_status)
    if schedule is None:
        raise TaxCalculationError("Unsupported filing status.", code="unsupported_filing_status")
    income = max(int(taxable_dollars), 0)
    for upper, base, rate, subtract in schedule:
        if upper is None or income <= upper:
            tax = Decimal(str(base)) + (Decimal(income - subtract) * Decimal(str(rate)))
            return _round_tax_dollars(tax)
    raise TaxCalculationError("Rate schedule did not resolve.", code="schedule_error")


def federal_tax_table_tax(taxable_dollars: int, filing_status: str) -> int:
    income = max(int(taxable_dollars), 0)
    if income < 25:
        return 0 if income < 5 else federal_rate_schedule_tax(income, filing_status)
    if income < 50:
        # IRS tax-table row "at least 25 but less than 50" uses midpoint 37.
        return federal_rate_schedule_tax(37, filing_status)
    lower = (income // 50) * 50
    midpoint = lower + 25
    return federal_rate_schedule_tax(midpoint, filing_status)


def federal_income_tax(taxable_dollars: int, filing_status: str) -> dict[str, Any]:
    income = max(int(taxable_dollars), 0)
    if income < 100000:
        tax = federal_tax_table_tax(income, filing_status)
        method = "tax_table_midpoint"
    else:
        tax = federal_rate_schedule_tax(income, filing_status)
        method = "tax_rate_schedule"
    return {"tax_dollars": tax, "method": method, "taxable_income_dollars": income}


def minnesota_rate_schedule_tax(taxable_dollars: int, filing_status: str) -> int:
    brackets = MINNESOTA_BRACKETS.get(filing_status)
    if brackets is None:
        raise TaxCalculationError("Unsupported Minnesota filing status.", code="unsupported_mn_status")
    remaining_start = 0
    tax = Decimal(0)
    income = max(int(taxable_dollars), 0)
    previous_cap = 0
    for cap, rate in brackets:
        upper = income if cap is None else min(income, cap)
        slice_amount = max(upper - previous_cap, 0)
        tax += Decimal(slice_amount) * Decimal(str(rate))
        previous_cap = cap or income
        if cap is not None and income <= cap:
            break
    return _round_tax_dollars(tax)


def require_supported(scenario: dict[str, Any]) -> None:
    if int(scenario.get("tax_year") or 0) != 2026:
        raise TaxCalculationError("Only tax year 2026 is supported.", code="unsupported_tax_year")
    status = str(scenario.get("filing_status") or "")
    if status not in SUPPORTED_FEDERAL["filing_statuses"]:
        raise TaxCalculationError("Filing status is blocked in this foundation.", code="unsupported_filing_status")
    if scenario.get("itemized_deductions_cents"):
        raise TaxCalculationError("Itemized deductions are blocked.", code="unsupported_itemized")
    if scenario.get("dependents"):
        raise TaxCalculationError("Dependent scenarios are blocked.", code="unsupported_dependents")
    if scenario.get("credits_cents"):
        raise TaxCalculationError("Credit scenarios are blocked.", code="unsupported_credits")
    if scenario.get("self_employment_cents"):
        raise TaxCalculationError("Self-employment scenarios are blocked.", code="unsupported_schedule_c")
    if scenario.get("taxpayer_identifier"):
        raise TaxCalculationError("Taxpayer identifiers are refused.", code="tin_refused")


def calculate_federal_synthetic(scenario: dict[str, Any]) -> dict[str, Any]:
    require_supported(scenario)
    status = str(scenario["filing_status"])
    wages_dollars = whole_dollars(int(scenario["wages_cents"]))
    deduction = FEDERAL_STANDARD_DEDUCTION_DOLLARS[status]
    taxable = max(wages_dollars - deduction, 0)
    tax = federal_income_tax(taxable, status)
    withholding = whole_dollars(int(scenario.get("withholding_cents") or 0))
    return {
        "jurisdiction": "US-FED",
        "tax_year": 2026,
        "filing_status": status,
        "agi_dollars": wages_dollars,
        "standard_deduction_dollars": deduction,
        "taxable_income_dollars": taxable,
        "tax_dollars": tax["tax_dollars"],
        "tax_method": tax["method"],
        "withholding_dollars": withholding,
        "refund_or_amount_owed_dollars": withholding - tax["tax_dollars"],
        "source": FEDERAL_SOURCE,
        "rounding": "IRS whole-dollar half-up",
        "transmitted": False,
        "tax_advice": False,
    }


def minnesota_architecture() -> dict[str, Any]:
    return {
        "tax_year": 2026,
        "starts_from": "federal_agi_for_wage_only_synthetic_scenarios",
        "standard_deduction_dollars": MINNESOTA_STANDARD_DEDUCTION_DOLLARS,
        "brackets": {
            status: [{"up_to": cap, "rate": rate} for cap, rate in rows]
            for status, rows in MINNESOTA_BRACKETS.items()
        },
        "tax_table_required_under_dollars": 90000,
        "phaseout_agi_dollars": {"other": 244400, "married_filing_separately": 122200},
        "source": MINNESOTA_SOURCE,
        "supported_now": ("single", "married_filing_jointly"),
        "blocked": list(UNSUPPORTED_BLOCKERS),
        "filing_ready": False,
    }


def calculate_minnesota_synthetic(scenario: dict[str, Any]) -> dict[str, Any]:
    require_supported(scenario)
    status = str(scenario["filing_status"])
    agi = whole_dollars(int(scenario["wages_cents"]))
    if agi > 244400:
        raise TaxCalculationError("Minnesota standard-deduction phaseout is blocked.", code="unsupported_mn_phaseout")
    deduction = MINNESOTA_STANDARD_DEDUCTION_DOLLARS[status]
    taxable = max(agi - deduction, 0)
    tax = minnesota_rate_schedule_tax(taxable, status)
    return {
        "jurisdiction": "US-MN",
        "tax_year": 2026,
        "filing_status": status,
        "agi_dollars": agi,
        "standard_deduction_dollars": deduction,
        "taxable_income_dollars": taxable,
        "tax_dollars": tax,
        "method": "mn_rate_schedule_foundation",
        "m1_tax_table_required_if_filed": taxable < 90000,
        "source": MINNESOTA_SOURCE,
        "filing_ready": False,
        "transmitted": False,
    }
