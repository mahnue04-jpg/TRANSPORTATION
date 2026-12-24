"""Commercial presenter clearance. Crystal footage stays unused until rights are established."""

from __future__ import annotations

import json
import os
from pathlib import Path

STYLE_ENV = {
    "realistic_human": "AMICOR_REALISTIC_PRESENTER_DIR",
    "professional_3d": "AMICOR_3D_PRESENTER_DIR",
    "children_cartoon": "AMICOR_CHILDREN_PRESENTER_DIR",
}

STYLE_BLOCKER = {
    "realistic_human": "Realistic human presenter is not commercially cleared",
    "professional_3d": "Professional 3D presenter is not commercially cleared",
    "children_cartoon": "Children's cartoon presenter is not commercially cleared",
}


def presenter_record(style: str) -> dict | None:
    env_name = STYLE_ENV.get(style)
    if not env_name:
        return None
    root = os.environ.get(env_name, "").strip()
    if not root:
        return None
    path = Path(root) / "presenter.json"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def presenter_media_path(style: str) -> Path | None:
    env_name = STYLE_ENV.get(style)
    if not env_name:
        return None
    root_text = os.environ.get(env_name, "").strip()
    if not root_text:
        return None
    root = Path(root_text)
    for name in ("presenter.mp4", "presenter.png"):
        path = root / name
        if path.is_file():
            return path
    return None


def cleared_presenter_blockers(style: str) -> list[str]:
    if style in {"internal_avery", "internal_jordan"}:
        return []
    blocker = STYLE_BLOCKER.get(style, "Presenter is not commercially cleared")
    record = presenter_record(style)
    if record is None:
        return [blocker]
    rights = str(record.get("rights") or "").strip().lower()
    approved = record.get("owner_approval") is True
    source = str(record.get("source") or "").strip()
    if rights != "commercial-cleared" or not approved or not source:
        return [blocker]
    if presenter_media_path(style) is None:
        return [blocker]
    return []


def crystal_footage_blockers() -> list[str]:
    return [
        "Crystal footage commercial rights are not established",
        "Open Wav2Lip is not a commercial lip-sync license",
    ]
