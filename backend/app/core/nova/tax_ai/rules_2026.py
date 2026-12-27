"""Verified 2026 federal and Minnesota rule tables for synthetic scenarios.

Sources:
- IRS Rev. Proc. 2025-32 / IRB 2025-45
- Minnesota Department of Revenue 2026 inflation-adjusted amounts and M1 instructions
"""

from __future__ import annotations

FEDERAL_SOURCE = "https://www.irs.gov/irb/2025-45_IRB"
FEDERAL_REV_PROC = "https://www.irs.gov/pub/irs-drop/rp-25-32.pdf"
MINNESOTA_SOURCE = "https://www.revenue.state.mn.us/minnesota-income-tax-rates-and-brackets"
MINNESOTA_M1 = "https://www.revenue.state.mn.us/sites/default/files/2026-11/m1-inst-26_1.pdf"

FEDERAL_STANDARD_DEDUCTION_DOLLARS = {
    "single": 16100,
    "married_filing_jointly": 32200,
    "married_filing_separately": 16100,
    "head_of_household": 24150,
}

# (upper_bound_exclusive or None, base_tax_dollars, rate, subtract_dollars)
FEDERAL_RATE_SCHEDULE = {
    "single": (
        (12400, 0.0, 0.10, 0),
        (50400, 1240.0, 0.12, 12400),
        (105700, 5800.0, 0.22, 50400),
        (201775, 17966.0, 0.24, 105700),
        (256225, 41024.0, 0.32, 201775),
        (640600, 58448.0, 0.35, 256225),
        (None, 192979.25, 0.37, 640600),
    ),
    "married_filing_jointly": (
        (24800, 0.0, 0.10, 0),
        (100800, 2480.0, 0.12, 24800),
        (211400, 11600.0, 0.22, 100800),
        (403550, 35932.0, 0.24, 211400),
        (512450, 82048.0, 0.32, 403550),
        (768700, 116896.0, 0.35, 512450),
        (None, 206583.50, 0.37, 768700),
    ),
}

MINNESOTA_STANDARD_DEDUCTION_DOLLARS = {
    "single": 15300,
    "married_filing_jointly": 30600,
    "married_filing_separately": 15300,
    "head_of_household": 23000,
}

MINNESOTA_BRACKETS = {
    "single": ((33310, 0.0535), (109430, 0.0680), (203150, 0.0785), (None, 0.0985)),
    "married_filing_jointly": ((48700, 0.0535), (193480, 0.0680), (337930, 0.0785), (None, 0.0985)),
}

SUPPORTED_FEDERAL = {
    "tax_year": 2026,
    "filing_statuses": ("single", "married_filing_jointly"),
    "income": "w2_wages_only",
    "deduction": "standard_deduction_only",
    "credits": "none",
}

UNSUPPORTED_BLOCKERS = (
    "itemized_deductions",
    "dependents",
    "self_employment",
    "capital_gains",
    "credits",
    "estimated_payments_except_withholding",
    "head_of_household_computation",
    "married_filing_separately_computation",
    "minnesota_agi_over_standard_deduction_phaseout",
    "real_taxpayer_identifiers",
    "return_transmission",
)
