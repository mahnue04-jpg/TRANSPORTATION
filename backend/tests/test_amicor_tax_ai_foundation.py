"""Tax AI foundation uses synthetic fixtures only."""

from __future__ import annotations

from app.core.nova.tax_ai.foundation import (
    TIN_PATTERN,
    calculate_synthetic,
    filing_path_comparison,
    foundation_report,
    official_requirements,
    synthetic_fixtures,
    voiceledger_inventory,
)


def test_voiceledger_inventory_has_no_efile():
    inventory = voiceledger_inventory()
    assert inventory["page_present"] is True
    assert inventory["efile_capability"] is False
    assert inventory["irs_software_developer_certified"] is False
    assert inventory["live_sales_disabled"] is True


def test_official_requirements_and_partnership_path():
    requirements = official_requirements()
    paths = filing_path_comparison()
    assert requirements["irs"]["software_developer_must_apply"] is True
    assert requirements["minnesota"]["late_loi_accepted"] is False
    assert requirements["minnesota"]["loi_deadline_passed_as_of"] == "2026-12-18"
    assert paths["recommended_path"] == "authorized_filing_partnership"
    assert paths["transmission_enabled"] is False
    assert paths["direct_electronic_filing"]["available_now"] is False


def test_synthetic_fixtures_have_no_taxpayer_identifiers():
    fixtures = synthetic_fixtures()
    assert len(fixtures) == 2
    assert all(row["taxpayer_identifier"] is None for row in fixtures)
    assert all(row["real_person"] is False for row in fixtures)
    assert TIN_PATTERN.search(str(fixtures)) is None
    result = calculate_synthetic("SYN-TAXPAYER-001")
    joint = calculate_synthetic("SYN-TAXPAYER-002")
    assert result["transmitted"] is False
    assert result["tax_advice"] is False
    assert result["illustrative_flat_rate"] is False
    assert result["federal"]["standard_deduction_dollars"] == 16100
    assert result["federal"]["taxable_income_dollars"] == 25900
    assert result["federal"]["tax_dollars"] == 2863
    assert result["federal"]["tax_method"] == "tax_table_midpoint"
    assert joint["federal"]["standard_deduction_dollars"] == 32200
    assert joint["federal"]["tax_dollars"] == 6203
    report = foundation_report()
    assert report["real_taxpayer_data"] is False
    assert report["returns_transmitted"] is False
    assert report["privacy"]["store_ssn_or_itin"] is False


def _independent_single_tax_table(taxable_income: int) -> int:
    midpoint = ((taxable_income // 50) * 50) + 25
    if midpoint <= 12400:
        tax = midpoint * 0.10
    else:
        tax = 1240 + (midpoint - 12400) * 0.12
    return int(tax + 0.5)


def test_independent_reference_and_boundaries():
    from app.core.nova.tax_ai.calculator import (
        TaxCalculationError,
        calculate_federal_synthetic,
        federal_income_tax,
        federal_rate_schedule_tax,
    )

    assert _independent_single_tax_table(25900) == 2863
    assert federal_income_tax(25900, "single")["tax_dollars"] == 2863
    assert federal_income_tax(0, "single")["tax_dollars"] == 0
    assert federal_income_tax(25, "single")["tax_dollars"] == federal_rate_schedule_tax(37, "single")
    assert federal_income_tax(49, "single")["tax_dollars"] == federal_rate_schedule_tax(37, "single")
    assert federal_rate_schedule_tax(12400, "single") == 1240
    assert federal_rate_schedule_tax(100000, "single") == 5800 + int((100000 - 50400) * 0.22 + 0.5)
    high = calculate_federal_synthetic(
        {
            "tax_year": 2026,
            "filing_status": "single",
            "wages_cents": 12000000,
            "withholding_cents": 0,
        }
    )
    assert high["taxable_income_dollars"] == 103900
    assert high["tax_method"] == "tax_rate_schedule"
    try:
        calculate_federal_synthetic(
            {
                "tax_year": 2026,
                "filing_status": "head_of_household",
                "wages_cents": 4200000,
            }
        )
        raise AssertionError("head of household should be blocked")
    except TaxCalculationError as exc:
        assert exc.code == "unsupported_filing_status"
    try:
        calculate_federal_synthetic(
            {
                "tax_year": 2026,
                "filing_status": "single",
                "wages_cents": 4200000,
                "itemized_deductions_cents": 100000,
            }
        )
        raise AssertionError("itemized deductions should be blocked")
    except TaxCalculationError as exc:
        assert exc.code == "unsupported_itemized"
