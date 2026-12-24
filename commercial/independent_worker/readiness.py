"""Fail-closed commercial readiness. Synthetic fixture jobs stay separate."""

from __future__ import annotations

import os
from pathlib import Path


def commercial_blockers() -> list[str]:
    blockers: list[str] = []
    if os.environ.get("CRYSTAL_WAV2LIP_COMMERCIAL_CLEARED", "").strip() != "1":
        blockers.append("Wav2Lip is not cleared for commercial use")
    if os.environ.get("CRYSTAL_NARRATION_COMMERCIAL_CLEARED", "").strip() != "1":
        blockers.append("Narration commercial rights are not cleared")
    if os.environ.get("CRYSTAL_LIPSYNC_COMMERCIAL_CLEARED", "").strip() != "1":
        blockers.append("Lip-sync commercial rights are not cleared")
    personal = Path(os.environ.get("CRYSTAL_PERSONAL_SCREEN", ""))
    business = Path(os.environ.get("CRYSTAL_BUSINESS_SCREEN", ""))
    if not personal.is_file() or not business.is_file():
        blockers.append("Distinct Personal and Business screens are not configured")
    elif personal.read_bytes() == business.read_bytes():
        blockers.append("Personal and Business screens are not distinct")
    if os.environ.get("CRYSTAL_WORKER_READY", "").strip() != "1":
        blockers.append("Rendering worker is not marked ready")
    return blockers


def commercial_ready() -> bool:
    return not commercial_blockers()


def studio_blockers(payload: dict | None = None) -> list[str]:
    """General job readiness. Crystal demo flags are not consulted."""
    from commercial.production.studio_job import studio_job_blockers

    if not payload:
        return ["studio production job payload is required"]
    return studio_job_blockers(payload)
