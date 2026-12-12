"""Gated cinematic (provider) media engine — prepare/quote only by default.

Local Pillow/ffmpeg geometric animation is an animatic / storyboard preview
tool. It is never treated as professional commercial delivery.

This module plans real fal/Kling (and related) generation. It does not submit
paid jobs unless a separate owner-authorized Studio path is used.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.core.nova.creative_studio.fal_diagnostic import fal_first_shot_diagnostic
from app.core.nova.creative_studio.flags import (
    creative_guardrails,
    video_provider_live_enabled,
)
from app.core.nova.creative_studio.kling import AVATAR_MODEL, LIPSYNC_MODEL, MODEL
from app.core.nova.creative_studio.professional_pipeline import provider_capability_matrix

# Hard ceiling already enforced by Kling first-shot price guard.
GENOVA_5S_MAX_COST_USD = Decimal("1.00")
GENOVA_5S_SCRIPT = (
    "Meet AMICOR Nova — your AI workspace for everyday business work."
)


def local_engine_role() -> dict[str, Any]:
    return {
        "engine_id": "local_procedural_pillow_ffmpeg",
        "customer_facing_role": "storyboard_animatic_development_preview",
        "professional_commercial_delivery": False,
        "counts_as_realistic_character_animation": False,
        "note": (
            "Geometric / stick-figure / plate-illusion renders are optional "
            "animatics only. They are not cinematic producer output."
        ),
    }


def pronunciation_lexicon() -> dict[str, str]:
    """TTS spoken forms; captions keep brand spelling.

    Uses the owner-approved brand dictionary variant when available; otherwise
    the recovered edge-tts local commercial form. Owner must audition both.
    """
    try:
        from app.core.nova.creative_studio.brand_pronunciation import (
            approval_state,
            brand_dictionary,
        )

        state = approval_state()
        field = "spoken_am_ih_core" if state.get("variant_id") == "am_ih_core" else "spoken_ah_mih_kor"
        if not state.get("approved"):
            field = "spoken_ah_mih_kor"
        return {k: v[field] for k, v in brand_dictionary().items()}
    except Exception:
        return {
            "AMICOR": "AH-mih-kor",
            "AMICOR Nova": "AH-mih-kor Nova",
            "getamicor.com": "get AH-mih-kor dot com",
            "getamicor.com/nova-today": "get AH-mih-kor dot com slash nova today",
            "Genova": "Jen-oh-vah",
        }


def prepare_genova_5s_photoreal_test(*, probe_pricing: bool = True) -> dict[str, Any]:
    """Exact provider/model/cost quote for one 5s Genova walk+speech test.

    Never submits generation. Pricing probe is a GET only.
    """
    pricing = fal_first_shot_diagnostic() if probe_pricing else {
        "price_usd_five_seconds": None,
        "endpoint_id": MODEL,
        "provider_request_submitted": False,
        "blockers": ["PRICING_NOT_PROBED"],
    }
    expected = pricing.get("price_usd_five_seconds")
    try:
        expected_dec = Decimal(str(expected)) if expected is not None else None
    except Exception:
        expected_dec = None

    # Lipsync unit semantics vary; quote unit price honestly without inventing totals.
    lipsync_unit_price_usd = "0.014"
    avatar_per_second_usd = "0.0562"

    guards = creative_guardrails()
    live_video = bool(guards.get("VIDEO_PROVIDER_LIVE_ENABLED"))
    # Kling live is nested; read env via capability matrix.
    matrix = provider_capability_matrix()
    fal_row = next((p for p in matrix["providers"] if p["id"] == "fal_kling"), {})
    kling_live = fal_row.get("live_enabled") is True

    blockers: list[str] = []
    if not pricing.get("key_present"):
        blockers.append("FAL_KEY_MISSING")
    blockers.extend(list(pricing.get("blockers") or []))
    if not live_video:
        blockers.append("NOVA_CREATIVE_VIDEO_LIVE_ENABLED_OFF")
    if not kling_live:
        blockers.append("NOVA_CREATIVE_KLING_LIVE_ENABLED_OFF")
    if expected_dec is None:
        blockers.append("FIVE_SECOND_PRICE_UNVERIFIED")
    elif expected_dec > GENOVA_5S_MAX_COST_USD:
        blockers.append("EXPECTED_COST_EXCEEDS_MAX")

    within_ceiling = (
        expected_dec is not None and expected_dec <= GENOVA_5S_MAX_COST_USD
    )

    return {
        "schema": "nova_genova_5s_photoreal_test_prepare_v1",
        "status": "READY_FOR_OWNER_SPEND_APPROVAL" if not blockers else "BLOCKED_UNTIL_OWNER_APPROVAL",
        "provider_request_submitted": False,
        "paid_provider_charges": False,
        "live_customer_payments": False,
        "test": {
            "goal": (
                "Five-second photoreal Genova presenter demonstrating walking, "
                "facial movement, and synchronized speech."
            ),
            "script": GENOVA_5S_SCRIPT,
            "pronunciation": pronunciation_lexicon(),
            "source_still": (
                "Owner-approved Genova full-body presenter plate / project-approved image"
            ),
            "duration_seconds": 5,
        },
        "provider": {
            "vendor": "fal",
            "adapter": "fal_kling_video",
            "model": MODEL,
            "generation_mode": "image_to_video",
            "optional_lipsync_model": LIPSYNC_MODEL,
            "optional_avatar_model": AVATAR_MODEL,
        },
        "cost": {
            "currency": "USD",
            "expected_i2v_usd": str(expected_dec) if expected_dec is not None else None,
            "expected_i2v_basis": "unit_price $0.07/second × 5 seconds (pricing API)",
            "optional_lipsync_unit_price_usd": lipsync_unit_price_usd,
            "optional_lipsync_unit": "units (exact billed quantity verified at submit)",
            "optional_avatar_usd_per_second": avatar_per_second_usd,
            "recommended_path": "kling_i2v_5s_then_optional_lipsync",
            "maximum_expenditure_usd": str(GENOVA_5S_MAX_COST_USD),
            "within_maximum": within_ceiling,
            "provider_billing_guaranteed": False,
            "note": (
                "Authorize at most $1.00 for this single five-second test. "
                "Do not regenerate all five productions until this test passes owner QC."
            ),
        },
        "gates_before_submit": {
            "owner_spend_authorization_required": True,
            "studio_checkbox_authorize_one_five_second_shot": True,
            "max_cost_usd_field_required": True,
            "budget_confirmation_required": True,
            "video_live_flag": live_video,
            "kling_live_flag": kling_live,
            "approved_genova_image_required": True,
            "live_stripe_customer_payments": False,
        },
        "blockers": blockers,
        "local_animatic_role": local_engine_role(),
        "next_after_success": {
            "if_owner_approves_5s": (
                "Request separate authorization for the full 30s AMICOR commercial "
                "under the existing ≤ $8 COGS ceiling."
            ),
            "do_not": (
                "Do not spend on Harbor Charts, Pixel Park, or drama episodes "
                "before the 5s engine proof is accepted."
            ),
        },
        "pricing_probe": {
            "checked_at": pricing.get("checked_at"),
            "price_status": pricing.get("price_status"),
            "key_authenticated": pricing.get("key_authenticated"),
            "generation_enabled_by_this_check": False,
        },
    }


def prepare_genova_commercial_30s(*, probe_pricing: bool = True) -> dict[str, Any]:
    """Prepare-only quote for the reusable 30s Genova commercial (≤ $8)."""
    from app.core.nova.creative_studio.genova_commercial_engine import quote_genova_commercial_30s

    return quote_genova_commercial_30s(probe_pricing=probe_pricing)


def cinematic_customer_workflow() -> dict[str, Any]:
    """Map customer Studio steps onto real generation (gated) vs animatic preview."""
    return {
        "schema": "nova_cinematic_customer_workflow_v1",
        "animatic_preview_engine": local_engine_role(),
        "cinematic_engine": {
            "image_to_video": MODEL,
            "lipsync": LIPSYNC_MODEL,
            "talking_avatar": AVATAR_MODEL,
            "access": "Creative Studio first-shot / Genova / provider-commercial paths",
            "requires_cursor": False,
            "default_live": False,
        },
        "steps": [
            {"id": "sign_in", "engine": "studio"},
            {"id": "create_project", "engine": "studio"},
            {"id": "create_or_approve_character_image", "engine": "genova_upload_or_image_provider"},
            {"id": "write_script_with_pronunciation", "engine": "studio"},
            {"id": "select_voice", "engine": "edge_tts_or_openai_gated"},
            {"id": "optional_animatic_preview", "engine": "local_animatic"},
            {"id": "owner_budget_confirm", "engine": "studio"},
            {"id": "prepare_provider_quote", "engine": "cinematic_prepare"},
            {"id": "authorize_and_generate_scene", "engine": "fal_kling_gated"},
            {"id": "optional_lipsync", "engine": "fal_kling_lipsync_gated"},
            {"id": "preview_edit_regenerate_scene", "engine": "studio_selective_revision"},
            {"id": "assemble_export_download", "engine": "studio"},
            {"id": "prepare_genova_commercial_30s", "engine": "genova_commercial_engine"},
            {"id": "authorize_genova_30s_spend_ledger", "engine": "owner_gated"},
            {"id": "generate_six_kling_shots_then_assemble", "engine": "fal_kling_gated"},
            {"id": "master_narration_and_speech_timed_captions", "engine": "av_sync_pipeline"},
            {"id": "hybrid_lipsync_motion_scene_mux", "engine": "av_sync_pipeline"},
            {"id": "assemble_equal_av_scenes", "engine": "av_sync_pipeline"},
        ],
        "paid_provider_default_off": True,
        "live_customer_payments": False,
        "genova_30s_authorized_maximum_usd": "8.00",
        "av_sync_required_for_customer_delivery": True,
    }
