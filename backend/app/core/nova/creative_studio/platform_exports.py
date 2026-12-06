"""Professional export profiles for AMICOR commercials.

Prepare-only platform packaging specs. Does not upload, publish, or charge.
"""
from __future__ import annotations

from typing import Any, Mapping


PLATFORM_PROFILES: dict[str, dict[str, Any]] = {
    "website": {
        "label": "Website embed",
        "aspect_ratio": "16:9",
        "max_seconds": 30,
        "video_codec": "h264",
        "audio_codec": "aac",
        "preferred_resolution": "1280x720",
        "captions": "burned_or_vtt",
        "filename_suffix": "website",
    },
    "facebook": {
        "label": "Facebook",
        "aspect_ratio": "1:1",
        "max_seconds": 30,
        "video_codec": "h264",
        "audio_codec": "aac",
        "preferred_resolution": "1080x1080",
        "captions": "burned_in_required",
        "filename_suffix": "facebook",
    },
    "instagram": {
        "label": "Instagram Reels/Feed",
        "aspect_ratio": "9:16",
        "max_seconds": 30,
        "video_codec": "h264",
        "audio_codec": "aac",
        "preferred_resolution": "1080x1920",
        "captions": "burned_in_required",
        "filename_suffix": "instagram",
    },
    "tiktok": {
        "label": "TikTok",
        "aspect_ratio": "9:16",
        "max_seconds": 30,
        "video_codec": "h264",
        "audio_codec": "aac",
        "preferred_resolution": "1080x1920",
        "captions": "burned_in_required",
        "filename_suffix": "tiktok",
    },
    "youtube": {
        "label": "YouTube",
        "aspect_ratio": "16:9",
        "max_seconds": 30,
        "video_codec": "h264",
        "audio_codec": "aac",
        "preferred_resolution": "1920x1080",
        "captions": "sidecar_or_burned",
        "filename_suffix": "youtube",
    },
}


def list_platform_export_profiles() -> dict[str, Any]:
    return {
        "export_kind": "amicor_platform_export_profiles",
        "platforms": PLATFORM_PROFILES,
        "auto_publish": False,
        "external_upload": False,
        "note": "Profiles only. Owner must export and publish manually after approval.",
    }


def prepare_platform_export_package(
    *,
    platforms: list[str] | None = None,
    source_metadata: Mapping[str, Any] | None = None,
    av_quality_ok: bool | None = None,
) -> dict[str, Any]:
    meta = dict(source_metadata or {})
    selected = platforms or list(PLATFORM_PROFILES)
    unknown = [p for p in selected if p not in PLATFORM_PROFILES]
    blockers: list[str] = []
    if unknown:
        blockers.append("UNKNOWN_PLATFORM")
    if meta.get("fixture_kind") == "SYNTHETIC_OFFLINE_NOT_PROVIDER":
        blockers.append("SYNTHETIC_FIXTURE_NOT_EXPORTABLE_AS_COMMERCIAL")
    if av_quality_ok is False or meta.get("av_quality_ok") is False:
        blockers.append("AV_QUALITY_GATE_FAILED")
    if meta.get("commercial_complete") is not True and meta.get("commercial_approval_allowed") is not True:
        blockers.append("COMMERCIAL_NOT_APPROVED")

    exports = []
    for name in selected:
        if name not in PLATFORM_PROFILES:
            continue
        profile = PLATFORM_PROFILES[name]
        exports.append({
            "platform": name,
            **profile,
            "ready": not blockers,
            "publish_authorized": False,
            "upload_authorized": False,
        })
    return {
        "mode": "PLATFORM_EXPORT_PREPARE",
        "status": "READY_FOR_OWNER_EXPORT" if not blockers else "BLOCKED",
        "exports": exports,
        "blockers": blockers,
        "auto_publish": False,
        "external_upload": False,
        "stripe_live": False,
        "note": "Prepare-only platform export package. No upload or publish performed.",
    }
