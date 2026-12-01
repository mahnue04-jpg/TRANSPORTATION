"""Normalize connector lifecycle states for Central Intelligence UI."""

from __future__ import annotations

from typing import Any

# Canonical states required by owner setup surface.
CANONICAL_STATES = (
    "unconfigured",
    "authorized",
    "successfully_connected",
    "failed",
    "expired",
)


def normalize_connection_state(row: dict[str, Any] | None) -> str:
    """Map adapter/status fields onto the five canonical UI states.

    successfully_connected requires evidence of a successful authorized API retrieval.
    Credential presence alone is never enough.
    """
    data = row or {}
    status = str(data.get("connection_state") or data.get("status") or "").lower()
    failure = data.get("failure") or {}
    failure_code = str(failure.get("code") or "").lower() if isinstance(failure, dict) else ""
    retrieval_ok = bool(
        data.get("last_successful_sync_utc")
        or data.get("retrieval_succeeded") is True
        or (
            data.get("operational") is True
            and status
            in {
                "connected_readonly",
                "connected_via_metricool_readonly",
                "successfully_connected",
                "permitted_public_research_via_existing_discovery",
            }
        )
    )

    if status == "permitted_public_research_via_existing_discovery" and data.get("operational") is True:
        return "successfully_connected"

    if retrieval_ok and data.get("operational") is True and status in {
        "connected_readonly",
        "connected_via_metricool_readonly",
        "successfully_connected",
    }:
        return "successfully_connected"

    if status in {"expired", "token_expired"} or "expired" in failure_code:
        return "expired"

    if status in {
        "auth_failed",
        "auth_or_api_failed",
        "api_failed",
        "failed",
        "blocked_cross_account",
        "entitlement_denied",
        "plan_insufficient",
    } or failure_code:
        if status in {"unconfigured", "absent", "configured_not_probed", "authorized"} and not failure_code:
            pass
        elif status not in {"unconfigured", "absent", "content_prep_only", "configured_not_probed", "configured_cost_gated"}:
            return "failed"
        elif failure_code and status not in {"unconfigured", "absent", "content_prep_only"}:
            return "failed"

    if status in {"authorized", "configured_not_probed", "credentials_present", "authorized_awaiting_probe"}:
        return "authorized"
    if data.get("credentials_configured") and status in {
        "configured_cost_gated",
        "metricool_connected_network_unlisted",
        "see_google_ecosystem_gbp_api",
    }:
        return "authorized"
    if data.get("credentials_configured") and not data.get("operational") and status not in {
        "auth_failed",
        "auth_or_api_failed",
        "api_failed",
        "failed",
        "expired",
        "entitlement_denied",
        "plan_insufficient",
        "blocked_cross_account",
    }:
        # Credentials present but not yet proven connected.
        if status in {"unconfigured", "absent"}:
            return "unconfigured"
        return "authorized"

    if status in {"unconfigured", "absent", "content_prep_only", "taxonomy_ready_api_absent"}:
        return "unconfigured"
    if failure_code in {"missing_credentials", "missing_integration"}:
        return "unconfigured"
    if status in {"auth_failed", "auth_or_api_failed", "api_failed", "blocked_cross_account", "entitlement_denied"}:
        return "failed"
    return "unconfigured"


def annotate_connector_row(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    state = normalize_connection_state(out)
    out["connection_state"] = state
    out["connection_state_label"] = {
        "unconfigured": "Unconfigured",
        "authorized": "Authorized (awaiting successful retrieval)",
        "successfully_connected": "Successfully connected",
        "failed": "Failed",
        "expired": "Expired",
    }.get(state, state)
    # Never report unconfigured as operational.
    if state != "successfully_connected":
        out["operational"] = False
        if state == "unconfigured":
            out["hosted_runtime_ready"] = False
    return out


def connection_setup_board(connectors: list[dict[str, Any]]) -> dict[str, Any]:
    annotated = [annotate_connector_row(row) for row in connectors]
    by_state: dict[str, list[dict[str, Any]]] = {s: [] for s in CANONICAL_STATES}
    for row in annotated:
        by_state[row["connection_state"]].append(
            {
                "platform": row.get("platform"),
                "connection_state": row["connection_state"],
                "status": row.get("status"),
                "failure": row.get("failure"),
                "last_successful_sync_utc": row.get("last_successful_sync_utc"),
                "setup_hint": (row.get("credential_requirements") or {}).get("owner_steps")
                or row.get("platform_restrictions"),
            }
        )
    return {
        "states": list(CANONICAL_STATES),
        "connectors": annotated,
        "by_state": by_state,
        "counts": {s: len(by_state[s]) for s in CANONICAL_STATES},
        "secure_setup_rules": [
            "Never paste tokens into chat, tickets, or dashboard fields that echo responses",
            "Store secrets only in Render env or org-bound IntegrationAccount rows",
            "Use a dedicated business Google account — not personal or healthcare mailboxes",
            "Unconfigured connectors are never shown as operational",
        ],
    }
