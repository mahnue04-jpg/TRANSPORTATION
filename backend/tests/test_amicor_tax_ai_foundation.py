"""AMICOR Tax AI foundation: inventory honesty, synthetic fixtures, calculator, transmission refusal."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.tax_ai.calculator import calculate_from_inputs, calculate_synthetic_return
from app.core.tax_ai.errors import IdentifierRejected, UnsupportedFormError, UnverifiedTableError
from app.core.tax_ai.filing_paths import compare_filing_paths, recommended_foundation_path
from app.core.tax_ai.fixtures_loader import load_synthetic_taxpayers
from app.core.tax_ai.identifiers import require_synthetic_identifier, validate_synthetic_taxpayer
from app.core.tax_ai.inventory import build_voiceledger_inventory
from app.core.tax_ai.privacy import PRIVACY_POLICY
from app.core.tax_ai.research import load_research_findings
from app.core.tax_ai.status import foundation_status
from app.core.tax_ai.tables import get_tax_year_table
from app.core.tax_ai.transmission import TransmissionRefused, refuse_transmission, transmit_return

REPO_ROOT = Path(__file__).resolve().parents[2]
PROHIBITED_CLAIMS = (
    "irs certified",
    "minnesota certified",
    "filing-ready",
    "filing ready",
    "authorized e-file provider",
    "authorized efile provider",
)


def test_inventory_honesty_records_present_and_absent_capabilities():
    inventory = build_voiceledger_inventory(REPO_ROOT)
    assert inventory["hosted_product_code_in_this_repo"] is False
    assert inventory["absent"]["tax_engine"] is False
    assert inventory["absent"]["e_file"] is False
    assert inventory["absent"]["server_side_taxpayer_store"] is False
    assert inventory["absent"]["voiceledger_hosted_product_source_in_this_repo"] is False
    assert inventory["present"]["nci_optional_file_ingest"] is True
    assert inventory["present"]["nci_ingest_requires_env_path"] is True
    assert inventory["present"]["live_sales_disabled_on_product_page"] is True
    assert inventory["central_intelligence"]["ingests_voiceledger_events_only_when"] == "NOVA_NCI_REPORT_PATH"
    assert "no e-file" in inventory["honest_summary"]
    assert inventory["staging_preview"]["records_stay_on_device"] is True
    assert inventory["tax_ai_foundation_boundary"]["transmission_authorized"] is False


def test_synthetic_only_fixtures():
    taxpayers = load_synthetic_taxpayers()
    assert len(taxpayers) >= 3
    ids = {item["taxpayer_id"] for item in taxpayers}
    ssns = {item["ssn"] for item in taxpayers}
    assert "SYN-TAXPAYER-001" in ids
    assert "000-00-0001" in ssns
    for item in taxpayers:
        assert item["synthetic"] is True
        assert item["real_person"] is False
        assert item["taxpayer_id"].startswith("SYN-TAXPAYER-")
        assert item["ssn"].startswith("000-00-")
        assert item["display_name"].startswith("Synthetic ")
        validate_synthetic_taxpayer(item)


def test_rejects_real_looking_identifier_collection():
    with pytest.raises(IdentifierRejected):
        require_synthetic_identifier("ssn", "123-45-6789")
    with pytest.raises(IdentifierRejected):
        require_synthetic_identifier("itin", "912-70-1234")
    with pytest.raises(IdentifierRejected):
        require_synthetic_identifier("ein", "12-3456789")
    with pytest.raises(IdentifierRejected):
        validate_synthetic_taxpayer(
            {
                "taxpayer_id": "REAL-1",
                "ssn": "123-45-6789",
                "display_name": "Jane Doe",
                "address": "1 Main Street",
                "real_person": True,
            }
        )
    accepted = require_synthetic_identifier("ssn", "000-00-0001")
    assert accepted == "000-00-0001"


def test_deterministic_calculator_reproducibility():
    first = calculate_synthetic_return("SYN-TAXPAYER-001")
    second = calculate_synthetic_return("SYN-TAXPAYER-001")
    assert first == second
    assert first["standard_deduction_cents"] == 1_610_000
    assert first["taxable_income_cents"] == 2_390_000
    assert first["simplified_income_tax_cents"] == 262_000
    assert first["fixture_expectation_matched"] is True
    assert first["llm_math"] is False
    assert first["filing_ready"] is False
    zero = calculate_synthetic_return("SYN-TAXPAYER-002")
    assert zero["taxable_income_cents"] == 0
    assert zero["simplified_income_tax_cents"] == 0
    third = calculate_synthetic_return("SYN-TAXPAYER-003")
    assert third["taxable_income_cents"] == 5_390_000
    assert third["simplified_income_tax_cents"] == 657_000


def test_unsupported_form_and_unverified_table_fail_closed():
    with pytest.raises(UnsupportedFormError):
        calculate_from_inputs(
            tax_year=2026,
            filing_status="single",
            form_id="minnesota_m1",
            adjusted_gross_income_cents=4_000_000,
        )
    with pytest.raises(UnsupportedFormError):
        calculate_from_inputs(
            tax_year=2026,
            filing_status="married_filing_jointly",
            form_id="foundation_1040_single_standard_deduction",
            adjusted_gross_income_cents=4_000_000,
        )
    with pytest.raises(UnverifiedTableError) as exc:
        get_tax_year_table(2025)
    assert exc.value.blocker == "unverified_table"


def test_transmission_refused():
    refused = refuse_transmission({"return": "synthetic"})
    assert refused["transmitted"] is False
    assert refused["irs"] is False
    assert refused["minnesota"] is False
    assert refused["efile_partner"] is False
    with pytest.raises(TransmissionRefused):
        transmit_return()


def test_no_certification_claims_in_status_research_or_docs():
    status = foundation_status()
    research = load_research_findings()
    paths = compare_filing_paths()
    recommendation = recommended_foundation_path()
    blobs = [
        str(status).lower(),
        str(research).lower(),
        str(paths).lower(),
        str(recommendation).lower(),
        str(PRIVACY_POLICY).lower(),
    ]
    docs = [
        REPO_ROOT / "docs" / "AMICOR_TAX_AI_FOUNDATION.md",
        REPO_ROOT / "docs" / "AMICOR_TAX_AI_INVESTMENT_RECOMMENDATIONS.md",
    ]
    for path in docs:
        blobs.append(path.read_text(encoding="utf-8").lower())
    assert status["irs_certified"] is False
    assert status["minnesota_certified"] is False
    assert status["filing_ready"] is False
    assert status["amicor_authorized_efile_provider"] is False
    assert research["certification_claimed"] is False
    assert research["loi_or_efile_application_submitted"] is False
    affirmative_claims = (
        "we are irs certified",
        "amicor is irs certified",
        "amicor is minnesota certified",
        "amicor is filing-ready",
        "amicor is filing ready",
        "this product is filing-ready",
        "return was filed with the irs",
        "successfully transmitted to the irs",
    )
    for blob in blobs:
        for claim in affirmative_claims:
            assert claim not in blob
        assert "amicor is an authorized e-file provider today" not in blob
    foundation_doc = docs[0].read_text(encoding="utf-8")
    assert "does **not** claim IRS certification" in foundation_doc
    assert "AMICOR is not an authorized e-file provider" in foundation_doc
    assert "TY2026 LOI window has closed" in foundation_doc
    investment = docs[1].read_text(encoding="utf-8")
    assert "Recommendations for Saye" in investment
    assert "Recommendations for Sherita" in investment
    assert "Additional spend is **not authorized**" in investment


def _client(monkeypatch: pytest.MonkeyPatch, *, owner: bool, override_auth: bool = True) -> TestClient:
    from app.auth import UserContext, get_current_user_context
    from app.core.tax_ai.router import require_tax_ai_access, router

    monkeypatch.setenv("TAX_AI_OWNER_EMAILS", "owner@amicor.test")
    app = FastAPI()
    app.include_router(router)
    if override_auth:
        app.dependency_overrides[require_tax_ai_access] = lambda: None
        app.dependency_overrides[get_current_user_context] = lambda: UserContext(
            user_id="owner-1" if owner else "staff-1",
            email="owner@amicor.test" if owner else "staff@amicor.test",
            role="admin",
            organization_id="org-tax-ai-http",
        )
    return TestClient(app)


def test_http_owner_read_api_and_transmission_refused(monkeypatch: pytest.MonkeyPatch):
    owner = _client(monkeypatch, owner=True)
    status = owner.get("/api/nova/tax-ai/status")
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["synthetic_only"] is True
    assert body["irs_certified"] is False
    assert body["filing_ready"] is False
    calc = owner.post("/api/nova/tax-ai/calculate", json={"taxpayer_id": "SYN-TAXPAYER-001"})
    assert calc.status_code == 200, calc.text
    assert calc.json()["simplified_income_tax_cents"] == 262_000
    rejected = owner.post(
        "/api/nova/tax-ai/identifiers/validate",
        json={"kind": "ssn", "value": "123-45-6789"},
    )
    assert rejected.status_code == 400
    for path in ("/api/nova/tax-ai/file", "/api/nova/tax-ai/transmit", "/api/nova/tax-ai/efile"):
        refused = owner.post(path)
        assert refused.status_code == 200, refused.text
        payload = refused.json()
        assert payload["transmitted"] is False
        assert payload["irs"] is False
        assert payload["minnesota"] is False


def test_http_non_owner_blocked(monkeypatch: pytest.MonkeyPatch):
    staff = _client(monkeypatch, owner=False)
    blocked = staff.get("/api/nova/tax-ai/status")
    assert blocked.status_code == 403
