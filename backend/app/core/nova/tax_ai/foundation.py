"""Tax AI foundation records. No real taxpayer identifiers. No e-file transmission."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

TIN_PATTERN = re.compile(r"\b\d{3}-?\d{2}-?\d{4}\b|\b\d{2}-?\d{7}\b")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[5]


def voiceledger_inventory() -> dict[str, Any]:
    page = repo_root() / "website" / "products" / "voiceledger-pro" / "index.html"
    text = page.read_text(encoding="utf-8") if page.is_file() else ""
    return {
        "product_id": "voiceledger_pro",
        "page_present": page.is_file(),
        "version_noted": "1.7.0-rc.1" in text,
        "local_income_expense_mileage": "Income and expense entry" in text,
        "tax_reserve_estimates": "tax-reserve estimates" in text,
        "accountant_csv": "Accountant CSV" in text,
        "encrypted_backup": "encrypted backup" in text,
        "bank_connection": False,
        "live_sales_disabled": "live sales disabled" in text.lower() or "Live sales disabled" in text,
        "hosted_preview": "https://voiceledger-pro-staging-v15.onrender.com/",
        "nci_report_path_configured": bool((os.environ.get("NOVA_NCI_REPORT_PATH") or "").strip()),
        "efile_capability": False,
        "irs_software_developer_certified": False,
        "minnesota_software_certified": False,
        "not_tax_advice": "Not tax advice" in text,
        "integration_notes": [
            "VoiceLedger stores records in the browser until the customer exports a backup.",
            "Health ISF can ingest optional VoiceLedger NCI events only when NOVA_NCI_REPORT_PATH is set.",
            "VoiceLedger has no MeF transmission, EFIN, ETIN, or Minnesota LOI workflow.",
        ],
    }


def official_requirements() -> dict[str, Any]:
    return {
        "researched_on": "2026-12-18",
        "irs": {
            "sources": [
                "https://www.irs.gov/pub/irs-pdf/p3112.pdf",
                "https://www.irs.gov/pub/irs-pdf/p1436.pdf",
                "https://www.irs.gov/pub/irs-pdf/p5078.pdf",
                "https://www.irs.gov/tax-professionals/e-file-provider-services",
            ],
            "publication_3112_revision": "11-2026",
            "software_developer_must_apply": True,
            "application_channel": "IRS e-Services e-file Application",
            "identifiers": ["EFIN", "Software Developer ETIN", "Software Identification Number", "Vendor Control Number"],
            "software_developer_etin_stays_in_test": True,
            "ats_required_each_filing_season": True,
            "ats_opened_for_tax_year_2026": "2026-10-13",
            "a2a_requires_system_id": True,
            "application_processing_may_take_days": 45,
        },
        "minnesota": {
            "sources": [
                "https://www.revenue.state.mn.us/software-providers",
                "https://www.revenue.state.mn.us/key-dates-software-providers",
                "https://www.revenue.state.mn.us/electronic-scenario-requirements",
                "https://www.revenue.state.mn.us/software-providers-e-services-information",
            ],
            "loi_required": True,
            "loi_channel": "MeF Software Providers e-Services",
            "loi_email_accepted": False,
            "software_providers_page_deadline": "2026-10-30",
            "key_dates_page_deadline": "2026-11-02",
            "late_loi_accepted": False,
            "loi_deadline_passed_as_of": "2026-12-18",
            "substitute_forms_required": True,
            "ats_scenarios_required": True,
            "fraud_leads_required": True,
            "efile_only_registration_allowed": False,
            "irs_etin_required_before_state_efile": True,
        },
    }


def filing_path_comparison() -> dict[str, Any]:
    return {
        "direct_electronic_filing": {
            "available_now": False,
            "requires": [
                "Authorized IRS e-file Provider approval",
                "Software Developer ATS for each supported form and tax year",
                "Minnesota LOI, substitute forms, ATS, and fraud-lead certification",
            ],
            "blocker": "Minnesota 2026 LOI deadline has passed, and AMICOR is not an authorized e-file provider.",
        },
        "authorized_filing_partnership": {
            "nearer_path": True,
            "requires": [
                "Owner selection of an already authorized IRS and Minnesota transmitter or online provider",
                "Written data-processing and privacy terms",
                "No transmission until partner authorization and owner approval",
            ],
            "amicor_role": "Prepare deterministic calculations and customer-reviewed packages for a certified partner.",
        },
        "recommended_path": "authorized_filing_partnership",
        "transmission_enabled": False,
    }


def calculation_architecture() -> dict[str, Any]:
    return {
        "engine": "deterministic_rules",
        "llm_may_not_compute_tax": True,
        "inputs": ["synthetic_fixture_id", "filing_status", "income_lines", "adjustment_lines", "credit_lines"],
        "outputs": ["agi", "taxable_income", "tax", "payments", "refund_or_amount_owed"],
        "rounding": "IRS whole-dollar half-up; tax table midpoint under $100,000",
        "federal_standard_deduction_2026": {"single": 16100, "married_filing_jointly": 32200},
        "unsupported_scenarios_blocked": True,
        "versioning": "Each rule pack is tax-year and jurisdiction specific",
        "audit": "Every line stores formula id, inputs, and result",
        "transmission": False,
    }


def synthetic_fixtures() -> list[dict[str, Any]]:
    fixtures = [
        {
            "fixture_id": "SYN-TAXPAYER-001",
            "label": "Synthetic single filer",
            "filing_status": "single",
            "tax_year": 2026,
            "wages_cents": 4200000,
            "withholding_cents": 380000,
            "taxpayer_identifier": None,
            "real_person": False,
        },
        {
            "fixture_id": "SYN-TAXPAYER-002",
            "label": "Synthetic married filing jointly",
            "filing_status": "married_filing_jointly",
            "tax_year": 2026,
            "wages_cents": 8800000,
            "withholding_cents": 910000,
            "taxpayer_identifier": None,
            "real_person": False,
        },
    ]
    blob = str(fixtures)
    if TIN_PATTERN.search(blob):
        raise RuntimeError("Synthetic fixtures must not contain taxpayer identifier patterns.")
    return fixtures


def calculate_synthetic(fixture_id: str) -> dict[str, Any]:
    from app.core.nova.tax_ai.calculator import (
        TaxCalculationError,
        calculate_federal_synthetic,
        calculate_minnesota_synthetic,
    )

    fixture = next((row for row in synthetic_fixtures() if row["fixture_id"] == fixture_id), None)
    if fixture is None:
        raise ValueError("Unknown synthetic fixture")
    try:
        federal = calculate_federal_synthetic(fixture)
        minnesota = calculate_minnesota_synthetic(fixture)
    except TaxCalculationError as exc:
        raise ValueError(exc.message) from exc
    return {
        "fixture_id": fixture_id,
        "agi_cents": int(fixture["wages_cents"]),
        "taxable_income_cents": federal["taxable_income_dollars"] * 100,
        "tax_cents": federal["tax_dollars"] * 100,
        "payments_cents": int(fixture["withholding_cents"]),
        "refund_or_amount_owed_cents": federal["refund_or_amount_owed_dollars"] * 100,
        "federal": federal,
        "minnesota": minnesota,
        "rule_pack": "irs-rev-proc-2025-32-and-mn-2026",
        "transmitted": False,
        "tax_advice": False,
        "illustrative_flat_rate": False,
    }


def privacy_requirements() -> dict[str, Any]:
    return {
        "collect_real_taxpayer_identifiers": False,
        "transmit_real_returns": False,
        "store_ssn_or_itin": False,
        "synthetic_fixtures_only": True,
        "voiceledger_records_remain_customer_local_until_export": True,
        "encryption_required_before_any_future_hosted_tax_store": True,
        "access": "owner_and_authorized_preparer_only",
        "retention": "synthetic fixtures may be kept; real taxpayer files are out of scope",
        "speech": "VoiceLedger speech review stays customer-controlled",
        "prohibited": [
            "real SSN, ITIN, ATIN, or EIN collection",
            "MeF or Minnesota production transmission",
            "using production taxpayer data in tests",
        ],
    }


def investment_and_dependencies() -> dict[str, Any]:
    return {
        "additional_spend_authorized_now": 0,
        "regulatory_dependencies": [
            "IRS e-file Provider application and suitability",
            "ATS for each supported federal form",
            "Minnesota software certification, including a future-year LOI",
            "Authorized partner agreement if AMICOR does not transmit",
        ],
        "investments_requiring_owner_decision": [
            "IRS e-file application effort and any IRS or state testing fees if later assessed",
            "Secure hosted tax-record storage, separate from browser-local VoiceLedger",
            "Minnesota 2027 software-provider calendar tracking",
            "Partner due diligence before any filing partnership",
        ],
        "not_started": ["production e-file", "real taxpayer onboarding"],
    }


def foundation_report() -> dict[str, Any]:
    fixtures = synthetic_fixtures()
    return {
        "voiceledger": voiceledger_inventory(),
        "official_requirements": official_requirements(),
        "filing_paths": filing_path_comparison(),
        "architecture": calculation_architecture(),
        "synthetic_fixtures": fixtures,
        "sample_calculation": calculate_synthetic("SYN-TAXPAYER-001"),
        "privacy": privacy_requirements(),
        "investments": investment_and_dependencies(),
        "real_taxpayer_data": False,
        "returns_transmitted": False,
    }
