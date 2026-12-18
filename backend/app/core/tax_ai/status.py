"""Owner-facing Tax AI foundation status. No certification claims."""

from __future__ import annotations

from typing import Any

from app.core.tax_ai.filing_paths import compare_filing_paths
from app.core.tax_ai.fixtures_loader import load_synthetic_taxpayers
from app.core.tax_ai.inventory import build_voiceledger_inventory
from app.core.tax_ai.privacy import PRIVACY_POLICY
from app.core.tax_ai.research import load_research_findings
from app.core.tax_ai.transmission import refuse_transmission


def foundation_status() -> dict[str, Any]:
    taxpayers = load_synthetic_taxpayers()
    return {
        "product": "AMICOR Tax AI Foundation",
        "package": "backend/app/core/tax_ai/",
        "phase": "foundation",
        "synthetic_only": True,
        "fixture_count": len(taxpayers),
        "calculator": {
            "implemented": True,
            "scope": "2026 single standard deduction and simplified unmarried rate-schedule tax",
            "integer_cents": True,
            "llm_math": False,
        },
        "transmission": refuse_transmission(),
        "irs_certified": False,
        "minnesota_certified": False,
        "filing_ready": False,
        "amicor_authorized_efile_provider": False,
        "nova_core_modified": False,
        "delivery_modified": False,
        "freight_modified": False,
        "inventory_summary": build_voiceledger_inventory()["honest_summary"],
        "recommended_path": compare_filing_paths()["recommendation"]["id"],
        "privacy_training_on_taxpayer_data": PRIVACY_POLICY["training"],
        "research_certification_claimed": load_research_findings()["certification_claimed"],
    }
