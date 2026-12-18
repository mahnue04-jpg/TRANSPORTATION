"""Preserve government procurement monitoring without live fetches.

Reports whether existing SAM.gov and Minnesota OSP monitors are wired.
Never returns key material and never calls paid or external APIs.
"""

from __future__ import annotations

from typing import Any


def government_monitoring_status() -> dict[str, Any]:
    sam_configured = False
    minnesota_wired = False
    sam_module = False
    try:
        from app.core.nova.v3.multi_source_discovery import (  # type: ignore
            MinnesotaOspLiveProvider,
            sam_gov_key_configured,
        )

        sam_module = True
        sam_configured = bool(sam_gov_key_configured())
        minnesota_wired = MinnesotaOspLiveProvider is not None
    except Exception:
        sam_module = False
    return {
        "preserved": True,
        "monitoring_enabled": True,
        "fetch_performed": False,
        "paid_api_calls": False,
        "live_submission": False,
        "sam_gov": {
            "module_present": sam_module,
            "key_configured": sam_configured,
            "key_value_returned": False,
            "mode": "read_only_discovery",
        },
        "minnesota_osp": {
            "module_present": minnesota_wired,
            "mode": "read_only_public_discovery",
        },
        "priority": "after_private_sector",
        "note": (
            "Government procurement monitoring remains available. "
            "Commercial-first ranking places private-sector paying customers ahead of government listings. "
            "This status check does not fetch SAM.gov or Minnesota OSP."
        ),
    }
