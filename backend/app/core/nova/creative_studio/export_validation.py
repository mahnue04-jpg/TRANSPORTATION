"""15/30/60-second Creative Studio export validation. Offline only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.walking_presenter import validate_presenter_mp4

DURATION_BANDS = {
    15: (13.0, 17.0),
    30: (28.0, 32.0),
    60: (58.0, 62.0),
}


def validate_duration_export(
    mp4_path: Path | str,
    *,
    duration_seconds: int,
    caption_path: Path | str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate a playable commercial export for the 15/30/60 bands."""
    try:
        band = int(duration_seconds)
    except (TypeError, ValueError) as exc:
        raise ValueError("duration_seconds must be 15, 30, or 60") from exc
    limits = DURATION_BANDS.get(band)
    if limits is None:
        raise ValueError("duration_seconds must be 15, 30, or 60")

    path = Path(mp4_path)
    probe = validate_presenter_mp4(path, min_seconds=limits[0], max_seconds=limits[1])
    captions = Path(caption_path) if caption_path else path.with_suffix(".srt")
    caption_text = captions.read_text(encoding="utf-8") if captions.is_file() else ""
    meta = metadata or {}
    genuine = bool(meta.get("true_ai_motion_synthesis") is True and meta.get("preview_only") is not True)
    checks = {
        **(probe.get("checks") or {}),
        "captions_present": bool(caption_text.strip()) or meta.get("captions_burned_in") is True,
        "duration_band": band,
    }
    return {
        "ok": bool(probe.get("ok")) and checks["captions_present"] and checks.get("has_audio") is True,
        "duration_seconds": probe.get("duration_seconds"),
        "duration_band": band,
        "checks": checks,
        "playable_mp4": bool(probe.get("ok")),
        "audio_present": bool((probe.get("checks") or {}).get("has_audio")),
        "captions_present": checks["captions_present"],
        "preview_only": not genuine,
        "still_preview": not genuine,
        "genuine_motion": genuine,
        "genuine_motion_certified": False if not genuine else bool(meta.get("lip_sync") is True),
        "paid_provider_charges": False,
        "probe": probe,
    }
