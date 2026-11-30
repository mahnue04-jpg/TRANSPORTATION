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
    "owner_header": {
        "name": "X-Amicor-Ci-Owner-Authorization",
        "value": "owner-approved",
        "required_env_default": "NOVA_CI_OWNER_HEADER_REQUIRED=true",
    },
    "preserve": (
        "Nova Operations production service",
        "AMICOR Health ISF hostname and records",
        "AMICOR Delivery freeze surfaces",
        "Existing databases and billing configuration",
        "Growth engine tables and customer subscriptions",
    ),
    "deferred": ("enterprise_issue_593",),
}


def rehearse_activation(environment: dict[str, str] | None = None) -> dict[str, Any]:
    env = {str(k): str(v) for k, v in (environment or os.environ).items()}

    def on(name: str) -> bool:
        return env.get(name, "").strip().lower() in {"1", "true", "yes", "on"}

    missing_true = [name for name in ACTIVATION["required_true"] if not on(name)]
    unsafe = [
        name
        for name in ACTIVATION["required_false_or_absent"]
        if on(name)
    ]
    return {
        "ok": not missing_true and not unsafe,
        "issue": "542",
        "enterprise_issue_593": "deferred",
        "missing_true": missing_true,
        "unsafe_live_flags": unsafe,
        "synthetic_fulfillment_optional": not on("NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED"),
        "owner_authorization_header": ACTIVATION["owner_header"],
        "preserve": list(ACTIVATION["preserve"]),
        "exact_production_activation_requirements": [
            "Owner-approve manual deploy of the CI Master Workspace commit to nova-growth-validation-490 (autoDeploy off)",
            "Set NOVA_CENTRAL_INTELLIGENCE_ENABLED=true on the Growth/CI host only after owner approval",
            "Keep NOVA_CI_OWNER_HEADER_REQUIRED=true (mutations need X-Amicor-Ci-Owner-Authorization: owner-approved)",
            "Leave NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED unset/false unless owner authorizes isolated synthetic Ops rehearsals",
            "Keep NOVA_STRIPE_LIVE_ENABLED=false; do not change Stripe products, prices, webhooks, or keys",
            "Keep NOVA_GROWTH_AUTHORIZED_EMAIL / INBOX unset until mailbox send-as is separately authorized",
            "Do not set NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED; do not unset NOVA_GA_ISOLATED_SKIP_DB_BOOTSTRAP",
            "Do not modify Operations, Health, Delivery production services or customer records",
            "Dashboard remains read-only; fulfillment connect is synthetic-isolated and advisory-only",
            "Enterprise capability upgrade #593 remains deferred",
            "Verify /nova/central-intelligence and GET /api/nova/central-intelligence/workspace after deploy",
        ],
        "charge": False,
        "live_email": False,
        "deployed": False,
    }
