"""15/30/60-second Creative Studio export validation. Offline only.

Technical validation is not commercial approval. Genuine-motion certification
uses the persisted server-side gate and never trusts caller-supplied flags.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.export import genuine_motion_certified
from app.core.nova.creative_studio.walking_presenter import validate_presenter_mp4

DURATION_BANDS = {
    15: (13.0, 17.0),
    30: (28.0, 32.0),
    60: (58.0, 62.0),
}
MAX_VIDEO_BYTES = 80 * 1024 * 1024
_CUE = re.compile(
    r"(?P<start>\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(?P<end>\d{2}:\d{2}:\d{2}[,.]\d{3})"
)


def _stamp_seconds(value: str) -> float:
    cleaned = value.replace(",", ".")
    hours, minutes, seconds = cleaned.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def caption_timing_ok(caption_text: str, *, duration_seconds: float) -> bool:
    """Require timed caption cues with non-empty text inside the media duration."""
    text = str(caption_text or "")
    if not text.strip():
        return False
    matches = list(_CUE.finditer(text))
    if not matches:
        return False
    for index, match in enumerate(matches):
        start = _stamp_seconds(match.group("start"))
        end = _stamp_seconds(match.group("end"))
        if end <= start:
            return False
        if start < 0 or end > float(duration_seconds) + 0.75:
            return False
        following = text[match.end() : matches[index + 1].start() if index + 1 < len(matches) else len(text)]
        payload = " ".join(
            line.strip()
            for line in following.splitlines()
            if line.strip() and not line.strip().isdigit()
        )
        if not payload:
            return False
    return True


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
    if path.is_file() and path.stat().st_size > MAX_VIDEO_BYTES:
        raise ValueError("Export exceeds the offline validation size limit.")
    probe = validate_presenter_mp4(path, min_seconds=limits[0], max_seconds=limits[1])
    captions = Path(caption_path) if caption_path else path.with_suffix(".srt")
    caption_text = captions.read_text(encoding="utf-8") if captions.is_file() else ""
    caption_ok = caption_timing_ok(caption_text, duration_seconds=float(probe.get("duration_seconds") or 0.0))
    persisted = metadata or {}
    certified = genuine_motion_certified(persisted)
    checks = {
        **(probe.get("checks") or {}),
        "captions_timed": caption_ok,
        "duration_band": band,
    }
    technical_ok = bool(probe.get("ok")) and caption_ok and checks.get("has_audio") is True
    return {
        "ok": technical_ok,
        "technical_validation": technical_ok,
        "commercial_approval": False,
        "commercial_complete": False,
        "publish_ready": False,
        "duration_seconds": probe.get("duration_seconds"),
        "duration_band": band,
        "checks": checks,
        "playable_mp4": bool(probe.get("ok")),
        "audio_present": bool((probe.get("checks") or {}).get("has_audio")),
        "captions_present": caption_ok,
        "preview_only": not certified,
        "still_preview": not certified,
        "genuine_motion": certified,
        "genuine_motion_certified": certified,
        "paid_provider_charges": False,
        "probe": probe,
    }

