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
        # Local/dev fallback stays outside the public static tree.
        here = Path(__file__).resolve()
        root = here.parents[4] / "data" / "nova-creative-media"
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


def legacy_public_media_root() -> Path:
    here = Path(__file__).resolve()
    return here.parents[4] / "static" / "generated" / "nova-creative"


def relocate_legacy_public_media() -> dict[str, int]:
    """Move leftover public generated files into the private media root."""
    import shutil

    if str(os.getenv("NOVA_CREATIVE_MEDIA_DIR") or "").strip():
        return {"moved": 0, "skipped": 0}
    source = legacy_public_media_root()
    dest = resolve_creative_media_root()
    moved = 0
    skipped = 0
    if not source.is_dir() or source.resolve() == dest.resolve():
        return {"moved": 0, "skipped": 0}
    dest.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        if not item.is_file() or item.name.startswith("."):
            skipped += 1
            continue
        target = dest / item.name
        if target.exists():
            skipped += 1
            continue
        shutil.move(str(item), str(target))
        moved += 1
    return {"moved": moved, "skipped": skipped}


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
        "public_serving": False,
        "auth_download_preferred": True,
        "infra": "existing_render_disk_/data/onboarding_docs",
        "note": (
            "Uses the existing Render persistent disk under /data/onboarding_docs "
            "(same mount as Growth ops reports). No new infrastructure."
            if durable
            else "Durable disk not detected; using local/dev media root."
        ),
    }
