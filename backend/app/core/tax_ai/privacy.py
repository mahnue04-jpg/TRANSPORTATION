"""Security and privacy requirements for any future Tax AI taxpayer data."""

from __future__ import annotations

PRIVACY_POLICY: dict[str, object] = {
    "scope": "tax_ai_foundation",
    "synthetic_only_now": True,
    "real_taxpayer_data_authorized": False,
    "isolation": [
        "Keep Tax AI outside frozen Nova Core, Delivery, Freight, and Health stores.",
        "Do not write taxpayer records into VoiceLedger browser storage from this package.",
        "Do not mix tax fixtures with production customer databases.",
    ],
    "encryption_at_rest": {
        "required_before_any_real_data": True,
        "recommendation": "Encrypt any future taxpayer store at rest with managed keys; this foundation stores no real taxpayer data.",
        "implemented_now": False,
    },
    "encryption_in_transit": {
        "required_before_any_real_data": True,
        "recommendation": "TLS for any future taxpayer API; filing transmission remains refused.",
    },
    "logging": {
        "log_tins": False,
        "log_ssn_itin_ein": False,
        "redact_pattern": "TIN values must be redacted as [TIN_REDACTED]",
    },
    "retention": {
        "synthetic_fixtures": "Retain in git as non-personal test data.",
        "future_real_returns": "Define a written retention schedule and deletion process before collecting any real return.",
        "voiceledger": "VoiceLedger records remain on the customer device unless the customer exports them.",
    },
    "access_control": {
        "http_api": "Owner-gated read API at /api/nova/tax-ai",
        "least_privilege": True,
        "no_public_taxpayer_endpoint": True,
    },
    "training": {
        "train_models_on_taxpayer_data": False,
        "use_taxpayer_data_for_product_analytics": False,
    },
    "prohibited": [
        "Collecting real SSN, ITIN, EIN, names, or addresses of real people",
        "Transmitting returns to IRS, Minnesota, or any e-file partner",
        "Logging taxpayer identification numbers",
        "Training models on taxpayer data",
    ],
}
