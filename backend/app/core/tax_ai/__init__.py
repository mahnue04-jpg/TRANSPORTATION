"""Independent AMICOR Tax AI foundation package.

This package is intentionally outside frozen Nova Core, Delivery, and Freight
surfaces. It uses synthetic fixtures only and refuses all return transmission.
"""

from app.core.tax_ai.calculator import (
    TaxCalculationError,
    UnsupportedFormError,
    UnverifiedTableError,
    calculate_synthetic_return,
)
from app.core.tax_ai.filing_paths import compare_filing_paths, recommended_foundation_path
from app.core.tax_ai.inventory import build_voiceledger_inventory
from app.core.tax_ai.privacy import PRIVACY_POLICY
from app.core.tax_ai.research import load_research_findings
from app.core.tax_ai.transmission import TransmissionRefused, refuse_transmission

__all__ = [
    "PRIVACY_POLICY",
    "TaxCalculationError",
    "TransmissionRefused",
    "UnsupportedFormError",
    "UnverifiedTableError",
    "build_voiceledger_inventory",
    "calculate_synthetic_return",
    "compare_filing_paths",
    "load_research_findings",
    "recommended_foundation_path",
    "refuse_transmission",
]
