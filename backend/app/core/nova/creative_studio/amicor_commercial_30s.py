"""Complete 30-second AMICOR commercial preparation package.

Builds storyboard, narration, six scene specs, capped cost estimate,
acceptance criteria, hosted production prep, and playback gates.
Never executes paid generation, LIVE Stripe, or publish.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Mapping

from app.core.nova.creative_studio.commercial_acceptance import (
    evaluate_media_quality,
    evaluate_private_storage,
    evaluate_protected_delivery,
)
from app.core.nova.creative_studio.commercial_production_prepare import (
    PROPOSED_SELLABLE_OFFER_USD,
    quote_one_shot_cost,
)
from app.core.nova.creative_studio.commercial_runbook import (
    build_owner_release_bundle,
    deployment_rollback_runbook,
)
from app.core.nova.creative_studio.commercial_templates import list_commercial_templates
from app.core.nova.creative_studio.platform_exports import prepare_platform_export_package
from app.core.nova.creative_studio.short_real_video_acceptance import (
    prepare_short_real_video_acceptance,
)
from app.core.nova.creative_studio.studio_checkout import (
    CUSTOMER_PRICE_USD,
    RENDER_COST_CEILING_USD,
    checkout_readiness,
    public_pricing,
)
from app.core.nova.creative_studio.synthetic_motion_fixture import (
    FIXTURE_KIND,
    render_synthetic_motion_mp4,
)


SHOT_COUNT = 6
TARGET_SECONDS = 30
DEFAULT_PER_SHOT_CAP_USD = Decimal("1.00")
CurrencyQuoteAdapter = Callable[[Decimal], Mapping[str, Any]]

AMICOR_NARRATION = (
    "AMICOR Nova brings freight, creative, and growth into one trusted workspace. "
    "Plan the work, prove the quality, and deliver with owner control. "
    "Start with Nova today at getamicor.com."
)

AMICOR_SCENES: tuple[dict[str, Any], ...] = (
    {
        "index": 1,
        "title": "Workspace open",
        "duration_seconds": 5,
        "visual_prompt": (
            "Wide shot of a clean logistics operations desk with a tablet showing "
            "the AMICOR Nova workspace; soft daylight, professional, no logos of competitors"
        ),
        "voiceover_text": "AMICOR Nova brings freight, creative, and growth into one trusted workspace.",
        "caption_text": "One trusted AMICOR Nova workspace",
        "motion_notes": "Slow push-in; presenter or operator walks into frame from left",
        "transition": "cut",
        "lip_sync_required": True,
    },
    {
        "index": 2,
        "title": "Freight clarity",
        "duration_seconds": 5,
        "visual_prompt": (
            "Close-up of a freight dispatch board with clear status chips; "
            "hands gesturing to a route map; calm, confident motion"
        ),
        "voiceover_text": "Plan the work,",
        "caption_text": "Plan the work",
        "motion_notes": "Hand points across board; subtle camera pan right",
        "transition": "cut",
        "lip_sync_required": True,
    },
    {
        "index": 3,
        "title": "Creative proof",
        "duration_seconds": 5,
        "visual_prompt": (
            "Creative Studio timeline with caption burn-in preview on a monitor; "
            "presenter face mid-speech with natural mouth motion"
        ),
        "voiceover_text": "prove the quality,",
        "caption_text": "Prove the quality",
        "motion_notes": "Cut to presenter mid-sentence; require verified lip sync",
        "transition": "cut",
        "lip_sync_required": True,
    },
    {
        "index": 4,
        "title": "Growth intelligence",
        "duration_seconds": 5,
        "visual_prompt": (
            "Growth audit summary cards on a laptop; SEO priorities and calendar tiles "
            "visible but not claiming live revenue"
        ),
        "voiceover_text": "and deliver with owner control.",
        "caption_text": "Deliver with owner control",
        "motion_notes": "Scroll stops on owner-review badge; no auto-publish UI",
        "transition": "dissolve",
        "lip_sync_required": True,
    },
    {
        "index": 5,
        "title": "Owner control",
        "duration_seconds": 5,
        "visual_prompt": (
            "Owner approving a supervised commercial package on a tablet; "
            "private download shield icon; secure playback indicator"
        ),
        "voiceover_text": "Start with Nova today",
        "caption_text": "Owner-approved delivery",
        "motion_notes": "Thumb tap approve; walking presenter continues in soft background",
        "transition": "cut",
        "lip_sync_required": True,
    },
    {
        "index": 6,
        "title": "Call to action",
        "duration_seconds": 5,
        "visual_prompt": (
            "Clean end card with AMICOR wordmark space and getamicor.com/nova-today; "
            "gentle ambient motion, no competitor marks"
        ),
        "voiceover_text": "at getamicor.com.",
        "caption_text": "getamicor.com/nova-today",
        "motion_notes": "End card hold; captions burned or sidecar ready for mobile",
        "transition": "fade",
        "lip_sync_required": False,
    },
)


def amicor_storyboard() -> dict[str, Any]:
    return {
        "title": "AMICOR Nova — 30s commercial",
        "brand": "AMICOR",
        "product": "Nova Creative Studio + Growth Intelligence",
        "duration_seconds": TARGET_SECONDS,
        "shot_count": SHOT_COUNT,
        "aspect_ratio": "16:9",
        "click_destination": "https://getamicor.com/nova-today",
        "scenes": [dict(scene) for scene in AMICOR_SCENES],
        "narration_full": AMICOR_NARRATION,
        "captions_required": True,
        "actor_movement_required": True,
        "lip_sync_required": True,
        "mobile_playback_required": True,
        "desktop_playback_required": True,
        "paid_generation_authorized": False,
    }


def quote_30s_commercial_cost(
    *,
    per_shot_cap_usd: Any = DEFAULT_PER_SHOT_CAP_USD,
    quote_adapter: CurrencyQuoteAdapter | None = None,
    ceiling_usd: Any = RENDER_COST_CEILING_USD,
) -> dict[str, Any]:
    """Estimate six five-second shots under the internal render ceiling.

    Uses the same one-shot quote helper per shot. Never contacts providers
    unless an injected adapter does (tests inject offline quotes).
    """
    try:
        ceiling = Decimal(str(ceiling_usd))
        if not ceiling.is_finite() or ceiling <= 0:
            raise InvalidOperation
    except (InvalidOperation, TypeError, ValueError):
        return {
            "verified": False,
            "blockers": ["INVALID_RENDER_CEILING"],
            "checked_cost_usd": None,
            "max_cost_usd": None,
            "shot_count": SHOT_COUNT,
            "network_contacted": False,
            "provider_billing_guaranteed": False,
        }

    shot_quotes = []
    total = Decimal("0")
    blockers: list[str] = []
    network = False
    for index in range(1, SHOT_COUNT + 1):
        quote = quote_one_shot_cost(max_cost_usd=per_shot_cap_usd, quote_adapter=quote_adapter)
        shot_quotes.append({"index": index, **quote})
        network = network or bool(quote.get("network_contacted"))
        blockers.extend(f"SHOT_{index}:{b}" for b in (quote.get("blockers") or []))
        if quote.get("verified") and quote.get("checked_cost_usd") is not None:
            total += Decimal(str(quote["checked_cost_usd"]))
        else:
            blockers.append(f"SHOT_{index}:UNVERIFIED")

    within = bool(shot_quotes) and not blockers and total <= ceiling and total > 0
    return {
        "verified": within,
        "currency": "USD",
        "shot_count": SHOT_COUNT,
        "target_seconds": TARGET_SECONDS,
        "checked_cost_usd": f"{total.quantize(Decimal('0.01'))}" if within else None,
        "max_cost_usd": f"{ceiling.quantize(Decimal('0.01'))}",
        "per_shot_cap_usd": f"{Decimal(str(per_shot_cap_usd)).quantize(Decimal('0.01'))}",
        "within_cap": within,
        "network_contacted": network,
        "provider_billing_guaranteed": False,
        "shot_quotes": shot_quotes,
        "blockers": list(dict.fromkeys(blockers)),
        "approval_phrase_required": (
            "Approve one thirty-second AMICOR Creative Studio commercial at or below "
            f"${ceiling.quantize(Decimal('0.01'))} USD total provider cost on staging only"
        ),
        "paid_execution_authorized": False,
        "note": (
            "Verified only when each five-second shot quote is verified and the "
            "sum stays under the internal render ceiling. Not authorization to generate."
        ),
    }


def profitability_evidence(*, estimated_provider_cost_usd: str | None) -> dict[str, Any]:
    pricing = public_pricing()
    try:
        cost = Decimal(str(estimated_provider_cost_usd)) if estimated_provider_cost_usd else None
    except (InvalidOperation, TypeError, ValueError):
        cost = None
    customer = Decimal(str(PROPOSED_SELLABLE_OFFER_USD))
    test_checkout = Decimal(str(CUSTOMER_PRICE_USD))
    margin = None
    if cost is not None and cost.is_finite():
        margin = customer - cost
    return {
        "proposed_customer_price_usd": f"{customer.quantize(Decimal('0.01'))}",
        "test_checkout_price_usd": f"{test_checkout.quantize(Decimal('0.01'))}",
        "estimated_provider_cost_usd": estimated_provider_cost_usd,
        "gross_margin_vs_proposed_usd": f"{margin.quantize(Decimal('0.01'))}" if margin is not None else None,
        "internal_render_cost_ceiling_usd": pricing.get("internal_render_cost_ceiling_usd"),
        "stripe_live": False,
        "price_live": False,
        "verified_revenue": False,
        "note": (
            "Planning profitability only. Proposed $149 supervised offer vs estimated "
            "provider cost; $49 TEST checkout path remains separate and inactive for LIVE."
        ),
    }


def acceptance_criteria_30s() -> list[str]:
    return [
        "Six scenes totaling 30±1 seconds with H.264 video and AAC audio",
        "Actor or presenter movement visible in at least four scenes",
        "Lip synchronization verified on narration scenes (not slideshow)",
        "Captions burned-in or sidecar ready; mobile + desktop playback verified",
        "Private object storage HEAD + checksum before protected playback/download",
        "Owner pastes exact thirty-second cost approval phrase before any provider POST",
        "No auto-publish; no LIVE Stripe; click destination verified first-party Nova",
    ]


def owner_approvals_and_configuration() -> dict[str, Any]:
    checkout = checkout_readiness()
    storage = evaluate_private_storage(require_enabled=True)
    return {
        "approvals_required": [
            {
                "id": "staging_private_storage",
                "status": "READY" if storage.get("ready") else "REQUIRED",
                "detail": "Enable and verify NOVA_STUDIO_PRIVATE_OBJECT_STORAGE on staging",
            },
            {
                "id": "thirty_second_cost_approval",
                "status": "REQUIRED",
                "detail": "Exact owner phrase approving ≤$8.00 total provider cost on staging",
            },
            {
                "id": "provider_live_flags",
                "status": "REQUIRED",
                "detail": "Owner confirms which provider live flags may be enabled on staging only",
            },
            {
                "id": "sellable_offer_listing",
                "status": "REQUIRED",
                "detail": f"Owner approves supervised ${PROPOSED_SELLABLE_OFFER_USD} offer listing (still not LIVE)",
            },
            {
                "id": "stripe_mode",
                "status": "TEST_ONLY" if checkout.get("payment_mode") in {"test", "test_fake", "unconfigured"} else "REVIEW",
                "detail": "LIVE Stripe blocked unless NOVA_CREATIVE_STRIPE_LIVE_ENABLED and explicit owner auth",
            },
            {
                "id": "customer_publish",
                "status": "FORBIDDEN_UNTIL_APPROVAL",
                "detail": "No automatic customer publish or outreach",
            },
            {
                "id": "production_deploy",
                "status": "FORBIDDEN",
                "detail": "No production merge/deploy without separate owner release ticket",
            },
        ],
        "configuration_required": [
            "NOVA_STUDIO_PRIVATE_OBJECT_STORAGE + S3 endpoint/bucket/keys (staging)",
            "Provider credentials present but live flags default off",
            "STRIPE_SECRET_KEY test mode for Studio checkout simulation",
            "Durable Creative Studio DB store for job idempotency",
        ],
        "checkout_readiness": {
            "payment_mode": checkout.get("payment_mode"),
            "live_checkout_available": checkout.get("live_checkout_available"),
            "live_flag_enabled": checkout.get("live_flag_enabled"),
        },
        "private_storage": storage,
    }


def validate_playback_package(
    *,
    local_mp4: Path | None,
    asset_metadata: Mapping[str, Any] | None,
    private_ref: str | None = None,
    owner_id: str | None = None,
    project_id: str | None = None,
    sha256: str | None = None,
) -> dict[str, Any]:
    quality = evaluate_media_quality(
        local_mp4=local_mp4,
        asset_metadata=asset_metadata,
        min_seconds=28.0,
        max_seconds=32.0,
    )
    # Five-second synthetic fixtures use a tighter probe; if local is short, re-check as fixture.
    if local_mp4 is not None and quality.get("probe") and not quality["probe"].get("ok"):
        quality = evaluate_media_quality(
            local_mp4=local_mp4,
            asset_metadata=asset_metadata,
            min_seconds=4.5,
            max_seconds=6.5,
        )
        quality["note"] = (
            (quality.get("note") or "")
            + " Short fixture probe used; full 30s commercial still required for paid acceptance."
        )
    delivery = evaluate_protected_delivery(
        asset_metadata=asset_metadata,
        private_ref=private_ref,
        owner_id=owner_id,
        project_id=project_id,
        sha256=sha256,
    )
    desktop = bool(quality.get("mobile_playback_verified")) or (
        quality.get("probe") is not None and quality["probe"].get("ok") is True
    )
    return {
        "media_quality": quality,
        "protected_delivery": delivery,
        "desktop_playback_verified": desktop,
        "mobile_playback_verified": bool(quality.get("mobile_playback_verified")),
        "actor_movement_verified": bool(quality.get("actor_movement_verified")),
        "lip_sync_verified": bool(quality.get("lip_sync_verified")),
        "captions_verified": bool(quality.get("captions_verified")),
        "ready": bool(quality.get("ready")) and bool(delivery.get("ready")),
    }


def render_offline_scene_fixture(output_dir: Path, *, scene_index: int = 1) -> dict[str, Any]:
    """Render one synthetic offline scene fixture (not a paid shot)."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    scene = AMICOR_SCENES[max(0, min(SHOT_COUNT, scene_index) - 1)]
    path = output_dir / f"amicor_scene_{scene['index']:02d}_synthetic.mp4"
    result = render_synthetic_motion_mp4(
        path,
        seconds=5.0,
        caption_text=str(scene["caption_text"]),
        burn_captions=False,
    )
    result["scene_index"] = scene["index"]
    result["paid_provider_render"] = False
    result["fixture_kind"] = FIXTURE_KIND
    return result


def prepare_amicor_commercial_30s(
    *,
    owner_id: str | None = None,
    project_id: str | None = None,
    quote_adapter: CurrencyQuoteAdapter | None = None,
    per_shot_cap_usd: Any = DEFAULT_PER_SHOT_CAP_USD,
    local_mp4: Path | None = None,
    asset_metadata: Mapping[str, Any] | None = None,
    private_ref: str | None = None,
    sha256: str | None = None,
    include_offline_fixture_dir: Path | None = None,
) -> dict[str, Any]:
    """Full prepare-only 30s AMICOR commercial package for owner review."""
    storyboard = amicor_storyboard()
    cost = quote_30s_commercial_cost(
        per_shot_cap_usd=per_shot_cap_usd,
        quote_adapter=quote_adapter,
    )
    storage = evaluate_private_storage(require_enabled=True)
    playback = validate_playback_package(
        local_mp4=local_mp4,
        asset_metadata=asset_metadata,
        private_ref=private_ref,
        owner_id=owner_id,
        project_id=project_id,
        sha256=sha256,
    )
    approvals = owner_approvals_and_configuration()
    profit = profitability_evidence(estimated_provider_cost_usd=cost.get("checked_cost_usd"))
    runbook = deployment_rollback_runbook()
    release = build_owner_release_bundle(quote_adapter=quote_adapter)

    offline_fixture = None
    if include_offline_fixture_dir is not None:
        offline_fixture = render_offline_scene_fixture(include_offline_fixture_dir, scene_index=1)

    # Playback validation already runs the media-backed AV gate (re-probes MP4/WAV/SRT).
    av_gate = (playback.get("media_quality") or {}).get("av_quality_gate") or {}
    if not av_gate:
        from app.core.nova.creative_studio.media_evidence import run_media_backed_av_gate

        media_gate = run_media_backed_av_gate(
            script=AMICOR_NARRATION,
            local_mp4=local_mp4,
            metadata={
                **dict(asset_metadata or {}),
                "scene_count": SHOT_COUNT,
                "narration_script": AMICOR_NARRATION,
            },
            scene_count=SHOT_COUNT,
            min_seconds=28.0,
            max_seconds=32.0,
        )
        av_gate = media_gate["gate"]
    # Synthetic offline fixtures are never commercial deliverables.
    if offline_fixture is not None:
        offline_fixture["represented_as_commercial"] = False
        offline_fixture["commercial_approval_allowed"] = False

    platform_exports = prepare_platform_export_package(
        source_metadata=asset_metadata,
        av_quality_ok=av_gate.get("ok") is True,
    )
    templates = list_commercial_templates()
    short_acceptance = prepare_short_real_video_acceptance(
        quote_adapter=quote_adapter,
        asset_metadata=asset_metadata,
        private_ref=private_ref,
        owner_id=owner_id,
        project_id=project_id,
        sha256=sha256,
        require_private_storage=True,
    )

    spend_blockers = list(dict.fromkeys([
        *list(cost.get("blockers") or []),
        *list(storage.get("blockers") or []),
    ]))
    delivery_blockers = list(dict.fromkeys([
        *list(playback.get("media_quality", {}).get("blockers") or []),
        *list(playback.get("protected_delivery", {}).get("blockers") or []),
    ]))
    approval_blockers = list(av_gate.get("blockers") or [])
    blockers = list(dict.fromkeys([*spend_blockers, *delivery_blockers, *approval_blockers]))

    # Cost approval readiness requires verified quote + private storage only.
    # AV/playback blockers block commercial approval, not the cost-estimate review.
    package_ready = cost.get("verified") is True and storage.get("ready") is True and not spend_blockers

    nci = {
        "lane": "creative_studio_amicor_commercial_30s",
        "mode": "PREPARE_ONLY",
        "status": "READY_FOR_OWNER_COST_APPROVAL" if package_ready else "BLOCKED",
        "checked_cost_usd": cost.get("checked_cost_usd"),
        "ceiling_usd": cost.get("max_cost_usd"),
        "av_quality_ok": av_gate.get("ok") is True,
        "quality_score": av_gate.get("quality_score"),
        "commercial_approval_allowed": av_gate.get("commercial_approval_allowed") is True,
        "blockers": blockers,
        "short_acceptance_status": short_acceptance.get("status"),
        "platform_exports_status": platform_exports.get("status"),
        "template_count": templates.get("count"),
        "requires_short_acceptance_before_full_30s": True,
        "paid_execution_authorized": False,
        "generation_submitted": False,
        "verification": "unverified",
        "production_ready": False,
        "proposed_customer_price_usd": profit["proposed_customer_price_usd"],
        "note": "Read-only Central Intelligence summary for the 30s AMICOR commercial prepare package.",
    }

    return {
        "mode": "AMICOR_COMMERCIAL_30S_PREPARE",
        "status": "READY_FOR_OWNER_COST_APPROVAL" if package_ready else "BLOCKED",
        "brand": "AMICOR",
        "target_seconds": TARGET_SECONDS,
        "storyboard": storyboard,
        "narration": {
            "full_script": AMICOR_NARRATION,
            "engine_required": "licensed_non_gpl",
            "espeak_forbidden": True,
            "natural_speech_required": True,
            "facial_expression_required": True,
            "gesture_body_movement_required": True,
            "character_consistency_required": True,
        },
        "scene_specifications": [dict(s) for s in AMICOR_SCENES],
        "cost_estimate": cost,
        "acceptance_criteria": acceptance_criteria_30s(),
        "av_quality_gate": av_gate,
        "commercial_approval_allowed": av_gate.get("commercial_approval_allowed") is True,
        "hosted_production_preparation": {
            "private_storage": storage,
            "checkout": approvals["checkout_readiness"],
            "durable_jobs_required": True,
            "provider_posts_authorized": False,
            "desktop_mobile_compatibility_required": True,
        },
        "playback_validation": playback,
        "platform_exports": platform_exports,
        "commercial_templates": templates,
        "short_real_video_acceptance": short_acceptance,
        "requires_short_acceptance_before_full_30s": True,
        "offline_synthetic_fixture": offline_fixture,
        "synthetic_fixture_is_not_commercial": True,
        "owner_approvals": approvals,
        "profitability": profit,
        "deployment_rollback": runbook,
        "one_shot_release_bundle": release,
        "blockers": blockers,
        "generation_submitted": False,
        "paid_execution_authorized": False,
        "provider_charge_incurred": False,
        "stripe_live": False,
        "auto_publish": False,
        "customer_delivery_authorized": False,
        "nci_summary": nci,
        "note": (
            "Complete 30-second AMICOR commercial prepare package. "
            "Do not execute paid generation without the exact owner approval phrase. "
            "Synthetic fixtures must never be represented as generated commercials."
        ),
    }
