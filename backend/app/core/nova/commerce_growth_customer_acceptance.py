"""Hosted customer-acceptance preparation for Growth Intelligence staging.

Defines the supervised acceptance journey for $49 audit and $99 monthly TEST
workflows. No production deploy, live Stripe, or customer outreach.
"""
from datetime import timezone

from .commerce_growth_service_offers import AUDIT_ONE_TIME_MINOR, MONTHLY_MARKETING_MINOR

_SHARED_STEPS = (
    {
        "step_id": "owner_auth",
        "title": "Owner authentication on staging",
        "required": True,
        "pass_criteria": "Authorized owner session verified before any intake mutation",
    },
    {
        "step_id": "consent_recorded",
        "title": "Customer consent recorded",
        "required": True,
        "pass_criteria": "Explicit consent version growth_audit_v1 stored for request scope",
    },
    {
        "step_id": "test_checkout",
        "title": "TEST-mode checkout simulation",
        "required": True,
        "pass_criteria": "Mock checkout livemode=false; stripe_api_called=false; customer_charged=false",
    },
    {
        "step_id": "package_owner_review",
        "title": "Owner package review",
        "required": True,
        "pass_criteria": "SEO report, prioritized fixes, briefs, and calendar held for owner review",
    },
    {
        "step_id": "owner_approve",
        "title": "Owner approval gate",
        "required": True,
        "pass_criteria": "Owner explicitly approves delivery; auto-publish remains false",
    },
    {
        "step_id": "private_delivery",
        "title": "Private report delivery",
        "required": True,
        "pass_criteria": "Customer export granted via private token; no email blast or outreach",
    },
    {
        "step_id": "customer_status_visible",
        "title": "Customer acceptance dashboard visible",
        "required": True,
        "pass_criteria": "Staging dashboard shows honest RECORDED_UNVERIFIED / UNAVAILABLE labels",
    },
    {
        "step_id": "creative_bridge_prepare",
        "title": "Growth→Creative brief request prepared",
        "required": True,
        "pass_criteria": (
            "Approved SEO briefs + calendar convert to Creative commercial brief "
            "request with storyboard hints/captions/CTA; paid generation remains false"
        ),
    },
    {
        "step_id": "hosted_audit_delivery_prepare",
        "title": "Hosted audit delivery package prepared",
        "required": True,
        "pass_criteria": (
            "SEO report, calendar, briefs, private grant, dashboard, and Creative "
            "bridge assembled for owner delivery review; no outreach"
        ),
    },
)

_OFFER_EXTRAS = {
    "growth_website_audit_49": (
        {
            "step_id": "audit_seo_export",
            "title": "One-time audit SEO export",
            "required": True,
            "pass_criteria": "Customer report includes SEO summary and 30-day calendar without ranking claims",
        },
    ),
    "growth_monthly_marketing_99": (
        {
            "step_id": "monthly_calendar_cycle",
            "title": "Monthly marketing calendar cycle",
            "required": True,
            "pass_criteria": "Expanded monthly calendar tasks recorded; publication still owner-gated",
        },
        {
            "step_id": "monthly_profitability_check",
            "title": "Monthly profitability evidence check",
            "required": True,
            "pass_criteria": "Profitability evidence package prepared with OWNER_REVIEW economics only",
        },
    ),
}


def prepare_hosted_customer_acceptance(*, offer_id, now, staging_host="staging.local"):
    if offer_id not in _OFFER_EXTRAS:
        raise ValueError("Unknown offer")
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")
    if not isinstance(staging_host, str) or not staging_host.strip() or len(staging_host) > 200:
        raise ValueError("Staging host required")
    price = (
        AUDIT_ONE_TIME_MINOR
        if offer_id == "growth_website_audit_49"
        else MONTHLY_MARKETING_MINOR
    )
    steps = list(_SHARED_STEPS) + list(_OFFER_EXTRAS[offer_id])
    return {
        "schema_version": 1,
        "package_type": "hosted_customer_acceptance_prep",
        "offer_id": offer_id,
        "proposed_price_minor": price,
        "currency": "USD",
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "environment": "staging",
        "staging_host": staging_host.strip(),
        "stripe_mode": "TEST",
        "steps": steps,
        "required_step_count": sum(1 for step in steps if step["required"]),
        "forbidden_actions": [
            "production_deploy",
            "live_stripe",
            "email_blast",
            "customer_outreach",
            "paid_spend",
            "auto_publish",
        ],
        "acceptance_status": "PREPARED_NOT_EXECUTED",
        "independently_verified": False,
        "production_ready": False,
        "billing_authorized": False,
        "stripe_live_authorized": False,
        "note": (
            "Prepared acceptance script for supervised staging rehearsal. "
            "Execution and verification remain owner responsibilities."
        ),
    }


def score_acceptance_progress(*, preparation, completed_step_ids):
    if not isinstance(preparation, dict) or preparation.get("package_type") != "hosted_customer_acceptance_prep":
        raise ValueError("Acceptance preparation required")
    if not isinstance(completed_step_ids, (tuple, list, set, frozenset)):
        raise ValueError("Completed step ids required")
    known = {step["step_id"] for step in preparation["steps"]}
    completed = set()
    for step_id in completed_step_ids:
        if not isinstance(step_id, str) or step_id not in known:
            raise ValueError("Unknown acceptance step")
        completed.add(step_id)
    required = [step["step_id"] for step in preparation["steps"] if step["required"]]
    missing = [step_id for step_id in required if step_id not in completed]
    return {
        "status": "ACCEPTANCE_READY_FOR_OWNER_SIGNOFF" if not missing else "ACCEPTANCE_INCOMPLETE",
        "offer_id": preparation["offer_id"],
        "completed_count": len(completed),
        "required_count": len(required),
        "missing_required_steps": missing,
        "independently_verified": False,
        "production_ready": False,
        "customer_facing_launch_authorized": False,
    }
