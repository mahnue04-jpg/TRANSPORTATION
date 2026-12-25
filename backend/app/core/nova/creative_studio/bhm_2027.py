"""Black History Month February 2027 — reusable internal production project skeleton.

Does not publish. Does not call paid providers. Owner approval required before any
public release. Supports historically accurate, culturally respectful storytelling
structure only; media generation still follows Creative Studio spend gates.
"""

from __future__ import annotations

from typing import Any

BHM_YEAR = 2027
BHM_MONTH = 2
BHM_PROJECT_TYPE = "short_video"
BHM_PLATFORM = "internal_documentary"

BHM_CHARACTER_BIBLE = {
    "primary_narrator": {
        "role": "documentary narrator",
        "guidance": (
            "Warm, precise documentary narration. Avoid stereotypes. Prefer primary "
            "sources and owner-approved historical notes. Preserve dignity and accuracy."
        ),
    },
    "on_camera_presenter": {
        "role": "optional on-camera host",
        "attire": "respectful professional or period-appropriate wardrobe as briefed",
        "identity_lock": (
            "Keep face, hair, complexion, and wardrobe consistent across scenes. "
            "Do not restyle identity between cuts without owner approval."
        ),
    },
}

BHM_ASSET_FOLDERS = [
    "01_script",
    "02_storyboard",
    "03_character_references",
    "04_scene_stills",
    "05_audio_tracks",
    "06_soundtrack_notes",
    "07_assembly",
    "08_final_export",
]


def black_history_month_project_template(
    *,
    working_title: str = "AMICOR Black History Month 2027 — Internal Documentary",
    theme: str = "Community, enterprise, and dignified historical storytelling",
) -> dict[str, Any]:
    """Return a reusable production skeleton for February 2027 BHM films."""
    script_outline = [
        {
            "act": 1,
            "heading": "Opening frame",
            "seconds": "0-20",
            "intent": "Establish place, people, and respectful documentary tone.",
            "voiceover": "Owner-approved opening narration with accurate names and dates.",
        },
        {
            "act": 2,
            "heading": "Historical core",
            "seconds": "20-90",
            "intent": "Document verified historical beats with source notes.",
            "voiceover": "Primary-source-aligned narration; no invented quotes.",
        },
        {
            "act": 3,
            "heading": "Living continuity",
            "seconds": "90-140",
            "intent": "Connect history to present community or enterprise context carefully.",
            "voiceover": "Present-day bridge without erasing historical specificity.",
        },
        {
            "act": 4,
            "heading": "Closing dedication",
            "seconds": "140-180",
            "intent": "Dedication, credits placeholders, and non-publish hold.",
            "voiceover": "Closing dedication. Do not publish without owner approval.",
        },
    ]
    storyboard_slots = [
        {
            "scene_index": index + 1,
            "heading": beat["heading"],
            "duration_hint_seconds": beat["seconds"],
            "visual": "Owner-approved still or paid-provider scene when authorized",
            "audio": "Narration track + optional original soundtrack when implemented",
            "continuity": "Lock character references before rendering",
            "music_mood_note": "Documentary underscore notes only — music engine not implemented",
        }
        for index, beat in enumerate(script_outline)
    ]
    return {
        "display_name": "AMICOR Creative Studio",
        "program": "Black History Month",
        "year": BHM_YEAR,
        "month": BHM_MONTH,
        "project_type": BHM_PROJECT_TYPE,
        "platform": BHM_PLATFORM,
        "working_title": working_title,
        "theme": theme,
        "publish": False,
        "external_publishing": False,
        "owner_approval_required_before_publish": True,
        "sales_enabled": False,
        "folder_structure": list(BHM_ASSET_FOLDERS),
        "character_bible": BHM_CHARACTER_BIBLE,
        "script_outline": script_outline,
        "storyboard_slots": storyboard_slots,
        "audio_plan": {
            "documentary_narration": "edge-tts or spend-gated OpenAI voice when live-enabled",
            "original_soundtrack": "Original local genre scores are available. Commercial vocal clearance stays AMBER.",
            "sfx": "NOT_IMPLEMENTED",
            "mix_master": "Local high-pass, compression, and peak limiting. Not a commercial master certification.",
        },
        "motion_plan": {
            "genuine_photoreal_walking": "requires owner-approved Kling/D-ID credits",
            "zero_spend_preview": "static plate or illustrated preview only",
            "acceptance_without_paid_motion": "FAIL",
        },
        "final_export": {
            "target_container": "mp4",
            "video_codec": "h264",
            "audio_codec": "aac",
            "publish_without_owner_approval": False,
        },
        "compliance": {
            "historically_accurate": True,
            "culturally_respectful": True,
            "no_public_publish_without_owner_approval": True,
            "preserve_commercial_usage_rights": True,
        },
    }


def seed_bhm_project_metadata(existing: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge BHM template into project metadata without wiping unrelated keys."""
    meta = dict(existing or {})
    template = black_history_month_project_template()
    meta["black_history_month_2027"] = template
    meta["display_name"] = "AMICOR Creative Studio"
    meta["publish"] = False
    meta["external_publishing"] = False
    return meta
