"""Preserve government procurement monitoring.

Status checks stay local. A permitted probe may read the public Minnesota OSP
pages, which require no login and no fee. SAM.gov stays read-only and is
fetched only when an existing SAM_GOV_API_KEY is already configured. Key
material is never returned. Paid providers are not called.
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
            "requires_fee": False,
        },
        "minnesota_osp": {
            "module_present": minnesota_wired,
            "mode": "read_only_public_discovery",
            "requires_login": False,
            "requires_fee": False,
        },
        "priority": "after_private_sector",
        "note": (
            "Government procurement monitoring remains available. "
            "Commercial-first ranking places private-sector paying customers ahead of government listings. "
            "This status check does not fetch SAM.gov or Minnesota OSP."
        ),
    }


def _safe_titles(rows: list[dict[str, Any]], limit: int = 3) -> list[str]:
    titles: list[str] = []
    for row in rows:
        title = str(row.get("title") or "").strip()
        if title:
            titles.append(title[:180])
        if len(titles) >= limit:
            break
    return titles


def probe_permitted_monitoring(*, fetch_sam_if_configured: bool = True) -> dict[str, Any]:
    status = government_monitoring_status()
    minnesota: dict[str, Any] = {
        "attempted": True,
        "method": "public_page_get",
        "requires_login": False,
        "requires_fee": False,
        "ok": False,
        "listing_count": 0,
        "sample_titles": [],
    }
    try:
        from app.core.nova.v3.multi_source_discovery import MinnesotaOspLiveProvider

        rows = MinnesotaOspLiveProvider()._load()
        minnesota["ok"] = True
        minnesota["listing_count"] = len(rows)
        minnesota["sample_titles"] = _safe_titles(rows)
    except Exception as exc:
        minnesota["ok"] = False
        minnesota["error_type"] = type(exc).__name__

    sam: dict[str, Any] = {
        "attempted": False,
        "method": "read_only_api",
        "requires_fee": False,
        "key_configured": bool(status["sam_gov"]["key_configured"]),
        "key_value_returned": False,
        "ok": False,
        "listing_count": 0,
    }
    if not sam["key_configured"]:
        sam["skipped"] = "api_key_missing"
        sam["module_present"] = bool(status["sam_gov"]["module_present"])
    elif fetch_sam_if_configured:
        sam["attempted"] = True
        try:
            from app.core.nova.v3.multi_source_discovery import SamGovLiveProvider

            rows = SamGovLiveProvider().search("software", limit=3)
            sam["ok"] = True
            sam["listing_count"] = len(rows)
            sam["sample_titles"] = _safe_titles(rows)
        except Exception as exc:
            sam["ok"] = False
            sam["error_type"] = type(exc).__name__

    return {
        **status,
        "fetch_performed": True,
        "paid_api_calls": False,
        "live_submission": False,
        "minnesota_probe": minnesota,
        "sam_probe": sam,
        "monitoring_functional": bool(minnesota.get("ok")) or bool(sam.get("ok")),
    }
