"""Costed real-video acceptance package and deployment/rollback runbook.

Machine-readable owner checklist only. Does not deploy, merge, charge, or
activate providers. Distinct from synthetic offline fixtures.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from app.core.nova.creative_studio.commercial_production_prepare import (
    DEFAULT_MAX_ONE_SHOT_COST_USD,
    quote_one_shot_cost,
)
from app.core.nova.creative_studio.synthetic_motion_fixture import FIXTURE_KIND


APPROVAL_PHRASE_TEMPLATE = (
    "Approve one five-second Creative Studio generation at or below "
    "${cap} USD on staging only"
)


def _money(amount: Decimal | None) -> str | None:
    if amount is None:
        return None
    return f"{amount.quantize(Decimal('0.01'))}"


def build_costed_acceptance_package(
    *,
    max_cost_usd: Any = DEFAULT_MAX_ONE_SHOT_COST_USD,
    quote_adapter=None,
    synthetic_fixture_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    quote = quote_one_shot_cost(max_cost_usd=max_cost_usd, quote_adapter=quote_adapter)
    try:
        cap = Decimal(str(quote.get("max_cost_usd") or DEFAULT_MAX_ONE_SHOT_COST_USD))
    except (InvalidOperation, TypeError, ValueError):
        cap = DEFAULT_MAX_ONE_SHOT_COST_USD
    fixture = dict(synthetic_fixture_metadata or {})
    synthetic = fixture.get("fixture_kind") == FIXTURE_KIND
    return {
        "package_type": "costed_real_video_acceptance",
        "status": "PREPARED_AWAITING_OWNER_APPROVAL" if quote.get("verified") else "BLOCKED",
        "cost_quote": quote,
        "approval_phrase_required": APPROVAL_PHRASE_TEMPLATE.format(cap=_money(cap)),
        "paid_execution_authorized": False,
        "generation_submitted": False,
        "provider_activation_forbidden_until_approval": True,
        "synthetic_fixture": {
            "present": synthetic,
            "fixture_kind": fixture.get("fixture_kind"),
            "distinct_from_paid_provider_video": True,
            "may_substitute_for_paid_acceptance": False,
            "note": (
                "Synthetic offline fixtures validate player/storage gates only. "
                "They do not satisfy paid provider acceptance."
            ),
        },
        "acceptance_checklist": [
            "Owner confirms staging private object storage enabled and reachable",
            "Verified quote returns checked_cost_usd, unit, unit_price, and endpoint_id",
            "Owner pastes the exact approval phrase",
            "Single five-second image-to-video request only (short acceptance before 30s)",
            "Protected playback and checksum download verified on the result",
            "AV quality gate + sync timing checks pass on the short result",
            "No publish, no LIVE Stripe, no full 30s spend without a second approval",
        ],
        "exact_provider_pricing_fields_required": [
            "endpoint_id",
            "unit",
            "unit_price",
            "checked_cost_usd",
            "max_cost_usd",
            "currency",
        ],
        "stripe_live": False,
        "auto_publish": False,
        "note": "Prepare-only. Do not execute paid generation without the exact owner phrase.",
    }


def deployment_rollback_runbook() -> dict[str, Any]:
    """Staging deployment and rollback checklist — documentation as data, not an executor."""
    return {
        "runbook_type": "creative_studio_commercial_staging",
        "production_deploy_authorized": False,
        "merge_authorized": False,
        "steps_deploy_staging": [
            "Confirm PR tip CI green on exact head SHA",
            "Confirm NOVA_STUDIO_PRIVATE_OBJECT_STORAGE staging secrets present",
            "Confirm paid provider live flags remain false",
            "Deploy to staging only after owner staging change ticket",
            "Smoke: commercial-acceptance-prepare and commercial-pipeline-prepare return PREPARE_ONLY",
            "Smoke: synthetic fixture playback grant issues and revokes without cross-owner leak",
        ],
        "steps_rollback": [
            "Revert staging release to previous known-good SHA",
            "Revoke outstanding delivery grants for affected projects",
            "Confirm no in-flight provider jobs (none should exist if flags stayed off)",
            "Confirm Stripe LIVE remains disabled",
            "Record rollback SHA and timestamp in owner change log",
        ],
        "kill_switches": [
            "NOVA_STUDIO_PRIVATE_OBJECT_STORAGE=false",
            "video/talking_presenter provider live flags off",
            "Revoke delivery grants via DeliveryAccessStore.revoke_grant",
        ],
        "forbidden": [
            "production merge without explicit owner authorization",
            "live Stripe price activation",
            "automatic customer publish",
            "paid provider render without exact cost approval phrase",
        ],
        "note": "This runbook does not perform deploy or rollback actions.",
    }


def build_owner_release_bundle(
    *,
    max_cost_usd: Any = DEFAULT_MAX_ONE_SHOT_COST_USD,
    quote_adapter=None,
    synthetic_fixture_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    acceptance = build_costed_acceptance_package(
        max_cost_usd=max_cost_usd,
        quote_adapter=quote_adapter,
        synthetic_fixture_metadata=synthetic_fixture_metadata,
    )
    runbook = deployment_rollback_runbook()
    return {
        "bundle_type": "creative_studio_owner_release_bundle",
        "acceptance": acceptance,
        "runbook": runbook,
        "nci_summary": {
            "lane": "creative_studio_owner_release_bundle",
            "mode": "PREPARE_ONLY",
            "acceptance_status": acceptance.get("status"),
            "production_deploy_authorized": False,
            "paid_execution_authorized": False,
            "verification": "unverified",
        },
        "generation_submitted": False,
        "stripe_live": False,
        "auto_publish": False,
    }
