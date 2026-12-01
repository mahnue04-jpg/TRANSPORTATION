"""Honest connector audits backed by live adapter probes when credentials exist.

Presence of an environment variable is not proof of a working hosted connection.
ChatGPT / Cursor plugin sessions do not transfer to Nova's Render runtime.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.marketing_acquisition.adapters.google import (
    google_owner_authorization_workflow,
    retrieve_google_ecosystem,
)
from app.core.nova.central_intelligence.marketing_acquisition.adapters.metricool import (
    credential_requirements as metricool_requirements,
    retrieve_metricool,
)
from app.core.nova.central_intelligence.marketing_acquisition.connection_states import (
    annotate_connector_row,
    connection_setup_board,
)


def _present(*names: str) -> bool:
    return any(bool(str(os.getenv(name) or "").strip()) for name in names)


def _env_names_present(names: tuple[str, ...]) -> list[str]:
    return [name for name in names if bool(str(os.getenv(name) or "").strip())]


def _social_from_metricool(metricool: dict[str, Any]) -> list[dict[str, Any]]:
    networks = {str(n.get("network") or "").lower(): n for n in (metricool.get("connected_networks") or [])}
    publish_blocked = ["publish_post", "boost_paid", "delete_remote_content", "fake_engagement"]

    def row(platform: str, aliases: tuple[str, ...], *, notes: str) -> dict[str, Any]:
        hit = None
        for alias in aliases:
            if alias in networks:
                hit = networks[alias]
                break
        via_metricool = bool(hit) and metricool.get("operational") is True
        status = "connected_via_metricool_readonly" if via_metricool else (
            "metricool_connected_network_unlisted" if metricool.get("operational") else "content_prep_only"
        )
        if not metricool.get("credentials_configured") and not via_metricool:
            status = "content_prep_only"
        return {
            "platform": platform,
            "category": "social",
            "status": status,
            "credential_env_checked": list(metricool_requirements()["required_env"]),
            "credential_env_present": _env_names_present(tuple(metricool_requirements()["required_env"])),
            "credentials_configured": via_metricool or metricool.get("credentials_configured") is True,
            "hosted_runtime_ready": via_metricool,
            "operational": via_metricool,
            "supported_actions": ["metricool_analytics_read", "creative_studio_caption", "export_package"]
            if via_metricool
            else ["creative_studio_caption", "export_package"],
            "blocked_actions": publish_blocked,
            "access_renewal": "metricool_account_settings_api_token",
            "platform_restrictions": notes,
            "potential_charges": "none_confirmed_for_readonly",
            "chatgpt_plugin_transferable": False,
            "last_successful_sync_utc": metricool.get("last_successful_sync_utc") if via_metricool else None,
            "fabricated_connection": False,
            "metricool_account": (hit or {}).get("account") if hit else None,
        }

    return [
        row(
            "Facebook",
            ("facebook", "fb", "meta"),
            notes="Read-only via Metricool when brand lists Facebook. No Meta Graph publish path.",
        ),
        row(
            "Instagram",
            ("instagram", "ig"),
            notes="Read-only via Metricool. Captions are not clickable; Website field prep only.",
        ),
        row(
            "TikTok",
            ("tiktok",),
            notes="Read-only via Metricool when connected in Metricool brand.",
        ),
        row(
            "YouTube",
            ("youtube",),
            notes="Read-only via Metricool. Direct YouTube Data API upload remains blocked.",
        ),
        row(
            "Pinterest",
            ("pinterest",),
            notes="Read-only via Metricool when Pinterest is linked on the brand.",
        ),
        {
            "platform": "LinkedIn",
            "category": "social",
            "status": "content_prep_only",
            "credential_env_checked": ["LINKEDIN_ACCESS_TOKEN"],
            "credential_env_present": _env_names_present(("LINKEDIN_ACCESS_TOKEN",)),
            "credentials_configured": _present("LINKEDIN_ACCESS_TOKEN"),
            "hosted_runtime_ready": False,
            "operational": False,
            "supported_actions": ["creative_studio_professional_copy", "export_package"],
            "blocked_actions": publish_blocked,
            "access_renewal": "linkedin_developer_app",
            "platform_restrictions": "Professional copy generation only unless linked in Metricool.",
            "potential_charges": "none_confirmed",
            "chatgpt_plugin_transferable": False,
            "last_successful_sync_utc": None,
            "fabricated_connection": False,
        },
        {
            "platform": "Google Business Profile",
            "category": "social",
            "status": "see_google_ecosystem_gbp_api",
            "credential_env_checked": ["GBP_ACCOUNT_ID"],
            "credential_env_present": _env_names_present(("GBP_ACCOUNT_ID",)),
            "credentials_configured": _present("GBP_ACCOUNT_ID"),
            "hosted_runtime_ready": False,
            "operational": False,
            "supported_actions": [],
            "blocked_actions": ["post_update", "reply_review", "edit_listing"],
            "access_renewal": "google_oauth",
            "platform_restrictions": "Use Google Business Profile API connector in google ecosystem audit.",
            "potential_charges": "API quotas may apply",
            "chatgpt_plugin_transferable": False,
            "last_successful_sync_utc": None,
            "fabricated_connection": False,
        },
    ]


def _metricool_row(metricool: dict[str, Any]) -> dict[str, Any]:
    req = metricool_requirements()
    return {
        "platform": "Metricool",
        "category": "scheduler",
        "status": metricool.get("status") or "absent",
        "credential_env_checked": list(req["required_env"]) + list(req["optional_env"]),
        "credential_env_present": _env_names_present(tuple(req["required_env"] + req["optional_env"])),
        "credentials_configured": bool(metricool.get("credentials_configured")),
        "hosted_runtime_ready": bool(metricool.get("hosted_runtime_ready")),
        "operational": bool(metricool.get("operational")),
        "supported_actions": list(metricool.get("supported_actions") or req["supported_operations"]),
        "blocked_actions": list(metricool.get("blocked_actions") or req["blocked_operations"]),
        "access_renewal": "metricool_account_settings_api_token",
        "platform_restrictions": req["subscription"],
        "potential_charges": req["potential_charges"],
        "chatgpt_plugin_transferable": False,
        "last_successful_sync_utc": metricool.get("last_successful_sync_utc"),
        "fabricated_connection": False,
        "brands_count": len(metricool.get("brands") or []),
        "connected_networks": metricool.get("connected_networks") or [],
        "failure": metricool.get("failure"),
        "credential_requirements": req,
    }


def audit_all_connectors(
    db: Session | None = None,
    *,
    organization_id: str | None = None,
    actor_user_id: str | None = None,
    attempt_live: bool = True,
) -> dict[str, Any]:
    metricool = retrieve_metricool(attempt_live=attempt_live)
    google_bundle = retrieve_google_ecosystem(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        attempt_live=attempt_live,
    )
    social = [annotate_connector_row(r) for r in _social_from_metricool(metricool)]
    social.append(annotate_connector_row(_metricool_row(metricool)))
    google = [annotate_connector_row(r) for r in (google_bundle.get("connectors") or [])]
    all_rows = social + google
    setup = connection_setup_board(all_rows)
    ready = [r for r in all_rows if r.get("connection_state") == "successfully_connected"]
    # Only count as operational when adapters confirmed success — not env presence.
    operational = [r for r in all_rows if r.get("operational") is True and r.get("connection_state") == "successfully_connected"]
    missing = []
    for r in all_rows:
        if r.get("operational"):
            continue
        if r.get("status") in {
            "permitted_public_research_via_existing_discovery",
            "connected_via_metricool_readonly",
            "connected_readonly",
        }:
            continue
        missing.append(
            {
                "platform": r.get("platform"),
                "status": r.get("status"),
                "missing_env": [
                    n
                    for n in (r.get("credential_env_checked") or [])
                    if n not in (r.get("credential_env_present") or [])
                ],
                "notes": r.get("platform_restrictions") or (r.get("failure") or {}).get("detail"),
                "potential_charges": r.get("potential_charges"),
                "failure": r.get("failure"),
            }
        )
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "social": social,
        "google": google,
        "metricool": metricool,
        "google_retrieval": {
            "operational_count": google_bundle.get("operational_count"),
            "shared_oauth_refresh_configured": google_bundle.get("shared_oauth_refresh_configured"),
            "shared_oauth_refresh_ok": google_bundle.get("shared_oauth_refresh_ok"),
            "shared_oauth_error": google_bundle.get("shared_oauth_error"),
        },
        "connected_count": len(operational),
        "hosted_ready_count": len(ready),
        "audited_count": len(all_rows),
        "metricool_integrated": bool(metricool.get("operational")),
        "metricool_entitlement_probe": metricool.get("entitlement_probe"),
        "external_publishing_enabled": False,
        "unauthorized_scraping": False,
        "chatgpt_plugin_access_transfers_to_hosted_runtime": False,
        "missing_or_incomplete": missing,
        "connection_setup": setup,
        "owner_authorization_workflow": google_owner_authorization_workflow(),
        "maps_enabled": False,
        "organization_id": organization_id,
        "owner_actions": (
            list((metricool.get("credential_requirements") or {}).get("owner_steps") or [])
            + list(google_owner_authorization_workflow().get("owner_steps") or [])
            + [
                "Google Maps stays disabled — do not enable Places billing",
                "Authorize publishing separately — content preparation is not publication",
                "Keep live email send, customer charges, tender submission, and auto-accept disabled until explicitly approved",
            ]
        ),
    }
