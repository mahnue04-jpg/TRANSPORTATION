"""Unified Creative Studio visual-production planning.

Reuses existing image, storyboard, soundtrack, preview-assemble, and export
routes. Paid stills and genuine motion stay blocked unless live flags, owner
budget, and verified credits are all present. Still or illustrated previews
are never labeled as genuine generation.
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

VISUAL_STYLES = ("photorealistic", "cartoon")
STYLE_DIRECTIONS = {
    "photorealistic": (
        "Photorealistic original image, natural lighting, realistic materials and proportions. "
        "Not cartoon, not illustrated, not anime, not a 3D toy render."
    ),
    "cartoon": (
        "Original cartoon illustration, clean shapes, stylized original characters, consistent line weight. "
        "Not photorealistic, not a photograph, not live-action."
    ),
}


def normalize_visual_style(value: str | None) -> str:
    style = str(value or "photorealistic").strip().lower()
    aliases = {
        "photoreal": "photorealistic",
        "photo": "photorealistic",
        "realistic": "photorealistic",
        "illustrated": "cartoon",
        "animation": "cartoon",
        "animated": "cartoon",
    }
    style = aliases.get(style, style)
    if style not in VISUAL_STYLES:
        raise ValueError("visual_style must be photorealistic or cartoon")
    return style


def character_identity_key(*, name: str, description: str, voice: str = "", visual_style: str = "") -> str:
    payload = {
        "name": str(name or "").strip(),
        "description": str(description or "").strip(),
        "voice": str(voice or "").strip(),
        "visual_style": str(visual_style or "").strip(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def character_reference(
    *,
    name: str,
    description: str,
    voice: str = "",
    visual_style: str = "photorealistic",
) -> dict[str, Any]:
    style = normalize_visual_style(visual_style)
    cleaned_name = str(name or "").strip()
    cleaned_description = str(description or "").strip()
    if not cleaned_name or len(cleaned_name) > 40:
        raise ValueError("Character reference needs a name up to 40 characters.")
    if not cleaned_description or len(cleaned_description) > 600:
        raise ValueError("Character reference needs an appearance description up to 600 characters.")
    identity = character_identity_key(
        name=cleaned_name,
        description=cleaned_description,
        voice=voice,
        visual_style=style,
    )
    return {
        "name": cleaned_name,
        "description": cleaned_description,
        "voice": str(voice or "").strip(),
        "visual_style": style,
        "identity_key": identity,
        "preview_only": True,
        "genuine_generation": False,
        "genuine_motion_certified": False,
    }


def apply_style_and_identity(
    prompt: str,
    *,
    visual_style: str,
    character: dict[str, Any] | None = None,
) -> str:
    style = normalize_visual_style(visual_style)
    parts = [str(prompt or "").strip(), STYLE_DIRECTIONS[style]]
    if character:
        parts.append(
            "Keep this same original character in every scene: "
            f"{character.get('name')}: {character.get('description')}. "
            f"Identity key {character.get('identity_key')}. "
            "Do not change face, age, wardrobe, or body proportions."
        )
    parts.append("No text, logos, watermarks, or provider marks.")
    return " ".join(part for part in parts if part)


def lock_storyboard_scenes(
    scenes: list[Any],
    *,
    visual_style: str,
    character: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    locked = []
    for scene in scenes:
        prompt = apply_style_and_identity(
            getattr(scene, "visual_prompt", "") or "",
            visual_style=visual_style,
            character=character,
        )
        scene.visual_prompt = prompt
        locked.append(
            {
                "id": scene.id,
                "index": scene.index,
                "heading": scene.heading,
                "visual_prompt": prompt,
                "identity_key": (character or {}).get("identity_key"),
                "visual_style": normalize_visual_style(visual_style),
                "image_generated": False,
                "motion_generated": False,
                "preview_only": True,
            }
        )
    return locked


def visual_provider_inventory() -> dict[str, Any]:
    """Readiness snapshot. Does not submit paid jobs or purchase credits."""
    from app.core.nova.creative_studio.flags import (
        image_provider_configured,
        image_provider_live_enabled,
        talking_presenter_provider_configured,
        talking_presenter_provider_live_enabled,
        video_provider_configured,
        video_provider_live_enabled,
        voice_provider_configured,
        voice_provider_live_enabled,
    )
    from app.core.nova.creative_studio.genuine_motion import genuine_motion_readiness
    from app.core.nova.creative_studio.preflight import accessible_balance_status, provider_readiness_matrix

    genuine = genuine_motion_readiness()
    openai_present = bool(str(os.getenv("OPENAI_API_KEY") or "").strip())
    fal_present = bool(str(os.getenv("FAL_KEY") or "").strip())
    image_live = image_provider_live_enabled()
    video_live = video_provider_live_enabled()
    return {
        "inventory_kind": "nova_creative_visual_provider_inventory",
        "openai_key_present": openai_present,
        "fal_key_present": fal_present,
        "image": {
            "adapter": "openai_image",
            "model": str(os.getenv("NOVA_CREATIVE_IMAGE_MODEL") or "gpt-image-2"),
            "configured": image_provider_configured(),
            "live_enabled": image_live,
            "photorealistic_style": True,
            "cartoon_style": True,
            "billable": True,
            "free_route": False,
        },
        "fal_flux_catalog": {
            "model": "fal-ai/flux/schnell",
            "adapter_wired": True,
            "listed_publicly": True,
            "planning_usd_per_megapixel": 0.003,
            "billable": True,
            "free_route": False,
            "note": "FLUX Schnell is wired for acceptance stills only and stays OFF until prepaid balance is verified.",
        },
        "video": {
            "adapter": "fal_kling_v3",
            "configured": video_provider_configured(),
            "live_enabled": video_live,
            "models": genuine.get("models"),
            "billable": True,
            "free_route": False,
            "five_second_planning_usd_audio_off": 0.56,
            "five_second_planning_usd_audio_on": 0.84,
        },
        "lipsync": {
            "model": "fal-ai/kling-video/lipsync/audio-to-video",
            "planning_usd_per_second": 0.014,
            "planning_usd_per_five_seconds": 0.07,
            "billable": True,
            "free_route": False,
        },
        "voice": {
            "configured": voice_provider_configured(),
            "live_enabled": voice_provider_live_enabled(),
            "free_preview_route": "edge-tts",
        },
        "talking_presenter": {
            "configured": talking_presenter_provider_configured(),
            "live_enabled": talking_presenter_provider_live_enabled(),
        },
        "readiness": provider_readiness_matrix(),
        "balance": accessible_balance_status(),
        "genuine_motion": genuine,
        "genuine_stills_available_without_spend": False,
        "genuine_motion_available_without_spend": False,
        "purchases_credits": False,
        "live_generation_invoked": False,
    }


def generation_blockers(*, inventory: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    snap = inventory or visual_provider_inventory()
    blockers: list[dict[str, Any]] = []
    image = snap.get("image") or {}
    if not image.get("configured"):
        blockers.append(
            {
                "capability": "prompt_to_original_image",
                "provider": "openai_image",
                "model": image.get("model"),
                "reason": "OPENAI_API_KEY is not configured in this environment.",
                "live_enabled": bool(image.get("live_enabled")),
            }
        )
    elif not image.get("live_enabled"):
        blockers.append(
            {
                "capability": "prompt_to_original_image",
                "provider": "openai_image",
                "model": image.get("model"),
                "reason": "Image generation is billable and NOVA_CREATIVE_IMAGE_LIVE_ENABLED is OFF.",
                "live_enabled": False,
            }
        )
    video = snap.get("video") or {}
    genuine = snap.get("genuine_motion") or {}
    if not video.get("live_enabled") or not genuine.get("billable_allowed"):
        blockers.append(
            {
                "capability": "image_to_video_5s",
                "provider": "fal_kling_v3",
                "model": ((video.get("models") or {}).get("image_to_video")),
                "reason": genuine.get("blocker")
                or "Genuine image-to-video requires live Kling flags, a dollar ceiling, and verified credits.",
                "planning_cost_usd_5s_audio_off": video.get("five_second_planning_usd_audio_off"),
                "live_enabled": bool(video.get("live_enabled")),
            }
        )
    blockers.append(
        {
            "capability": "two_character_animation",
            "provider": "fal_kling_v3",
            "model": ((video.get("models") or {}).get("image_to_video")),
            "reason": (
                "Two-character drama planning and identity keys are available offline. "
                "Photoreal two-character animation remains spend-gated and preview-only."
            ),
            "preview_only": True,
        }
    )
    return blockers


def acceptance_commands(*, project_id: str = "<project_id>") -> dict[str, str]:
    base = f"/api/nova/creative/projects/{project_id}"
    return {
        "status": "GET /api/nova/creative/visual-production/status",
        "workflow": f"POST {base}/visual-production",
        "storyboard": f"POST {base}/generate/storyboard",
        "image": f"POST {base}/generate/image",
        "genuine_5s": f"POST {base}/assemble/genuine-walking-proof",
        "preview_15_30_60": f"POST {base}/assemble/walking-commercial",
        "mix": f"POST {base}/soundtrack/mix",
        "validate": f"POST {base}/export/validate",
        "download": f"GET {base}/assets/<asset_id>/file",
        "note": (
            "Do not run paid generate/image or genuine-walking-proof until the owner "
            "authorizes spend, live flags, and a dollar ceiling. Preview assemble is not genuine motion."
        ),
    }
