"""Central Intelligence Master Workspace release readiness (issue #542).

Read-only rehearsal. Does not deploy, migrate, charge, or send mail.
"""

from __future__ import annotations

import os
from typing import Any


ACTIVATION = {
    "required_true": (
        "NOVA_CENTRAL_INTELLIGENCE_ENABLED",
    ),
    "optional_true_for_synthetic_only": (
        "NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED",
    ),
    "required_false_or_absent": (
        "NOVA_STRIPE_LIVE_ENABLED",
        "NOVA_GROWTH_AUTHORIZED_EMAIL",
    ),
    "identity": {
        "proof": "server_side_jwt_owner_role_and_organization",
        "durable_approvals": "POST /api/nova/central-intelligence/approvals",
        "client_flag_trusted": False,
        "fixed_header_trusted": False,
    },
    "preserve": (
        "Nova Operations production service",
        "AMICOR Health ISF hostname and records",
        "AMICOR Delivery freeze surfaces",
        "Existing databases and billing configuration",
        "Growth engine tables and customer subscriptions",
        "Approved website and Stripe products/prices/webhooks",
    ),
    "deferred": ("enterprise_issue_593",),
}


def rehearse_activation(environment: dict[str, str] | None = None) -> dict[str, Any]:
    env = {str(k): str(v) for k, v in (environment or os.environ).items()}

    def on(name: str) -> bool:
        return env.get(name, "").strip().lower() in {"1", "true", "yes", "on"}

    missing_true = [name for name in ACTIVATION["required_true"] if not on(name)]
    unsafe = [name for name in ACTIVATION["required_false_or_absent"] if on(name)]
    return {
        "ok": not missing_true and not unsafe,
        "issue": "542",
        "related_issue": "592",
        "enterprise_issue_593": "deferred",
        "missing_true": missing_true,
        "unsafe_live_flags": unsafe,
        "synthetic_fulfillment_optional": not on("NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED"),
        "identity": ACTIVATION["identity"],
        "preserve": list(ACTIVATION["preserve"]),
        "exact_production_activation_requirements": [
            "Owner-approve manual deploy of the CI Master Workspace commit to nova-growth-validation-490 (autoDeploy off)",
            "Set NOVA_CENTRAL_INTELLIGENCE_ENABLED=true on the Growth/CI host only after owner approval",
            "Leave NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED unset/false unless owner authorizes isolated synthetic Ops rehearsals",
            "Keep NOVA_STRIPE_LIVE_ENABLED=false; do not change Stripe products, prices, webhooks, or keys",
            "Keep NOVA_GROWTH_AUTHORIZED_EMAIL / INBOX unset until mailbox send-as is separately authorized",
            "Do not set NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED; do not unset NOVA_GA_ISOLATED_SKIP_DB_BOOTSTRAP",
            "Do not modify Operations, Health, Delivery production services or customer records",
            "Authorize mutations only via authenticated executive JWT + durable POST /approvals records",
            "Do not treat client owner_approved flags or fixed authorization headers as identity proof",
            "Dashboard remains read-only; fulfillment connect is synthetic-isolated and advisory-only",
            "Enterprise capability upgrade #593 remains deferred",
            "Verify /nova/central-intelligence and GET /api/nova/central-intelligence/workspace after deploy",
        ],
        "required_environment_variables": {
            "NOVA_CENTRAL_INTELLIGENCE_ENABLED": "true after owner approval",
            "NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED": "optional; synthetic Ops only",
            "NOVA_STRIPE_LIVE_ENABLED": "false",
            "NOVA_GROWTH_AUTHORIZED_EMAIL": "unset until separately authorized",
        },
        "migration_plan": {
            "required": False,
            "applied": False,
            "note": "Future product persistence reuses nova_ga_audit_events; no production migration applied",
            "rollback": "Unset NOVA_CENTRAL_INTELLIGENCE_ENABLED; existing Growth/Ops/Health/Delivery services remain",
        },
        "charge": False,
        "live_email": False,
        "deployed": False,
    }
