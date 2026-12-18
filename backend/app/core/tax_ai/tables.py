"""Versioned tax-year tables.

Figures used by the calculator are included only when verified from an official
IRS source. Unverified tables remain blocked.
"""

from __future__ import annotations

from typing import Any

from app.core.tax_ai.errors import UnverifiedTableError, UnsupportedFormError
from app.core.tax_ai.money import dollars_to_cents

# Rev. Proc. 2025-32, section 4.14(1); IRS newsroom Working Families Tax Cuts page.
STANDARD_DEDUCTION_2026_SINGLE_DOLLARS = 16_100

# Rev. Proc. 2025-32 Table 3, section 1(j)(2)(C), unmarried individuals.
# Thresholds and base tax amounts are stored in integer cents.
# rate_bps is hundredths of a percent (1000 = 10%).
_TABLE_3_2026_SINGLE: tuple[dict[str, int], ...] = (
    {"over_cents": 0, "not_over_cents": dollars_to_cents(12_400), "base_tax_cents": 0, "rate_bps": 1000, "excess_over_cents": 0},
    {
        "over_cents": dollars_to_cents(12_400),
        "not_over_cents": dollars_to_cents(50_400),
        "base_tax_cents": dollars_to_cents(1_240),
        "rate_bps": 1200,
        "excess_over_cents": dollars_to_cents(12_400),
    },
    {
        "over_cents": dollars_to_cents(50_400),
        "not_over_cents": dollars_to_cents(105_700),
        "base_tax_cents": dollars_to_cents(5_800),
        "rate_bps": 2200,
        "excess_over_cents": dollars_to_cents(50_400),
    },
    {
        "over_cents": dollars_to_cents(105_700),
        "not_over_cents": dollars_to_cents(201_775),
        "base_tax_cents": dollars_to_cents(17_966),
        "rate_bps": 2400,
        "excess_over_cents": dollars_to_cents(105_700),
    },
    {
        "over_cents": dollars_to_cents(201_775),
        "not_over_cents": dollars_to_cents(256_225),
        "base_tax_cents": dollars_to_cents(41_024),
        "rate_bps": 3200,
        "excess_over_cents": dollars_to_cents(201_775),
    },
    {
        "over_cents": dollars_to_cents(256_225),
        "not_over_cents": dollars_to_cents(640_600),
        "base_tax_cents": dollars_to_cents(58_448),
        "rate_bps": 3500,
        "excess_over_cents": dollars_to_cents(256_225),
    },
    {
        "over_cents": dollars_to_cents(640_600),
        "not_over_cents": 0,  # unbounded
        "base_tax_cents": 19_297_925,  # $192,979.25
        "rate_bps": 3700,
        "excess_over_cents": dollars_to_cents(640_600),
    },
)

TAX_YEAR_TABLES: dict[int, dict[str, Any]] = {
    2026: {
        "tax_year": 2026,
        "verified": True,
        "verification_status": "verified_official_irs",
        "sources": [
            {
                "title": "Rev. Proc. 2025-32",
                "url": "https://www.irs.gov/pub/irs-drop/rp-25-32.pdf",
                "items": [
                    "section 4.14(1) 2026 standard deduction $16,100 single",
                    "Table 3 section 1(j)(2)(C) unmarried individuals tax rate schedule",
                ],
            },
            {
                "title": "Internal Revenue Bulletin 2025-45",
                "url": "https://www.irs.gov/irb/2025-45_IRB",
                "items": ["Rev. Proc. 2025-32 republication of 2026 inflation-adjusted items"],
            },
            {
                "title": "IRS Working Families Tax Cuts – Individuals and workers",
                "url": "https://www.irs.gov/newsroom/working-families-tax-cuts-individuals-and-workers",
                "items": [
                    "2026 standard deduction $16,100 single",
                    "2026 marginal-rate thresholds for single filers",
                ],
            },
        ],
        "filing_status": {
            "single": {
                "standard_deduction_cents": dollars_to_cents(STANDARD_DEDUCTION_2026_SINGLE_DOLLARS),
                "rate_schedule": _TABLE_3_2026_SINGLE,
                "rate_schedule_name": "Rev. Proc. 2025-32 Table 3 unmarried individuals",
            }
        },
        "unsupported_filing_statuses": (
            "married_filing_jointly",
            "married_filing_separately",
            "head_of_household",
            "qualifying_surviving_spouse",
        ),
    },
    2025: {
        "tax_year": 2025,
        "verified": False,
        "verification_status": "unverified_table",
        "blocker": "unverified_table",
        "reason": "This foundation calculator implements only the verified 2026 single tables.",
    },
}


def get_tax_year_table(tax_year: int) -> dict[str, Any]:
    table = TAX_YEAR_TABLES.get(int(tax_year))
    if table is None:
        raise UnsupportedFormError(
            "tax_year_table",
            tax_year=int(tax_year),
            reason="No versioned table is loaded for this tax year.",
        )
    if not table.get("verified"):
        raise UnverifiedTableError(f"tax_year_{tax_year}", reason=str(table.get("reason") or "unverified_table"))
    return table


def get_filing_status_table(tax_year: int, filing_status: str) -> dict[str, Any]:
    table = get_tax_year_table(tax_year)
    status = str(filing_status or "").strip().lower()
    statuses = table.get("filing_status") or {}
    if status not in statuses:
        raise UnsupportedFormError(
            f"filing_status:{status or 'missing'}",
            tax_year=int(tax_year),
            reason="This foundation calculator supports only verified 2026 single standard-deduction cases.",
        )
    return statuses[status]
