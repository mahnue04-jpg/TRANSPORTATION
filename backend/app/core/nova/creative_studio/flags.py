"""Creative Studio guardrails. Defaults stay OFF for live media providers."""

from __future__ import annotations

import os

_TRUE = {"1", "true", "yes", "on"}


def _env_true(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in _TRUE


EXTERNAL_SUBMISSION_ENABLED = False
FINANCIAL_EXECUTION_ENABLED = False
EXTERNAL_PUBLISHING_ENABLED = False
CLIENT_CONTACT_ENABLED = False
RELEASE_STOP_ACTIVE = True


def director_v2_enabled() -> bool:
    """AMICOR AI Creative Director V2. Default OFF; not a sales toggle."""
    return _env_true("NOVA_CREATIVE_DIRECTOR_V2_ENABLED")


def image_provider_configured() -> bool:
    """Use the existing server-side OpenAI credential; never expose its value."""
    return bool(str(os.getenv("OPENAI_API_KEY") or "").strip())


def image_provider_live_enabled() -> bool:
    """Credentials alone never activate cost-bearing image generation."""
    return _env_true("NOVA_CREATIVE_IMAGE_LIVE_ENABLED")


def selected_video_provider() -> str:
    return str(os.getenv("NOVA_CREATIVE_VIDEO_PROVIDER") or "runway").strip().lower()


def video_provider_configured() -> bool:
    """Check only the selected provider's credential without exposing it."""
    selected = selected_video_provider()
    if selected in {"fal", "kling", "fal_kling"}:
        return bool(str(os.getenv("FAL_KEY") or "").strip())
    if selected not in {"runway", "runway_video"}:
        return False
    return bool(str(os.getenv("RUNWAYML_API_SECRET") or os.getenv("NOVA_CREATIVE_VIDEO_API_KEY") or "").strip())


def video_provider_live_enabled() -> bool:
    """Switching providers never implicitly activates new paid generation."""
    enabled = _env_true("NOVA_CREATIVE_VIDEO_LIVE_ENABLED")
    if selected_video_provider() in {"fal", "kling", "fal_kling"}:
        return enabled and _env_true("NOVA_CREATIVE_KLING_LIVE_ENABLED")
    return enabled


def voice_provider_configured() -> bool:
    """Reuse the existing OpenAI server credential for speech generation."""
    return bool(str(os.getenv("OPENAI_API_KEY") or "").strip())


def voice_provider_live_enabled() -> bool:
    """Credentials alone never activate cost-bearing voice generation."""
    return _env_true("NOVA_CREATIVE_VOICE_LIVE_ENABLED")


def talking_presenter_provider_configured() -> bool:
    """D-ID API credential for talking presenter generation."""
    return bool(str(os.getenv("DID_API_KEY") or "").strip())


def talking_presenter_provider_live_enabled() -> bool:
    """Credentials alone never activate cost-bearing talking presenter generation."""
    return _env_true("NOVA_CREATIVE_TALKING_PRESENTER_LIVE_ENABLED")


def creative_guardrails() -> dict[str, bool | str | dict]:
    from app.core.nova.creative_studio.media_durability import media_storage_status
    from app.core.nova.creative_studio.studio_checkout import checkout_readiness, public_pricing

    pricing = public_pricing()
    checkout = checkout_readiness()
    media = media_storage_status()
    image_live = image_provider_live_enabled()
    video_live = video_provider_live_enabled()
    voice_live = voice_provider_live_enabled()
    talking_live = talking_presenter_provider_live_enabled()
    return {
        "EXTERNAL_SUBMISSION_ENABLED": EXTERNAL_SUBMISSION_ENABLED,
        "FINANCIAL_EXECUTION_ENABLED": FINANCIAL_EXECUTION_ENABLED,
        "EXTERNAL_PUBLISHING_ENABLED": EXTERNAL_PUBLISHING_ENABLED,
        "CLIENT_CONTACT_ENABLED": CLIENT_CONTACT_ENABLED,
        "RELEASE_STOP_ACTIVE": RELEASE_STOP_ACTIVE,
        "CREATIVE_DIRECTOR_V2_ENABLED": director_v2_enabled(),
        "CREATIVE_DIRECTOR_V2_DEFAULT": False,
        "CREATIVE_DIRECTOR_INTELLIGENCE": "deterministic_templates",
        "CREATIVE_DIRECTOR_LIVE_MODEL": False,
        "CREATIVE_DIRECTOR_LIVE_AI": "BLOCKED",
        "CREATIVE_DIRECTOR_MOTION": "illustrated_puppet_keyframes",
        "IMAGE_PROVIDER_CONFIGURED": image_provider_configured(),
        "IMAGE_PROVIDER_LIVE_ENABLED": image_live,
        "VIDEO_PROVIDER_CONFIGURED": video_provider_configured(),
        "VIDEO_PROVIDER_LIVE_ENABLED": video_live,
        "VOICE_PROVIDER_CONFIGURED": voice_provider_configured(),
        "VOICE_PROVIDER_LIVE_ENABLED": voice_live,
        "TALKING_PRESENTER_PROVIDER_CONFIGURED": talking_presenter_provider_configured(),
        "TALKING_PRESENTER_PROVIDER_LIVE_ENABLED": talking_live,
        "PLANNING_MODE_AVAILABLE": True,
        "MODE": "PLANNING_SCRIPT_STORYBOARD",
        # Issue #351/#700 TEST surface — free assemble is preview-only, not genuine motion.
        "DISPLAY_NAME": "AMICOR Creative Studio",
        "WALKING_COMMERCIAL_TEST_READY": True,
        "GENUINE_MOTION_AVAILABLE_WITHOUT_SPEND": False,
        "FREE_WALKING_ASSEMBLE_SECONDS": [15, 30, 60],
        "FREE_WALKING_ASSEMBLE_IS_PREVIEW_ONLY": True,
        "STUDIO_CHECKOUT_TEST_MODE": str(checkout.get("payment_mode") or "unconfigured"),
        "STUDIO_CHECKOUT_REAL_TEST_AVAILABLE": bool(checkout.get("real_test_checkout_available")),
        "STUDIO_CHECKOUT_SIMULATION_AVAILABLE": bool(checkout.get("local_test_simulation_available")),
        "STUDIO_CUSTOMER_PRICE_USD": pricing.get("customer_price_usd"),
        "STUDIO_RENDER_COST_CEILING_USD": pricing.get("internal_render_cost_ceiling_usd"),
        "LIVE_STRIPE_BLOCKED": bool(checkout.get("live_blocked")) or not bool(checkout.get("live_checkout_available")),
        "LIVE_STRIPE_CHECKOUT_AVAILABLE": bool(checkout.get("live_checkout_available")),
        "STUDIO_WEBHOOK_CONFIGURED": bool(checkout.get("stripe_webhook_configured")),
        "STUDIO_DURABLE_ORDERS": True,
        "PAID_PROVIDER_LIVE_DEFAULT_OFF": True,
        "CREATIVE_STUDIO_SALES_ENABLED": False,
        "MEDIA_STORAGE": media,
        # Explicit spend vs free capability labels for owner ops.
        "CAPABILITY_LABELS": {
            "local_walking_assemble_15_30_60": {
                "functional_without_spend": True,
                "spend_gated": False,
                "genuine_photoreal_motion": False,
                "preview_only": True,
                "note": (
                    "Free local static Genova plate or illustrated stick-figure preview + "
                    "edge-tts narration + captions. Not genuine walking or lip synthesis."
                ),
            },
            "image_generate_edit_restore": {
                "functional_without_spend": False,
                "spend_gated": True,
                "live_enabled": image_live,
                "styles": ["photorealistic", "cartoon"],
                "routes": [
                    "/generate/image",
                    "/generate/image-edit?mode=edit|restore|enhance|...",
                    "/visual-production",
                ],
                "note": "Photorealistic and cartoon prompts are supported. Live OpenAI spend requires NOVA_CREATIVE_IMAGE_LIVE_ENABLED + budget confirm. Illustrated previews are not genuine generation.",
            },
            "image_to_video_text_to_video": {
                "functional_without_spend": False,
                "spend_gated": True,
                "live_enabled": video_live,
                "providers": ["runway", "fal_kling"],
                "note": "Provider routes exist; live flags default OFF. Local still-hold fallback is not genuine motion.",
            },
            "paid_photoreal_motion_kling_did": {
                "functional_without_spend": False,
                "spend_gated": True,
                "live_enabled": video_live or talking_live,
                "owner_approval_dependency": True,
                "required_for_genuine_walking_acceptance": True,
                "models": {
                    "image_to_video": "fal-ai/kling-video/v3/pro/image-to-video",
                    "lipsync": "fal-ai/kling-video/lipsync/audio-to-video",
                },
                "budget_env": "NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD",
                "note": (
                    "Paid photoreal motion (Kling v3 Pro via fal + lipsync) is the authorized path "
                    "for genuine walking + lip re-synthesis. Requires live flags, an explicit dollar "
                    "ceiling, and existing fal credits. Do not purchase or top up credits from this agent."
                ),
            },
            "neural_voice_openai": {
                "functional_without_spend": False,
                "spend_gated": True,
                "live_enabled": voice_live,
                "note": "Preview commercials use free edge-tts; OpenAI voice is spend-gated.",
            },
            "music_soundtrack_hiphop_sfx_mix": {
                "functional_without_spend": True,
                "spend_gated": False,
                "implemented": True,
                "status": "original_genre_scores",
                "note": (
                    "Original hip-hop, R&B, gospel, instrumental, and cinematic scores can be generated with tempo and instrument controls. "
                    "Local mastering and MP3 export are available. Synthesized vocals stay commercially AMBER. "
                    "Offline soundtrack mix with narration ducking is available for synthetic, user-supplied, or licensed beds."
                ),
            },
            "soundtrack_mix_ducking": {
                "functional_without_spend": True,
                "spend_gated": False,
                "implemented": True,
                "preview_only": True,
                "note": "Mixes narration over a ducked bed. Does not generate original music or certify genuine motion.",
            },
            "ai_creative_director_v2": {
                "functional_without_spend": True,
                "spend_gated": False,
                "implemented": True,
                "default_enabled": False,
                "live_model": False,
                "modes": ["guided", "automatic", "professional"],
                "note": (
                    "Built-in AMICOR AI Creative Director uses deterministic guided templates. "
                    "It is not live model intelligence. Default OFF. No paid providers, "
                    "checkout, or Magical Forest Adventure access."
                ),
            },
            "movie_production_engine": {
                "functional_without_spend": True,
                "spend_gated": False,
                "implemented": "partial",
                "supports": [
                    "script",
                    "storyboard",
                    "scene_sequencing",
                    "durable_project_storage",
                    "ffmpeg_film_assembly",
                    "mp4_export",
                ],
                "not_genuine_without_paid_motion": [
                    "character_continuity_photoreal",
                    "multi_character_photoreal",
                    "dialogue_lip_sync",
                    "cinematic_camera_ai",
                ],
                "note": "Planning + local assemble work; photoreal cinematic motion remains spend-gated.",
            },
        },
    }
