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
    assert result["transmitted"] is False
    assert result["tax_advice"] is False
    report = foundation_report()
    assert report["real_taxpayer_data"] is False
    assert report["returns_transmitted"] is False
    assert report["privacy"]["store_ssn_or_itin"] is False
