"""Execute (not merely prepare) hosted customer acceptance for Growth TEST offers.

Runs the supervised $49 / $99 TEST workflow and returns an executed scorecard.
Never enables live Stripe, outreach, or production deploy.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .commerce_growth_customer_acceptance import prepare_hosted_customer_acceptance
from .commerce_growth_test_workflows import (
    SupervisedOfferTestInputs,
    run_supervised_offer_test_workflow,
)


def execute_hosted_customer_acceptance(
    ctx,
    *,
    authorized_scope,
    owner_authenticated,
    now,
    inputs: SupervisedOfferTestInputs,
    private_delivery_store=None,
    ledger=None,
    creative_handoff_store=None,
    staging_host="staging.local",
):
    """Execute the supervised acceptance journey and return an executed scorecard."""
    if owner_authenticated is not True:
        raise ValueError("Owner authentication required")
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")
    if not isinstance(inputs, SupervisedOfferTestInputs):
        raise ValueError("Typed test inputs required")

    workflow = run_supervised_offer_test_workflow(
        ctx,
        authorized_scope=authorized_scope,
        owner_authenticated=owner_authenticated,
        now=now,
        inputs=inputs,
        private_delivery_store=private_delivery_store,
        ledger=ledger,
        creative_handoff_store=creative_handoff_store,
        staging_host=staging_host,
    )
    preparation = prepare_hosted_customer_acceptance(
        offer_id=inputs.request.offer_id,
        now=now,
        staging_host=staging_host,
    )
    score = workflow.get("acceptance_score") or {}
    executed = workflow.get("status") == "TEST_WORKFLOW_COMPLETE"
    return {
        "schema_version": 1,
        "package_type": "hosted_customer_acceptance_executed",
        "acceptance_status": (
            "EXECUTED_TEST_SUPERVISED" if executed else "EXECUTED_TEST_INCOMPLETE"
        ),
        "offer_id": inputs.request.offer_id,
        "executed_at": now.astimezone(timezone.utc).isoformat(),
        "staging_host": staging_host.strip(),
        "stripe_mode": "TEST",
        "workflow_status": workflow.get("status"),
        "completed_acceptance_steps": workflow.get("completed_acceptance_steps") or [],
        "score": score,
        "preparation_was": preparation.get("acceptance_status"),
        "customer_dashboard": workflow.get("customer_dashboard"),
        "private_delivery": workflow.get("private_delivery"),
        "hosted_audit_delivery": workflow.get("hosted_audit_delivery"),
        "customer_charged": bool(workflow.get("customer_charged")),
        "forbidden_actions_honored": [
            "production_deploy",
            "live_stripe",
            "email_blast",
            "customer_outreach",
            "paid_spend",
            "auto_publish",
        ],
        "independently_verified": False,
        "production_ready": False,
        "billing_authorized": False,
        "stripe_live_authorized": False,
        "customer_facing_launch_authorized": False,
        "nci_summary": {
            "lane": "growth_hosted_customer_acceptance",
            "mode": "EXECUTED_TEST",
            "offer_id": inputs.request.offer_id,
            "acceptance_status": (
                "EXECUTED_TEST_SUPERVISED" if executed else "EXECUTED_TEST_INCOMPLETE"
            ),
            "stripe_mode": "TEST",
            "paid_generation_authorized": False,
            "customer_outreach_authorized": False,
            "verification": "unverified",
        },
        "note": (
            "Supervised TEST acceptance executed end-to-end. "
            "Owner sign-off and separate launch approval remain required."
        ),
    }
