"""Professional production pipeline audit and gated provider capability matrix.

Honesty rules:
- Local procedural / plate-illusion outputs are never labeled provider_cinematic.
- Moving a still image is not realistic character performance.
- Paid fal / Kling / Genova / OpenAI / D-ID / Runway submits stay OFF until
  the owner explicitly approves spend.
"""

from __future__ import annotations

import os
from typing import Any, Literal

from app.core.nova.creative_studio.flags import (
    creative_guardrails,
    image_provider_configured,
    image_provider_live_enabled,
    selected_video_provider,
    talking_presenter_provider_configured,
    talking_presenter_provider_live_enabled,
    video_provider_configured,
    video_provider_live_enabled,
    voice_provider_configured,
    voice_provider_live_enabled,
)

ProductionQualityClass = Literal[
    "local_procedural",
    "local_plate_illusion",
    "provider_cinematic_gated",
]

QUALITY_CLASSES: tuple[str, ...] = (
    "local_procedural",
    "local_plate_illusion",
    "provider_cinematic_gated",
)

# Local engines are retained only as storyboard / animatic / development previews.
LOCAL_ENGINE_CUSTOMER_ROLE = "storyboard_animatic_development_preview"

# Stages the Studio claims to cover. `local_substitute` means the current
# default path is synthetic/local rather than cinematic provider media.
PIPELINE_STAGES: tuple[dict[str, Any], ...] = (
    {
        "id": "script_generation",
        "label": "Script generation",
        "default_engine": "planning_llm_or_template",
        "local_substitute": False,
        "provider_cinematic": False,
        "notes": "Planning scripts are first-class; not video media.",
    },
    {
        "id": "storyboard_generation",
        "label": "Storyboard generation",
        "default_engine": "planning_storyboard",
        "local_substitute": False,
        "provider_cinematic": False,
        "notes": "Scene cards and prompts; not finished video.",
    },
    {
        "id": "character_creation",
        "label": "Character creation",
        "default_engine": "character_identity_profiles",
        "local_substitute": True,
        "provider_cinematic": False,
        "notes": "Reusable identity profiles; illustrated until provider refs approved.",
    },
    {
        "id": "scene_generation",
        "label": "Scene generation",
        "default_engine": "local_scene_assembly",
        "local_substitute": True,
        "provider_cinematic": False,
        "notes": "Local Pillow/ffmpeg scenes unless LIVE video is owner-approved.",
    },
    {
        "id": "image_generation",
        "label": "Image generation",
        "default_engine": "openai_image_gated",
        "local_substitute": True,
        "provider_cinematic": False,
        "notes": "Paid image LIVE stays OFF by default.",
    },
    {
        "id": "video_generation",
        "label": "Video generation",
        "default_engine": "runway_or_fal_kling_gated",
        "local_substitute": True,
        "provider_cinematic": False,
        "notes": "Text/image/character-to-video require LIVE + owner spend approval.",
    },
    {
        "id": "character_animation",
        "label": "Character animation",
        "default_engine": "local_procedural_or_plate_illusion",
        "local_substitute": True,
        "provider_cinematic": False,
        "notes": "Plate zoom/pan is local_plate_illusion — not realistic walking.",
    },
    {
        "id": "voice_generation",
        "label": "Voice generation",
        "default_engine": "edge_tts_or_openai_gated",
        "local_substitute": True,
        "provider_cinematic": False,
        "notes": "Default free edge-tts; OpenAI voice is LIVE-gated.",
    },
    {
        "id": "dialogue_synchronization",
        "label": "Dialogue synchronization",
        "default_engine": "local_timing_cues",
        "local_substitute": True,
        "provider_cinematic": False,
        "notes": "Word/caption timing locally; not provider lip re-synthesis.",
    },
    {
        "id": "lip_synchronization",
        "label": "Lip synchronization",
        "default_engine": "phoneme_mouth_overlay",
        "local_substitute": True,
        "provider_cinematic": False,
        "notes": "Mouth aperture overlays are not cinematic lip-sync proof.",
    },
    {
        "id": "camera_movement",
        "label": "Camera movement",
        "default_engine": "local_pan_bob",
        "local_substitute": True,
        "provider_cinematic": False,
        "notes": "Synthetic camera offsets; not captured cinematography.",
    },
    {
        "id": "scene_assembly",
        "label": "Scene assembly",
        "default_engine": "ffmpeg_concat",
        "local_substitute": False,
        "provider_cinematic": False,
        "notes": "Real ffmpeg assembly of whatever scene media exists.",
    },
    {
        "id": "editing",
        "label": "Editing",
        "default_engine": "scene_replace_reorder_regenerate",
        "local_substitute": False,
        "provider_cinematic": False,
        "notes": "Per-scene revision without full production wipe when supported.",
    },
    {
        "id": "final_rendering",
        "label": "Final rendering",
        "default_engine": "ffmpeg_master",
        "local_substitute": False,
        "provider_cinematic": False,
        "notes": "Local H.264/AAC masters until provider cinematic path is approved.",
    },
    {
        "id": "export_delivery",
        "label": "Export and delivery",
        "default_engine": "platform_export_profiles",
        "local_substitute": False,
        "provider_cinematic": False,
        "notes": "Prepare-only platform packages; no auto-publish.",
    },
)


def classify_visual_mode(visual_mode: str | None) -> ProductionQualityClass:
    mode = str(visual_mode or "").strip()
    if mode in {
        "local_studio_plate_walk_illusion",
        "genova_photoreal_plate",  # deprecated alias — still plate illusion
    }:
        return "local_plate_illusion"
    if mode in {
        "provider_cinematic",
        "kling_motion",
        "fal_kling",
        "runway_gen3",
        "did_talking_presenter",
    }:
        return "provider_cinematic_gated"
    return "local_procedural"


def honesty_labels_for_class(quality_class: str) -> dict[str, Any]:
    if quality_class == "local_plate_illusion":
        return {
            "production_quality_class": "local_plate_illusion",
            "engine_role": LOCAL_ENGINE_CUSTOMER_ROLE,
            "professional_commercial_delivery": False,
            "counts_as_realistic_character_animation": False,
            "realistic_human_performance": False,
            "real_motion": False,
            "true_ai_motion_synthesis": False,
            "provider_cinematic": False,
            "honesty_label": (
                "ANIMATIC/PREVIEW only — plate walk-illusion. "
                "Not realistic walking; not professional commercial delivery."
            ),
        }
    if quality_class == "provider_cinematic_gated":
        return {
            "production_quality_class": "provider_cinematic_gated",
            "engine_role": "provider_cinematic_gated",
            "professional_commercial_delivery": False,
            "counts_as_realistic_character_animation": False,
            "realistic_human_performance": False,
            "real_motion": False,
            "true_ai_motion_synthesis": False,
            "provider_cinematic": False,
            "honesty_label": (
                "Provider cinematic path is gated. No paid submit without owner approval."
            ),
        }
    return {
        "production_quality_class": "local_procedural",
        "engine_role": LOCAL_ENGINE_CUSTOMER_ROLE,
        "professional_commercial_delivery": False,
        "counts_as_realistic_character_animation": False,
        "realistic_human_performance": False,
        "real_motion": False,
        "true_ai_motion_synthesis": False,
        "provider_cinematic": False,
        "honesty_label": (
            "ANIMATIC/STORYBOARD preview only — local procedural geometry. "
            "Not cinematic AI character performance; not a commercial deliverable."
        ),
    }


def _bucket(*, configured: bool, live: bool) -> str:
    if configured and live:
        return "available"
    if configured and not live:
        return "disabled"
    return "unavailable"


def provider_capability_matrix() -> dict[str, Any]:
    """Read existing flags/providers without network spend or paid submits."""
    selected = selected_video_provider()
    guards = creative_guardrails()
    providers = [
        {
            "id": "openai_image",
            "kind": "image",
            "capabilities": ["text_to_image", "reference_image"],
            "configured": image_provider_configured(),
            "live_enabled": image_provider_live_enabled(),
            "bucket": _bucket(
                configured=image_provider_configured(),
                live=image_provider_live_enabled(),
            ),
            "paid": True,
        },
        {
            "id": "runway_video" if selected in {"runway", "runway_video"} else f"selected_video:{selected}",
            "kind": "video",
            "capabilities": [
                "text_to_video",
                "image_to_video",
                "video_extension",
                "camera_motion",
            ],
            "configured": video_provider_configured(),
            "live_enabled": video_provider_live_enabled(),
            "bucket": _bucket(
                configured=video_provider_configured(),
                live=video_provider_live_enabled(),
            ),
            "paid": True,
            "selected_provider": selected,
        },
        {
            "id": "fal_kling",
            "kind": "video",
            "capabilities": [
                "image_to_video",
                "character_to_video",
                "multi_scene",
                "lipsync",
                "talking_avatar",
                "scene_continuation",
            ],
            "configured": bool((os.getenv("FAL_KEY") or "").strip()),
            "live_enabled": video_provider_live_enabled()
            and str(os.getenv("NOVA_CREATIVE_KLING_LIVE_ENABLED") or "").strip().lower()
            in {"1", "true", "yes", "on"},
            "bucket": _bucket(
                configured=bool((os.getenv("FAL_KEY") or "").strip()),
                live=video_provider_live_enabled()
                and str(os.getenv("NOVA_CREATIVE_KLING_LIVE_ENABLED") or "").strip().lower()
                in {"1", "true", "yes", "on"},
            ),
            "paid": True,
        },
        {
            "id": "openai_voice",
            "kind": "voice",
            "capabilities": ["multi_voice_dialogue", "emotional_delivery"],
            "configured": voice_provider_configured(),
            "live_enabled": voice_provider_live_enabled(),
            "bucket": _bucket(
                configured=voice_provider_configured(),
                live=voice_provider_live_enabled(),
            ),
            "paid": True,
        },
        {
            "id": "d-id",
            "kind": "talking_presenter",
            "capabilities": ["lip_sync", "talking_head", "character_to_video"],
            "configured": talking_presenter_provider_configured(),
            "live_enabled": talking_presenter_provider_live_enabled(),
            "bucket": _bucket(
                configured=talking_presenter_provider_configured(),
                live=talking_presenter_provider_live_enabled(),
            ),
            "paid": True,
        },
        {
            "id": "edge_tts_local",
            "kind": "voice",
            "capabilities": ["multi_voice_dialogue", "captions"],
            "configured": True,
            "live_enabled": True,
            "bucket": "available",
            "paid": False,
            "notes": "Free local neural TTS used for acceptance media.",
        },
        {
            "id": "local_procedural_renderer",
            "kind": "video",
            "capabilities": [
                "scene_assembly",
                "procedural_character_motion",
                "plate_walk_illusion",
                "export",
            ],
            "configured": True,
            "live_enabled": True,
            "bucket": "available",
            "paid": False,
            "notes": "Not cinematic provider media.",
        },
    ]
    available_paid = [p for p in providers if p.get("paid") and p.get("bucket") == "available"]
    return {
        "schema": "nova_professional_pipeline_capability_matrix_v1",
        "paid_provider_charges": False,
        "owner_spend_required_for_cinematic": True,
        "live_customer_payments": False,
        "quality_classes": list(QUALITY_CLASSES),
        "pipeline_stages": list(PIPELINE_STAGES),
        "providers": providers,
        "available_paid_providers": [p["id"] for p in available_paid],
        "guardrails": {
            "PAID_PROVIDER_LIVE_DEFAULT_OFF": guards.get("PAID_PROVIDER_LIVE_DEFAULT_OFF"),
            "LIVE_STRIPE_BLOCKED": guards.get("LIVE_STRIPE_BLOCKED"),
            "IMAGE_PROVIDER_LIVE_ENABLED": guards.get("IMAGE_PROVIDER_LIVE_ENABLED"),
            "VIDEO_PROVIDER_LIVE_ENABLED": guards.get("VIDEO_PROVIDER_LIVE_ENABLED"),
            "VOICE_PROVIDER_LIVE_ENABLED": guards.get("VOICE_PROVIDER_LIVE_ENABLED"),
            "TALKING_PRESENTER_PROVIDER_LIVE_ENABLED": guards.get(
                "TALKING_PRESENTER_PROVIDER_LIVE_ENABLED"
            ),
        },
        "misclassification_corrections": {
            "genova_photoreal_plate": "local_studio_plate_walk_illusion",
            "plate_zoom_is_not_walking": True,
            "illustrated_bob_is_not_photoreal_performance": True,
        },
    }


def pipeline_audit_report() -> dict[str, Any]:
    matrix = provider_capability_matrix()
    substitutes = [s for s in PIPELINE_STAGES if s.get("local_substitute")]
    return {
        "schema": "nova_professional_pipeline_audit_v1",
        "verdict": "LOCAL_SUBSTITUTES_ACTIVE_CINEMATIC_GATED",
        "local_substitute_stages": [s["id"] for s in substitutes],
        "capability_matrix": matrix,
        "owner_actions_required": [
            "Approve paid provider credit spend for cinematic commercial/drama/cartoon motion.",
            "Keep LIVE Stripe customer payments OFF until quality approval.",
            "Treat current MP4s as improved local procedural previews, not photoreal delivery.",
        ],
    }
