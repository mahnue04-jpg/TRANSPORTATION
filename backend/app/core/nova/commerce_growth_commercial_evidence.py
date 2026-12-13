"""Machine-readable commercial-release evidence packages.

Deployment, rollback, profitability, and customer-acceptance evidence for
owner review. Never claims production readiness or verified revenue.
"""
import json
from datetime import timezone

from .commerce_growth_customer_acceptance import prepare_hosted_customer_acceptance
from .commerce_growth_owner_checklist import build_owner_release_checklist
from .commerce_growth_service_offers import OfferCostInputs, prepare_growth_service_offers


def build_deployment_evidence_package(
    *,
    now,
    branch,
    head_sha,
    base_sha,
    service_id="",
    auto_deploy=False,
    environment="staging",
):
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")
    if not isinstance(branch, str) or not branch.strip() or len(branch) > 200:
        raise ValueError("Branch required")
    if not _sha(head_sha) or not _sha(base_sha):
        raise ValueError("Exact git SHAs required")
    if environment not in {"staging", "local"}:
        raise ValueError("Only staging or local deployment evidence authorized")
    if auto_deploy is True:
        raise ValueError("Auto-deploy must remain disabled for this evidence package")
    if service_id is None or not isinstance(service_id, str) or len(service_id) > 200:
        raise ValueError("Invalid service identifier")
    return {
        "schema_version": 1,
        "package_type": "growth_deployment_evidence",
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "environment": environment,
        "branch": branch.strip(),
        "head_sha": head_sha.lower(),
        "base_sha": base_sha.lower(),
        "service_id": service_id.strip(),
        "auto_deploy": False,
        "production_deploy_authorized": False,
        "production_deploy_performed": False,
        "independently_verified": False,
        "note": "Recorded deployment intent for staging/local only. Not a production release.",
    }


def build_rollback_evidence_package(
    *,
    now,
    current_sha,
    rollback_sha,
    disable_flags=None,
):
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")
    if not _sha(current_sha) or not _sha(rollback_sha):
        raise ValueError("Exact git SHAs required")
    flags = disable_flags or (
        "growth_audit_delivery.enabled=false",
        "stripe_live_authorized=false",
        "catalog_activation_authorized=false",
        "customer_outreach_authorized=false",
    )
    if not isinstance(flags, (tuple, list)) or not 1 <= len(flags) <= 20:
        raise ValueError("Bounded disable flags required")
    cleaned = []
    for flag in flags:
        if not isinstance(flag, str) or not 3 <= len(flag) <= 200:
            raise ValueError("Invalid disable flag")
        cleaned.append(flag)
    return {
        "schema_version": 1,
        "package_type": "growth_rollback_evidence",
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "current_sha": current_sha.lower(),
        "rollback_sha": rollback_sha.lower(),
        "disable_flags": cleaned,
        "database_deletion_authorized": False,
        "production_data_mutation_authorized": False,
        "rollback_executed": False,
        "independently_verified": False,
        "note": (
            "Prepared rollback plan only. Execution requires separate owner action "
            "and must preserve original Growth staging Postgres."
        ),
    }


def build_profitability_evidence_package(*, now, costs: OfferCostInputs, minimum_margin_bps=2000):
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")
    offers = prepare_growth_service_offers(
        costs=costs, minimum_margin_bps=minimum_margin_bps
    )
    return {
        "schema_version": 1,
        "package_type": "growth_profitability_evidence",
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "offers": offers["offers"],
        "blockers": offers["blockers"],
        "economics_status": offers["status"],
        "catalog_activation_authorized": False,
        "stripe_live_authorized": False,
        "actual_revenue_verified": False,
        "independently_verified": False,
        "note": (
            "Prepare-only contribution estimates. Not verified revenue or "
            "authorization to sell at proposed prices."
        ),
    }


def build_customer_acceptance_evidence_package(
    *,
    now,
    offer_ids=("growth_website_audit_49", "growth_monthly_marketing_99"),
    staging_host="staging.local",
    completed_step_ids_by_offer=None,
):
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")
    if not isinstance(offer_ids, (tuple, list)) or not offer_ids:
        raise ValueError("Offer ids required")
    completed_step_ids_by_offer = completed_step_ids_by_offer or {}
    if not isinstance(completed_step_ids_by_offer, dict):
        raise ValueError("Completed steps mapping required")
    preparations = []
    for offer_id in offer_ids:
        prep = prepare_hosted_customer_acceptance(
            offer_id=offer_id, now=now, staging_host=staging_host
        )
        preparations.append(
            {
                "offer_id": offer_id,
                "preparation": prep,
                "completed_step_ids": list(
                    completed_step_ids_by_offer.get(offer_id, ())
                ),
            }
        )
    return {
        "schema_version": 1,
        "package_type": "growth_customer_acceptance_evidence",
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "preparations": preparations,
        "customer_facing_launch_authorized": False,
        "independently_verified": False,
        "production_ready": False,
        "note": (
            "Acceptance preparation evidence for supervised TEST workflows. "
            "Does not certify hosted customer use."
        ),
    }


def build_commercial_release_evidence(
    *,
    now,
    branch,
    head_sha,
    base_sha,
    costs: OfferCostInputs,
    service_id="",
    rollback_sha=None,
    completed_checklist_ids=(),
    staging_host="staging.local",
):
    deployment = build_deployment_evidence_package(
        now=now,
        branch=branch,
        head_sha=head_sha,
        base_sha=base_sha,
        service_id=service_id,
        environment="staging",
        auto_deploy=False,
    )
    rollback = build_rollback_evidence_package(
        now=now,
        current_sha=head_sha,
        rollback_sha=rollback_sha or base_sha,
    )
    profitability = build_profitability_evidence_package(now=now, costs=costs)
    acceptance = build_customer_acceptance_evidence_package(
        now=now, staging_host=staging_host
    )
    checklist = build_owner_release_checklist(
        now=now, completed_item_ids=completed_checklist_ids
    )
    package = {
        "schema_version": 1,
        "package_type": "nova_growth_commercial_release_evidence",
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "deployment": deployment,
        "rollback": rollback,
        "profitability": profitability,
        "customer_acceptance": acceptance,
        "owner_checklist": checklist,
        "production_ready": False,
        "production_deploy_authorized": False,
        "live_billing_authorized": False,
        "independently_verified": False,
        "open_blockers": list(checklist["open_blockers"]),
    }
    serialized = json.dumps(package, sort_keys=True, allow_nan=False)
    package["json_report"] = serialized
    return package


def _sha(value):
    return (
        isinstance(value, str)
        and len(value) == 40
        and all(c in "0123456789abcdefABCDEF" for c in value)
    )
