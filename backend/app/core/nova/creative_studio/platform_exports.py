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
    "cinematic_horizontal": {
        "label": "Horizontal cinematic",
        "aspect_ratio": "16:9",
        "max_seconds": 600,
        "video_codec": "h264",
        "audio_codec": "aac",
        "preferred_resolution": "1920x1080",
        "captions": "sidecar_or_burned",
        "filename_suffix": "cinematic-16x9",
    },
    "mobile_vertical": {
        "label": "Vertical mobile production",
        "aspect_ratio": "9:16",
        "max_seconds": 180,
        "video_codec": "h264",
        "audio_codec": "aac",
        "preferred_resolution": "1080x1920",
        "captions": "burned_or_vtt",
        "filename_suffix": "mobile-9x16",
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


def _aspect_ratio_label(width: Any, height: Any) -> str | None:
    try:
        w = int(width)
        h = int(height)
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0:
        return None
    ratio = w / h
    if abs(ratio - 16 / 9) < 0.08:
        return "16:9"
    if abs(ratio - 9 / 16) < 0.08:
        return "9:16"
    if abs(ratio - 1.0) < 0.08:
        return "1:1"
    return f"{w}:{h}"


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
    if meta.get("lip_sync_evidence_source") == "SYNTHETIC_TIMING_METADATA":
        blockers.append("LIP_SYNC_SYNTHETIC_METADATA_NOT_PROOF")

    source_aspect = (
        str(meta.get("aspect_ratio") or "").strip()
        or _aspect_ratio_label(meta.get("width"), meta.get("height"))
    )
    mobile_ready = (
        meta.get("mobile_download_ready") is True
        or meta.get("iphone_playback_verified") is True
        or str(meta.get("video_codec") or "").lower() in {"h264", "avc1"}
    )

    exports = []
    for name in selected:
        if name not in PLATFORM_PROFILES:
            continue
        profile = dict(PLATFORM_PROFILES[name])
        platform_blockers: list[str] = []
        if source_aspect and source_aspect != profile["aspect_ratio"]:
            platform_blockers.append("ASPECT_RATIO_REQUIRES_REFRAME")
        if name in {"instagram", "tiktok", "facebook"} and not mobile_ready:
            platform_blockers.append("MOBILE_COMPATIBILITY_UNVERIFIED")
        ready = not blockers and not platform_blockers
        exports.append({
            "platform": name,
            **profile,
            "source_aspect_ratio": source_aspect,
            "reframe_required": "ASPECT_RATIO_REQUIRES_REFRAME" in platform_blockers,
            "mobile_compatible": mobile_ready,
            "platform_blockers": platform_blockers,
            "ready": ready,
            "publish_authorized": False,
            "upload_authorized": False,
        })
    any_ready = any(row.get("ready") is True for row in exports)
    return {
        "mode": "PLATFORM_EXPORT_PREPARE",
        "status": "READY_FOR_OWNER_EXPORT" if not blockers and any_ready else "BLOCKED",
        "exports": exports,
        "blockers": blockers,
        "source_aspect_ratio": source_aspect,
        "mobile_compatible": mobile_ready,
        "auto_publish": False,
        "external_upload": False,
        "stripe_live": False,
        "note": "Prepare-only platform export package. No upload or publish performed.",
    }
