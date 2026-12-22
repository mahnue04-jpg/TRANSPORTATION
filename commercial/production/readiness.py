"""Readiness for the local production engine. Crystal Wav2Lip gates stay separate."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from commercial.production.assets import verify_product_assets
from commercial.production.narration import narration_blockers
from commercial.production.presenter_rights import cleared_presenter_blockers
from commercial.production.styles import DEFAULT_STYLE
from commercial.production.tools import ensure_tool_path


def production_blockers() -> list[str]:
    ensure_tool_path()
    blockers: list[str] = []
    for item in narration_blockers("female") + narration_blockers("male"):
        if item not in blockers:
            blockers.append(item)
    blockers.extend(verify_product_assets())
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        blockers.append("ffmpeg and ffprobe are required")
    # Customer commercials default to a realistic human presenter.
    # Avery remains an internal preview and is not a public-release presenter.
    blockers.extend(cleared_presenter_blockers(DEFAULT_STYLE))
    if _output_free_bytes() < 1_000_000_000:
        blockers.append("Production output volume has less than 1 GB free disk")
    return blockers


def _output_free_bytes() -> int:
    candidates = [Path.cwd()]
    for key in ("STUDIO_JOBS_ROOT", "NOVA_CREATIVE_JOBS_ROOT"):
        value = os.environ.get(key, "").strip()
        if value:
            candidates.append(Path(value))
    free_values = []
    for candidate in candidates:
        probe = candidate if candidate.exists() else candidate.parent
        try:
            free_values.append(shutil.disk_usage(probe).free)
        except OSError:
            continue
    return min(free_values) if free_values else 0


def production_ready() -> bool:
    return not production_blockers()
