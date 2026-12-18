"""Deterministic Tax AI calculator for synthetic fixtures only.

Pure functions, integer cents, no LLM math. The 2026 single computation is a
simplified Tax Rate Schedule result, not a filed Form 1040 and not the IRS Tax
Table used for many returns under $100,000 of taxable income.
"""

from __future__ import annotations

from typing import Any

from app.core.tax_ai.errors import TaxCalculationError, UnsupportedFormError, UnverifiedTableError
from app.core.tax_ai.fixtures_loader import get_synthetic_taxpayer
from app.core.tax_ai.identifiers import validate_synthetic_taxpayer
from app.core.tax_ai.money import cents_to_display, percent_of_cents
from app.core.tax_ai.tables import get_filing_status_table, get_tax_year_table

__all__ = [
    "CALCULATION_LABEL",
    "SUPPORTED_FORM_ID",
    "TaxCalculationError",
    "UnsupportedFormError",
    "UnverifiedTableError",
    "calculate_from_inputs",
    "calculate_synthetic_return",
    "tax_from_rate_schedule",
    "taxable_income_cents",
]

SUPPORTED_FORM_ID = "foundation_1040_single_standard_deduction"

CALCULATION_LABEL = (
    "SIMPLIFIED SYNTHETIC COMPUTATION using the 2026 IRS Tax Rate Schedule for "
    "unmarried individuals (Rev. Proc. 2025-32 Table 3). This is not a completed "
    "Form 1040, not the IRS Tax Table, not Minnesota tax, and not filing-ready."
)


def taxable_income_cents(adjusted_gross_income_cents: int, standard_deduction_cents: int) -> int:
    agi = int(adjusted_gross_income_cents)
    deduction = int(standard_deduction_cents)
    if agi < 0:
        raise TaxCalculationError("Adjusted gross income cannot be negative in this foundation calculator")
    if deduction < 0:
        raise TaxCalculationError("Standard deduction cannot be negative")
    return max(0, agi - deduction)


def tax_from_rate_schedule(taxable_income: int, rate_schedule: tuple[dict[str, int], ...]) -> int:
    income = int(taxable_income)
    if income < 0:
        raise TaxCalculationError("Taxable income cannot be negative")
    if income == 0:
        return 0
    for bracket in rate_schedule:
        over = int(bracket["over_cents"])
        not_over = int(bracket["not_over_cents"])
        in_bracket = income > over and (not_over == 0 or income <= not_over)
        if over == 0:
            in_bracket = income <= not_over
        if not in_bracket:
            continue
        excess = income - int(bracket["excess_over_cents"])
        return int(bracket["base_tax_cents"]) + percent_of_cents(excess, int(bracket["rate_bps"]))
    raise TaxCalculationError("No tax-rate bracket matched the taxable income")


def calculate_from_inputs(
    *,
    tax_year: int,
    filing_status: str,
    form_id: str,
    adjusted_gross_income_cents: int,
    itemizing: bool = False,
    age_65_or_older: bool = False,
    blind: bool = False,
    claimed_as_dependent: bool = False,
) -> dict[str, Any]:
    form = str(form_id or "").strip()
    if form != SUPPORTED_FORM_ID:
        raise UnsupportedFormError(
            form or "missing_form",
            tax_year=int(tax_year),
            reason="Foundation calculator implements only the synthetic 2026 single standard-deduction path.",
        )
    if itemizing:
        raise UnsupportedFormError("schedule_a_itemized_deductions", tax_year=int(tax_year), reason="Itemizing is not implemented.")
    if age_65_or_older or blind:
        raise UnsupportedFormError(
            "additional_standard_deduction_aged_or_blind",
            tax_year=int(tax_year),
            reason="Aged/blind additional standard deduction is not implemented in this foundation slice.",
        )
    if claimed_as_dependent:
        raise UnsupportedFormError(
            "dependent_standard_deduction",
            tax_year=int(tax_year),
            reason="Dependent standard-deduction limits are not implemented.",
        )

    year_table = get_tax_year_table(int(tax_year))
    status_table = get_filing_status_table(int(tax_year), filing_status)
    deduction = int(status_table["standard_deduction_cents"])
    agi = int(adjusted_gross_income_cents)
    taxable = taxable_income_cents(agi, deduction)
    tax_cents = tax_from_rate_schedule(taxable, tuple(status_table["rate_schedule"]))
    return {
        "tax_year": int(tax_year),
        "filing_status": str(filing_status).strip().lower(),
        "form_id": form,
        "adjusted_gross_income_cents": agi,
        "standard_deduction_cents": deduction,
        "taxable_income_cents": taxable,
        "simplified_income_tax_cents": tax_cents,
        "adjusted_gross_income_display": cents_to_display(agi),
        "standard_deduction_display": cents_to_display(deduction),
        "taxable_income_display": cents_to_display(taxable),
        "simplified_income_tax_display": cents_to_display(tax_cents),
        "currency": "USD_cents",
        "math": "integer_cents_pure_functions",
        "llm_math": False,
        "label": CALCULATION_LABEL,
        "table_verification_status": year_table["verification_status"],
        "rate_schedule_name": status_table["rate_schedule_name"],
        "filing_ready": False,
        "irs_certified": False,
        "minnesota_certified": False,
        "transmitted": False,
    }


def calculate_synthetic_return(taxpayer_id: str) -> dict[str, Any]:
    fixture = get_synthetic_taxpayer(taxpayer_id)
    validate_synthetic_taxpayer(fixture)
    result = calculate_from_inputs(
        tax_year=int(fixture["tax_year"]),
        filing_status=str(fixture["filing_status"]),
        form_id=str(fixture["form_id"]),
        adjusted_gross_income_cents=int(fixture["adjusted_gross_income_cents"]),
        itemizing=bool(fixture.get("itemizing")),
        age_65_or_older=bool(fixture.get("age_65_or_older")),
        blind=bool(fixture.get("blind")),
        claimed_as_dependent=bool(fixture.get("claimed_as_dependent")),
    )
    expected = fixture.get("expected") or {}
    result["taxpayer_id"] = fixture["taxpayer_id"]
    result["synthetic"] = True
    result["fixture_expectation_matched"] = all(
        int(result[key]) == int(expected[key]) for key in expected
    )
    return result
