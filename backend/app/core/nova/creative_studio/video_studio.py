"""Generative AI Video Studio capability surface for Creative Studio.

Routes to existing commercial / cinematic / walking-presenter paths.
Does not submit paid jobs without owner authorization.
"""

from __future__ import annotations

from typing import Any

from .flags import creative_guardrails
from .lipsync_strategy import strategy_report
from .provider_registry import select_engine


VIDEO_CAPABILITIES = [
    {"id": "text_to_video", "gated": True, "local_fallback": "title_cards_animatic"},
    {"id": "image_to_video", "gated": True, "local_fallback": "plate_motion_illusion"},
    {"id": "photograph_animation", "gated": True, "requires_explicit_permission": True},
    {"id": "ai_presenters", "gated": True, "local_fallback": "walking_presenter_animatic"},
    {"id": "consistent_characters", "gated": True, "notes": "Drama character profiles + Genova identity"},
    {"id": "natural_voice_narration", "gated": False, "engine": "edge_tts"},
    {"id": "accurate_lip_sync", "gated": True, "notes": "Speech-length clips; master audio timeline"},
    {"id": "synchronized_captions", "gated": False, "engine": "word_level_srt"},
    {"id": "scene_transitions", "gated": False, "engine": "ffmpeg"},
    {"id": "background_music", "gated": False, "notes": "Only assets with cleared usage rights"},
    {"id": "commercials", "gated": True},
    {"id": "educational", "gated": True},
    {"id": "short_films", "gated": True},
    {"id": "social_content", "gated": True},
]

FORMATS = ["9:16", "16:9", "1:1"]
DURATIONS = [15, 30, 60, 90, 120]


def video_studio_status() -> dict[str, Any]:
    guards = creative_guardrails()
    return {
        "schema": "nova_video_studio_status_v1",
        "capabilities": VIDEO_CAPABILITIES,
        "formats": FORMATS,
        "durations_seconds": DURATIONS,
        "selected_engines": {
            "voice": select_engine("voice"),
            "video": select_engine("video"),
            "lipsync": select_engine("lipsync"),
            "assembly": select_engine("assembly"),
        },
        "lipsync_policy": strategy_report()["policy"],
        "live_video_enabled": bool(guards.get("VIDEO_PROVIDER_LIVE_ENABLED")),
        "live_stripe_blocked": bool(guards.get("LIVE_STRIPE_BLOCKED")),
        "photograph_animation_default": False,
        "honesty": {
            "local_animatic_is_not_photoreal": True,
            "provider_success_not_quality": True,
            "master_audio_is_timeline_authority": True,
        },
    }


def production_length_plan(seconds: int) -> dict[str, Any]:
    if seconds < 5:
        raise ValueError("Unsupported duration")
    return {
        "duration_seconds": seconds,
        "supported_preset": seconds in DURATIONS,
        "recommended_workflow": [
            "approve_script",
            "approve_pronunciation",
            "generate_master_narration",
            "audio_quality_gate",
            "word_caption_alignment",
            "authorize_video_spend_if_needed",
            "lipsync_on_speech_length_clips",
            "assemble_on_unified_timeline",
            "final_qc_watch_listen",
            "owner_export_approval",
        ],
        "drift_risk": "higher" if seconds >= 60 else "moderate" if seconds >= 30 else "lower",
        "notes": "Longer videos must keep one master narration track; never pad with duplicated lines.",
    }
