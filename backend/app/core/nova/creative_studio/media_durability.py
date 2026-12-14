"""Durable Creative Studio media root — reuses Render `/data/onboarding_docs` disk."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def resolve_creative_media_root() -> Path:
    configured = str(os.getenv("NOVA_CREATIVE_MEDIA_DIR") or "").strip()
    if configured:
        root = Path(configured)
    elif Path("/data/onboarding_docs").is_dir():
        root = Path("/data/onboarding_docs/nova_creative_media")
    else:
        # Local/dev fallback only — production Render mounts /data/onboarding_docs.
        here = Path(__file__).resolve()
        root = here.parents[3] / "static" / "generated" / "nova-creative"
    root.mkdir(parents=True, exist_ok=True)
    return root


def media_is_durable(root: Path | None = None) -> bool:
    target = root or resolve_creative_media_root()
    configured = str(os.getenv("NOVA_CREATIVE_MEDIA_DIR") or "").strip()
    if configured:
        return True
    try:
        return target.resolve().as_posix().startswith("/data/")
    except Exception:
        return False


def ensure_durable_marker(root: Path | None = None) -> Path:
    """Touch a small marker so ops can confirm the disk path is writable."""
    target = root or resolve_creative_media_root()
    marker = target / ".nova_creative_media_durable"
    if not marker.is_file():
        marker.write_text("ok\n", encoding="utf-8")
    return marker


def media_storage_status() -> dict[str, Any]:
    root = resolve_creative_media_root()
    durable = media_is_durable(root)
    writable = False
    try:
        ensure_durable_marker(root)
        writable = True
    except OSError:
        writable = False
    return {
        "media_root": str(root),
        "durable": durable,
        "writable": writable,
        "public_prefix": str(os.getenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX") or "/media/nova-creative").rstrip(
            "/"
        ),
        "auth_download_preferred": True,
        "infra": "existing_render_disk_/data/onboarding_docs",
        "note": (
            "Uses the existing Render persistent disk under /data/onboarding_docs "
            "(same mount as Growth ops reports). No new infrastructure."
            if durable
            else "Durable disk not detected; using local/dev media root."
        ),
    }
