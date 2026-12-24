"""Capability checks for general Creative Studio production.

Still images, uncleared lip sync, and missing motion stay closed for customer
production. Test fixtures may render a preview that is not a public release.
Crystal footage and Wav2Lip are not used by this path.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

MOTION_SUFFIXES = {".mp4", ".webm", ".mov"}
STILL_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def plan_scenes(lines: list[str], duration_seconds: float) -> list[dict[str, Any]]:
    if not lines:
        return []
    slot = float(duration_seconds) / len(lines)
    scenes = []
    for index, text in enumerate(lines):
        scenes.append(
            {
                "index": index + 1,
                "text": text,
                "start": round(index * slot, 3),
                "end": round((index + 1) * slot, 3),
                "gesture": "present" if index % 2 == 0 else "point",
            }
        )
    return scenes


def presenter_kind(record: dict[str, Any]) -> str:
    suffix = Path(str(record.get("path") or record.get("media") or "")).suffix.lower()
    if suffix in MOTION_SUFFIXES:
        return "motion_video"
    if suffix in STILL_SUFFIXES:
        return "still"
    return "unsupported"


def capability_report(spec: dict[str, Any]) -> dict[str, Any]:
    presenter = spec["records"]["presenter"]
    kind = presenter_kind(presenter)
    fixture = bool(spec.get("test_fixture"))
    motion_ready = kind == "motion_video" and (fixture or presenter.get("motion_capable") is True)
    lip_sync_ready = False
    blockers: list[str] = []
    if not fixture:
        if kind == "still":
            blockers.append("still presenter cannot provide realistic motion or lip sync")
        elif kind != "motion_video":
            blockers.append("presenter media is not a supported motion video or still image")
        elif presenter.get("motion_capable") is not True:
            blockers.append("presenter motion is not cleared")
        if presenter.get("lip_sync_capable") is not True:
            blockers.append("lip sync is not cleared for this presenter")
        else:
            blockers.append("cleared lip-sync renderer is not installed")
        blockers.append("Wav2Lip is not cleared for commercial lip sync")
    return {
        "presenter_kind": kind,
        "motion_ready": motion_ready,
        "lip_sync_ready": lip_sync_ready,
        "preview_only": fixture or bool(blockers),
        "blockers": blockers,
        "scenes": plan_scenes(list(spec.get("lines") or []), float(spec.get("duration_seconds") or 0)),
    }
