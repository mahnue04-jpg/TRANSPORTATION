"""Public viewer commercial links for explicitly approved media.

Separate from owner-preview HMAC tokens. Viewers do not sign in. Only assets
the owner marks as public-viewer-approved are reachable. No auto-publish to
social platforms and no unauthorized checkout.
"""

from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

_STORE_LOCK = threading.Lock()


def _persist_path() -> Path:
    configured = str(os.getenv("NOVA_CREATIVE_PUBLIC_VIEWER_PATH") or "").strip()
    if configured:
        return Path(configured)
    if Path("/data/onboarding_docs").is_dir():
        return Path("/data/onboarding_docs/nova_creative_public_viewers.json")
    return Path(tempfile.gettempdir()) / "nova_creative_public_viewers.json"


def _read_store(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"slugs": {}}
    except (OSError, ValueError):
        return {"slugs": {}}
    if isinstance(data, dict) and isinstance(data.get("slugs"), dict):
        return data
    return {"slugs": {}}


def _write_store(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with _STORE_LOCK:
        with lock_path.open("a+", encoding="utf-8") as lock_file:
            if fcntl is not None:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                serialized = json.dumps(payload, indent=2, sort_keys=True)
                tmp_path: str | None = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="w",
                        encoding="utf-8",
                        dir=path.parent,
                        prefix=f".{path.name}.",
                        suffix=".tmp",
                        delete=False,
                    ) as tmp_file:
                        tmp_path = tmp_file.name
                        tmp_file.write(serialized)
                        tmp_file.flush()
                        os.fsync(tmp_file.fileno())
                    os.replace(tmp_path, path)
                    tmp_path = None
                finally:
                    if tmp_path is not None:
                        try:
                            os.unlink(tmp_path)
                        except OSError:
                            pass
            finally:
                if fcntl is not None:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def new_public_slug() -> str:
    return "pub_" + secrets.token_urlsafe(18).replace("-", "").replace("_", "")[:24]


def register_public_viewer(
    *,
    owner_id: str,
    project_id: str,
    asset_id: str,
    slug: str | None = None,
) -> dict[str, Any]:
    path = _persist_path()
    store = _read_store(path)
    slugs = dict(store.get("slugs") or {})
    # Disable any prior slug for the same asset.
    for key, row in list(slugs.items()):
        if (
            isinstance(row, dict)
            and str(row.get("owner_id")) == str(owner_id)
            and str(row.get("project_id")) == str(project_id)
            and str(row.get("asset_id")) == str(asset_id)
        ):
            row = dict(row)
            row["enabled"] = False
            row["revoked_at"] = datetime.now(timezone.utc).isoformat()
            slugs[key] = row
    public_slug = str(slug or "").strip() or new_public_slug()
    record = {
        "slug": public_slug,
        "owner_id": str(owner_id),
        "project_id": str(project_id),
        "asset_id": str(asset_id),
        "enabled": True,
        "approved_at": datetime.now(timezone.utc).isoformat(),
        "purpose": "nova_creative_public_viewer",
        "owner_preview_token": None,
        "publish": False,
        "external_publishing": False,
        "unauthorized_checkout": False,
    }
    slugs[public_slug] = record
    store["slugs"] = slugs
    store["updated_at"] = record["approved_at"]
    _write_store(path, store)
    return record


def revoke_public_viewer(*, slug: str) -> dict[str, Any] | None:
    path = _persist_path()
    store = _read_store(path)
    slugs = dict(store.get("slugs") or {})
    row = slugs.get(str(slug))
    if not isinstance(row, dict):
        return None
    row = dict(row)
    row["enabled"] = False
    row["revoked_at"] = datetime.now(timezone.utc).isoformat()
    slugs[str(slug)] = row
    store["slugs"] = slugs
    _write_store(path, store)
    return row


def resolve_public_viewer(slug: str) -> dict[str, Any] | None:
    store = _read_store(_persist_path())
    row = (store.get("slugs") or {}).get(str(slug or "").strip())
    if not isinstance(row, dict):
        return None
    if row.get("enabled") is not True:
        return None
    if row.get("purpose") != "nova_creative_public_viewer":
        return None
    return row


def public_player_urls(slug: str) -> dict[str, str]:
    safe = str(slug)
    return {
        "viewer_page": f"/static/nova-creative/public-commercial.html?slug={safe}",
        "config_url": f"/api/nova/creative/public/commercial/{safe}",
        "media_url": f"/api/nova/creative/public/commercial/{safe}/media",
        "conversion_url": f"/api/nova/creative/public/commercial/{safe}/conversion-event",
    }
