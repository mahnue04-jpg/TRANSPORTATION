"""Prepare-only commercial production workflow for Nova Creative Studio.

Validates first-shot readiness, quotes a capped one-shot generation cost, and
builds an owner-review commercial package. Never submits to Kling/fal, never
starts Stripe checkout, never publishes customer content, and never flips
activation flags.

A quote adapter may be injected for offline/unit verification. When omitted,
pricing stays unverified and no network call is made.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Mapping

from app.core.nova.creative_studio.first_shot_readiness import first_shot_readiness

# Hard one-shot generation ceiling (matches Kling first-shot spend guard).
DEFAULT_MAX_ONE_SHOT_COST_USD = Decimal("1.00")
# Supervised sellable offer figure from issue #473 — owner review only.
PROPOSED_SELLABLE_OFFER_USD = Decimal("149.00")
CURRENCY = "USD"
QuoteAdapter = Callable[[Decimal], Mapping[str, Any]]


def _finite_positive_cap(value: Any, *, ceiling: Decimal = DEFAULT_MAX_ONE_SHOT_COST_USD) -> Decimal | None:
    try:
        if isinstance(value, bool):
            return None
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not amount.is_finite() or amount <= 0 or amount > ceiling:
        return None
    return amount


def _money(amount: Decimal | None) -> str | None:
    if amount is None:
        return None
    return f"{amount.quantize(Decimal('0.01'))}"


def quote_one_shot_cost(
    *,
    max_cost_usd: Any = DEFAULT_MAX_ONE_SHOT_COST_USD,
    quote_adapter: QuoteAdapter | None = None,
) -> dict[str, Any]:
    """Quote max one-shot cost under an explicit cap.

    Without an injected adapter this returns an unverified planning quote and
    performs no network I/O. Adapters must stay pure callables (tests inject
    fixed responses); they are never used to authorize a provider POST.
    """
    cap = _finite_positive_cap(max_cost_usd)
    blockers: list[str] = []
    if cap is None:
        blockers.append("INVALID_OR_MISSING_COST_CAP")
        return {
            "verified": False,
            "currency": CURRENCY,
            "max_cost_usd": None,
            "checked_cost_usd": None,
            "within_cap": False,
            "network_contacted": False,
            "provider_billing_guaranteed": False,
            "blockers": blockers,
            "note": "Explicit five-second spending limit of at most $1.00 is required.",
        }

    if quote_adapter is None:
        blockers.append("QUOTE_ADAPTER_NOT_INJECTED")
        return {
            "verified": False,
            "currency": CURRENCY,
            "max_cost_usd": _money(cap),
            "checked_cost_usd": None,
            "within_cap": False,
            "network_contacted": False,
            "provider_billing_guaranteed": False,
            "blockers": blockers,
            "note": (
                "No quote adapter injected; pricing left unverified and no "
                "provider network call was made."
            ),
        }

    try:
        raw = dict(quote_adapter(cap) or {})
    except Exception:
        blockers.append("QUOTE_ADAPTER_FAILED")
        return {
            "verified": False,
            "currency": CURRENCY,
            "max_cost_usd": _money(cap),
            "checked_cost_usd": None,
            "within_cap": False,
            "network_contacted": False,
            "provider_billing_guaranteed": False,
            "blockers": blockers,
            "note": "Injected quote adapter failed; no provider charge authorized.",
        }

    currency = str(raw.get("currency") or CURRENCY).upper()
    network = bool(raw.get("network_contacted"))
    if currency != CURRENCY:
        blockers.append("QUOTE_CURRENCY_UNSUPPORTED")

    checked = None
    try:
        if isinstance(raw.get("checked_cost_usd"), bool):
            raise InvalidOperation
        candidate = Decimal(str(raw.get("checked_cost_usd")))
        if candidate.is_finite() and candidate > 0:
            checked = candidate
    except (InvalidOperation, TypeError, ValueError):
        checked = None

    if checked is None:
        blockers.append("QUOTE_COST_UNVERIFIED")
    elif checked > cap:
        blockers.append("QUOTE_EXCEEDS_COST_CAP")
        checked = None

    within = checked is not None and checked <= cap and not blockers
    return {
        "verified": within and not blockers,
        "currency": currency,
        "max_cost_usd": _money(cap),
        "checked_cost_usd": _money(checked),
        "within_cap": within,
        "network_contacted": network,
        "provider_billing_guaranteed": False,
        "unit": raw.get("unit"),
        "unit_price": raw.get("unit_price"),
        "endpoint_id": raw.get("endpoint_id"),
        "blockers": blockers,
        "note": (
            "Injected adapter quote for owner review only. "
            "Not a provider billing guarantee and not authorization to generate."
        ),
    }


def protected_playback_requirements() -> dict[str, Any]:
    """Document required playback gates already enforced by Creative Studio routes."""
    return {
        "authenticated_owner_required": True,
        "bearer_token_from_url_forbidden": True,
        "cache_control": "private, no-store",
        "content_type_options": "nosniff",
        "owner_project_isolation": True,
        "private_object_head_before_stream": True,
        "actor_movement_verified": False,
        "ready": False,
        "note": (
            "Protected playback remains owner-scoped. Original generation must "
            "still be archived and visually reviewed before any customer handoff."
        ),
    }


def secure_download_gates() -> dict[str, Any]:
    """Document secure download requirements for commercial assets."""
    return {
        "authenticated_owner_required": True,
        "attachment_disposition": True,
        "checksum_required_for_private_objects": True,
        "cross_owner_denied": True,
        "query_token_forbidden": True,
        "publish_ready": False,
        "ready": False,
        "note": (
            "Secure downloads stay gated until an owner-approved original exists "
            "with verified ownership and checksum metadata."
        ),
    }


def supervised_sellable_offer_metadata(
    *,
    proposed_price_usd: Any = PROPOSED_SELLABLE_OFFER_USD,
) -> dict[str, Any]:
    """Supervised sellable commercial offer metadata for owner review only."""
    price = None
    try:
        if not isinstance(proposed_price_usd, bool):
            candidate = Decimal(str(proposed_price_usd))
            if candidate.is_finite() and candidate > 0:
                price = candidate
    except (InvalidOperation, TypeError, ValueError):
        price = None
    return {
        "offer_class": "supervised_15_to_30s_commercial",
        "proposed_customer_price_usd": _money(price) if price is not None else _money(PROPOSED_SELLABLE_OFFER_USD),
        "currency": CURRENCY,
        "scope": "Single original short video with captions, narration, one revision, and MP4 delivery",
        "deposit_model": "proposed_50_percent_deposit_after_checkout_verified",
        "fulfillment": "owner_supervised",
        "auto_charge": False,
        "auto_publish": False,
        "listed_publicly": False,
        "stripe_live": False,
        "customer_visible": False,
        "status": "OWNER_REVIEW_DRAFT",
        "source_issue": 473,
        "note": (
            "Sellable package metadata only. Checkout, LIVE Stripe, and public "
            "offer listing require separate explicit owner approval."
        ),
    }


def nci_central_summary(package: Mapping[str, Any]) -> dict[str, Any]:
    """Thin NCI-facing summary for Central Intelligence reporting (read-only)."""
    readiness = package.get("readiness") or {}
    quote = package.get("cost_quote") or {}
    return {
        "lane": "creative_studio_commercial_production",
        "mode": "PREPARE_ONLY",
        "readiness_status": readiness.get("status"),
        "quote_verified": bool(quote.get("verified")),
        "within_cost_cap": bool(quote.get("within_cap")),
        "max_cost_usd": quote.get("max_cost_usd"),
        "generation_submitted": False,
        "provider_charge_incurred": False,
        "payment_activated": False,
        "published": False,
        "sellable_listed": False,
        "verification": "unverified",
        "blockers": list(package.get("blockers") or []),
        "note": (
            "Read-only Central Intelligence summary. Values are prepare-state "
            "signals and must not be treated as verified revenue or generation proof."
        ),
    }


def prepare_commercial_production(
    *,
    scenes: list[Any],
    assets: list[Any],
    provider_status: Any,
    budget_confirmed: bool,
    media_resolver: Any,
    max_cost_usd: Any = DEFAULT_MAX_ONE_SHOT_COST_USD,
    quote_adapter: QuoteAdapter | None = None,
    approved_presenter_image_asset_id: str | None = None,
    include_nci_summary: bool = True,
    proposed_offer_usd: Any = PROPOSED_SELLABLE_OFFER_USD,
) -> dict[str, Any]:
    """Build an owner-review commercial production package without activating spend."""
    readiness = first_shot_readiness(
        scenes=scenes,
        assets=assets,
        provider_status=provider_status,
        budget_confirmed=budget_confirmed,
        media_resolver=media_resolver,
        approved_presenter_image_asset_id=approved_presenter_image_asset_id,
    )
    cost_quote = quote_one_shot_cost(max_cost_usd=max_cost_usd, quote_adapter=quote_adapter)
    playback = protected_playback_requirements()
    downloads = secure_download_gates()
    offer = supervised_sellable_offer_metadata(proposed_price_usd=proposed_offer_usd)

    blockers = list(dict.fromkeys([
        *list(readiness.get("blockers") or []),
        *list(cost_quote.get("blockers") or []),
    ]))
    package_ready = (
        readiness.get("status") == "READY_TO_REQUEST"
        and bool(cost_quote.get("verified"))
        and not blockers
    )

    package: dict[str, Any] = {
        "mode": "PREPARE_ONLY",
        "status": "READY_FOR_OWNER_REVIEW" if package_ready else "BLOCKED",
        "target_seconds": 5,
        "readiness": readiness,
        "cost_quote": cost_quote,
        "protected_playback": playback,
        "secure_downloads": downloads,
        "sellable_offer": offer,
        "blockers": blockers,
        # Hard safety flags — prepare never activates these.
        "generation_submitted": False,
        "provider_charge_incurred": False,
        "paid_provider_activation": False,
        "kling_live_enabled": False,
        "fal_submission_authorized": False,
        "payment_activated": False,
        "stripe_live": False,
        "checkout_started": False,
        "auto_publish": False,
        "published": False,
        "customer_delivery_authorized": False,
        "note": (
            "Prepare-only commercial production package for owner review. "
            "No paid Kling/fal submission, Stripe LIVE charge, or customer "
            "publish was performed."
        ),
    }
    if include_nci_summary:
        package["nci_summary"] = nci_central_summary(package)
    return package
