"""Working owner connection controls — exact credentials and authorization steps."""

from __future__ import annotations

from typing import Any

from app.core.nova.central_intelligence.marketing_acquisition.adapters.google import (
    google_owner_authorization_workflow,
)
from app.core.nova.central_intelligence.marketing_acquisition.adapters.metricool import (
    credential_requirements as metricool_requirements,
)


def owner_connection_controls(*, connection_setup: dict[str, Any] | None = None) -> dict[str, Any]:
    metricool = metricool_requirements()
    google = google_owner_authorization_workflow()
    setup = connection_setup or {}
    return {
        "title": "Owner connection controls",
        "connection_status_rule": (
            "successfully_connected requires a successful authorized API retrieval. "
            "Credential presence alone never marks a connector operational."
        ),
        "canonical_states": list(setup.get("states") or [
            "unconfigured",
            "authorized",
            "successfully_connected",
            "failed",
            "expired",
        ]),
        "state_counts": setup.get("counts") or {},
        "metricool": {
            "service": "Metricool",
            "exact_credentials": {
                "required": list(metricool.get("required_env") or []),
                "optional": list(metricool.get("optional_env") or []),
                "auth_header": metricool.get("header"),
            },
            "authorization_instructions": list(metricool.get("owner_steps") or []),
            "subscription_limitation": metricool.get("subscription"),
            "supported_operations": list(metricool.get("supported_operations") or []),
            "blocked_operations": list(metricool.get("blocked_operations") or []),
            "verify_with": "POST /api/nova/central-intelligence/marketing-acquisition/sync",
            "purchase_attempted_by_nova": False,
        },
        "google": {
            "service": "Google ecosystem",
            "oauth_app_credentials": list(google.get("required_env_oauth_app") or []),
            "credential_presence": google.get("credential_presence") or {},
            "authorized_redirect_uri": google.get("authorized_redirect_uri"),
            "connect_endpoint": google.get("connect_endpoint")
            or "POST /api/nova/central-intelligence/google-oauth/start",
            "per_service_credentials": google.get("required_env_per_service") or {},
            "scopes_by_connector": google.get("scopes_by_connector") or {},
            "authorization_instructions": list(google.get("owner_steps") or []),
            "publishing": google.get("publishing") or {},
            "maps_enabled": False,
            "org_binding_env": "NOVA_CI_GOOGLE_BOUND_ORG_ID",
            "business_mailbox_env": ["NOVA_GROWTH_AUTHORIZED_EMAIL", "NOVA_GROWTH_AUTHORIZED_INBOX"],
            "verify_with": "POST /api/nova/central-intelligence/marketing-acquisition/sync",
            "blocked": list(google.get("blocked") or []),
        },
        "secure_rules": list(setup.get("secure_setup_rules") or [])
        + [
            "Never paste tokens into the Master Workspace UI",
            "Use Connect Google account for PKCE + signed-state authorization",
            "After connecting, run marketing sync and confirm connection_state=successfully_connected",
            "Testing mode refresh tokens expire in ~7 days — Production publishing is required for permanent autonomy",
        ],
    }
