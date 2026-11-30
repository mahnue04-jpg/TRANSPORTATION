"""Central Intelligence controlled release readiness (issue #542).

Read-only rehearsal. Does not deploy, migrate, charge, or send mail.
Production default keeps synthetic fulfillment disabled.
"""

from __future__ import annotations

import os
from typing import Any


ACTIVATION = {
    "required_true": (
        "NOVA_CENTRAL_INTELLIGENCE_ENABLED",
    ),
    "required_false_or_absent_for_initial_release": (
        "NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED",
        "NOVA_STRIPE_LIVE_ENABLED",
        "NOVA_GROWTH_AUTHORIZED_EMAIL",
    ),
    "identity": {
        "proof": "persistent_executive_owner_email_plus_jwt_role_and_organization",
        "executive_emails_env": "NOVA_CI_EXECUTIVE_OWNER_EMAILS",
        "default_executive_email": "admin@amicor.local",
        "durable_approvals": "POST /api/nova/central-intelligence/approvals",
        "client_flag_trusted": False,
        "fixed_header_trusted": False,
        "generic_admin_or_support_insufficient": True,
    },
    "preserve": (
        "Nova Operations production service",
        "AMICOR Health ISF hostname and records",
        "AMICOR Delivery freeze surfaces",
        "Existing databases and billing configuration",
        "Growth engine tables and customer subscriptions",
        "Approved website and Stripe products/prices/webhooks",
        "Do not repeat Growth database migration",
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
        for name in ACTIVATION["required_false_or_absent_for_initial_release"]
        if on(name)
    ]
    return {
        "ok": not missing_true and not unsafe,
        "issue": "542",
        "related_issue": "592",
        "enterprise_issue_593": "deferred",
        "release_mode": "controlled_private_read_only",
        "missing_true": missing_true,
        "unsafe_live_or_synthetic_flags": unsafe,
        "synthetic_fulfillment_must_stay_disabled_initially": True,
        "identity": ACTIVATION["identity"],
        "preserve": list(ACTIVATION["preserve"]),
        "exact_production_activation_requirements": [
            "Owner-authorize manual deploy of the verified CI commit to nova-growth-validation-490 (autoDeploy off)",
            "Set NOVA_CENTRAL_INTELLIGENCE_ENABLED=true after owner authorization",
            "Set NOVA_CI_EXECUTIVE_OWNER_EMAILS to the persistent AMICOR executive owner email(s), e.g. admin@amicor.local",
            "Keep NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED unset/false for the initial private read-only release",
            "Keep NOVA_STRIPE_LIVE_ENABLED=false; do not change Stripe products, prices, webhooks, or keys",
            "Keep NOVA_GROWTH_AUTHORIZED_EMAIL / INBOX unset; verify mailbox readiness only, do not send",
            "Do not repeat the Growth database migration; do not set NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED",
            "Do not unset NOVA_GA_ISOLATED_SKIP_DB_BOOTSTRAP",
            "Do not modify Operations, Health, Delivery production services or customer records",
            "Master Workspace remains private and read-only; mutations require executive JWT + durable POST /approvals",
            "Actual customer fulfillment and external communications stay disabled until separately approved",
            "Enterprise capability upgrade #593 remains deferred",
            "Verify /nova/central-intelligence and GET /api/nova/central-intelligence/workspace after deploy",
        ],
        "required_environment_variables": {
            "NOVA_CENTRAL_INTELLIGENCE_ENABLED": "true after owner approval",
            "NOVA_CI_EXECUTIVE_OWNER_EMAILS": "comma-separated persistent executive owner emails",
            "NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED": "false/unset for initial release",
            "NOVA_STRIPE_LIVE_ENABLED": "false",
            "NOVA_GROWTH_AUTHORIZED_EMAIL": "unset until separately authorized",
        },
        "migration_plan": {
            "required": False,
            "applied": False,
            "repeat_growth_migration": False,
            "note": "Reuse existing Growth/CI tables and nova_ga_audit_events / nova_ga_idempotency_keys",
            "rollback": "Unset NOVA_CENTRAL_INTELLIGENCE_ENABLED; existing Growth/Ops/Health/Delivery services remain",
        },
        "charge": False,
        "live_email": False,
        "deployed": False,
    }
