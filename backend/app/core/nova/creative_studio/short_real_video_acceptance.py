"""Short real-video acceptance before full 30s commercial.

Prepare-only. Quotes an exact capped one-shot provider price for owner approval.
Never posts to paid providers. Synthetic fixtures cannot substitute.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from app.core.nova.creative_studio.commercial_acceptance import (
    evaluate_private_storage,
    prepare_generation_acceptance,
)
from app.core.nova.creative_studio.commercial_production_prepare import (
    DEFAULT_MAX_ONE_SHOT_COST_USD,
    quote_one_shot_cost,
)
from app.core.nova.creative_studio.synthetic_motion_fixture import FIXTURE_KIND


SHORT_ACCEPTANCE_SECONDS = 5
PROVIDER_ENDPOINT = "fal-ai/kling-video/v1/standard/image-to-video"
APPROVAL_PHRASE = (
    "Approve one five-second Creative Studio generation at or below "
    "${cap} USD on staging only"
)


def _money(amount: Decimal | None) -> str | None:
    if amount is None:
        return None
    return f"{amount.quantize(Decimal('0.01'))}"


def prepare_short_real_video_acceptance(
    *,
    scenes: list[Any] | None = None,
    assets: list[Any] | None = None,
    provider_status: Any = None,
    budget_confirmed: bool = False,
    media_resolver=None,
    quote_adapter=None,
    max_cost_usd: Any = DEFAULT_MAX_ONE_SHOT_COST_USD,
    asset_metadata: Mapping[str, Any] | None = None,
    private_ref: str | None = None,
    owner_id: str | None = None,
    project_id: str | None = None,
    sha256: str | None = None,
    require_private_storage: bool = True,
) -> dict[str, Any]:
    """Build short real-video acceptance package with exact pricing fields."""
    from types import SimpleNamespace

    quote = quote_one_shot_cost(max_cost_usd=max_cost_usd, quote_adapter=quote_adapter)
    try:
        cap = Decimal(str(quote.get("max_cost_usd") or DEFAULT_MAX_ONE_SHOT_COST_USD))
    except (InvalidOperation, TypeError, ValueError):
        cap = DEFAULT_MAX_ONE_SHOT_COST_USD

    storage = evaluate_private_storage(require_enabled=require_private_storage)
    meta = dict(asset_metadata or {})
    synthetic = meta.get("fixture_kind") == FIXTURE_KIND

    unit = quote.get("unit") or "second"
    unit_price = quote.get("unit_price")
    endpoint = quote.get("endpoint_id") or PROVIDER_ENDPOINT
    checked = quote.get("checked_cost_usd")
    exact_pricing = {
        "provider": "fal/kling",
        "endpoint_id": endpoint,
        "billing_unit": unit,
        "unit_price_usd": str(unit_price) if unit_price is not None else None,
        "quantity": 5 if str(unit).startswith("second") else 1,
        "checked_cost_usd": checked,
        "max_cost_usd": _money(cap),
        "currency": "USD",
        "provider_billing_guaranteed": False,
        "network_contacted": bool(quote.get("network_contacted")),
        "note": (
            "Exact quote fields for owner approval. Injected/offline adapters may "
            "supply unit_price without contacting fal. Live pricing requires owner "
            "staging credentials and is never auto-submitted."
        ),
    }

    # Optional full acceptance wiring when scene/assets supplied.
    full = None
    if scenes is not None and assets is not None and media_resolver is not None:
        full = prepare_generation_acceptance(
            scenes=scenes,
            assets=assets,
            provider_status=provider_status or SimpleNamespace(status="AVAILABLE"),
            budget_confirmed=budget_confirmed,
            media_resolver=media_resolver,
            max_cost_usd=max_cost_usd,
            quote_adapter=quote_adapter,
            asset_metadata=asset_metadata,
            private_ref=private_ref,
            owner_id=owner_id,
            project_id=project_id,
            sha256=sha256,
            require_private_storage=require_private_storage,
        )

    blockers = list(dict.fromkeys([
        *list(quote.get("blockers") or []),
        *list(storage.get("blockers") or []),
        *(["SYNTHETIC_FIXTURE_NOT_REAL_VIDEO_ACCEPTANCE"] if synthetic else []),
    ]))
    ready = (
        quote.get("verified") is True
        and storage.get("ready") is True
        and not synthetic
        and not blockers
    )

    nci = {
        "lane": "creative_studio_short_real_video_acceptance",
        "mode": "PREPARE_ONLY",
        "status": "READY_FOR_OWNER_COST_APPROVAL" if ready else "BLOCKED",
        "checked_cost_usd": checked,
        "max_cost_usd": _money(cap),
        "endpoint_id": endpoint,
        "paid_execution_authorized": False,
        "generation_submitted": False,
        "full_30s_authorized": False,
        "verification": "unverified",
        "note": (
            "Short 5s real-video acceptance must pass before full 30s commercial spend. "
            "Prepare-only; not a paid submission."
        ),
    }

    return {
        "mode": "SHORT_REAL_VIDEO_ACCEPTANCE_PREPARE",
        "status": "READY_FOR_OWNER_COST_APPROVAL" if ready else "BLOCKED",
        "target_seconds": SHORT_ACCEPTANCE_SECONDS,
        "purpose": "Minimize wasted generation cost before full 30s commercial",
        "exact_provider_pricing": exact_pricing,
        "generation_cost_estimate": {
            **quote,
            "owner_approval_required": True,
            "paid_execution_authorized": False,
            "approval_phrase_required": APPROVAL_PHRASE.format(cap=_money(cap)),
        },
        "private_storage": storage,
        "full_acceptance": full,
        "gates_before_full_commercial": [
            "Owner pastes exact short-acceptance approval phrase",
            "Verified quote within $1.00 five-second ceiling",
            "Private staging storage reachable",
            "Protected playback + checksum download on short result",
            "AV quality gate passes on short result (lip/caption/timing)",
            "Only then request separate owner approval for 30s package",
        ],
        "synthetic_fixture_is_not_acceptance": True,
        "represented_as_commercial": False,
        "blockers": blockers,
        "generation_submitted": False,
        "paid_execution_authorized": False,
        "provider_charge_incurred": False,
        "full_30s_authorized": False,
        "stripe_live": False,
        "auto_publish": False,
        "nci_summary": nci,
        "note": (
            "Short real-video acceptance prepare package. "
            "Do not execute paid generation without the exact owner approval phrase."
        ),
    }
