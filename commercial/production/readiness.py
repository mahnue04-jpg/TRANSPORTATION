"""Readiness for the local production engine. Crystal Wav2Lip gates stay separate."""

from __future__ import annotations

import os
import shutil

from commercial.production.assets import verify_product_assets
from commercial.production.narration import narration_blockers


def production_blockers() -> list[str]:
    blockers: list[str] = []
    for item in narration_blockers("female") + narration_blockers("male"):
        if item not in blockers:
            blockers.append(item)
    blockers.extend(verify_product_assets())
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        blockers.append("ffmpeg and ffprobe are required")
    if os.environ.get("AMICOR_ORIGINAL_PRESENTER_APPROVED", "").strip() != "1":
        blockers.append("Original presenter Avery is waiting for owner approval")
    if os.environ.get("AMICOR_PRODUCTION_WORKER_VERIFIED", "").strip() != "1":
        blockers.append("Production worker capacity is not verified")
    return blockers


def production_ready() -> bool:
    return not production_blockers()
