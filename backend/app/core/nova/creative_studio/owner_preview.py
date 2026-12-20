"""Secure owner-preview links for Creative Studio assets (no new infra).

Tokens are HMAC-signed with the existing JWT/SECRET_KEY and expire.
They grant read-only access to one asset file without opening public StaticFiles.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
_EPHEMERAL_SIGNING_KEY: bytes | None = None


def _signing_key() -> bytes:
    global _EPHEMERAL_SIGNING_KEY
    raw = (
        str(os.getenv("JWT_SECRET") or "").strip()
        or str(os.getenv("SECRET_KEY") or "").strip()
    )
    if raw:
        return raw.encode("utf-8")
    if _EPHEMERAL_SIGNING_KEY is None:
        _EPHEMERAL_SIGNING_KEY = secrets.token_bytes(32)
        logger.warning(
            "JWT_SECRET/SECRET_KEY not set — using ephemeral owner-preview signing key."
        )
    return _EPHEMERAL_SIGNING_KEY


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def mint_owner_preview_token(
    *,
    owner_id: str,
    project_id: str,
    asset_id: str,
    filename: str,
    ttl_seconds: int = 3600,
) -> dict[str, Any]:
    ttl = max(300, min(int(ttl_seconds or 3600), 86400))
    now = int(time.time())
    payload = {
        "v": 1,
        "owner_id": str(owner_id),
        "project_id": str(project_id),
        "asset_id": str(asset_id),
        "filename": str(filename or "preview.mp4"),
        "iat": now,
        "exp": now + ttl,
        "purpose": "nova_creative_owner_preview",
        "publish": False,
    }
    body = _b64url(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _b64url(hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest())
    token = f"{body}.{sig}"
    return {
        "token": token,
        "expires_at": payload["exp"],
        "ttl_seconds": ttl,
        "preview_path": f"/api/nova/creative/owner-preview/{token}",
        "publish_ready": False,
        "owner_review_required": True,
    }


def verify_owner_preview_token(token: str) -> dict[str, Any]:
    raw = str(token or "").strip()
    if not raw or "." not in raw:
        raise ValueError("INVALID_PREVIEW_TOKEN")
    body, sig = raw.rsplit(".", 1)
    expected = _b64url(hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(expected, sig):
        raise ValueError("INVALID_PREVIEW_TOKEN")
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception as exc:
        raise ValueError("INVALID_PREVIEW_TOKEN") from exc
    if payload.get("purpose") != "nova_creative_owner_preview":
        raise ValueError("INVALID_PREVIEW_TOKEN")
    if payload.get("publish") is not False:
        raise ValueError("INVALID_PREVIEW_TOKEN")
    if int(payload.get("exp") or 0) < int(time.time()):
        raise ValueError("PREVIEW_TOKEN_EXPIRED")
    return payload


def mint_owner_review_token(*, checksum: str, filename: str, ttl_seconds: int = 3600) -> dict[str, Any]:
    ttl = max(300, min(int(ttl_seconds or 3600), 86400))
    now = int(time.time())
    payload = {
        "v": 1,
        "checksum": str(checksum),
        "filename": str(filename or "review.mp4"),
        "iat": now,
        "exp": now + ttl,
        "purpose": "nova_creative_owner_review",
        "publish": False,
    }
    body = _b64url(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _b64url(hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest())
    token = f"{body}.{sig}"
    return {
        "token": token,
        "expires_at": payload["exp"],
        "ttl_seconds": ttl,
        "preview_path": f"/api/nova/creative/owner-review/{token}",
        "publish_ready": False,
        "owner_review_required": True,
    }


def verify_owner_review_token(token: str) -> dict[str, Any]:
    raw = str(token or "").strip()
    if not raw or "." not in raw:
        raise ValueError("INVALID_PREVIEW_TOKEN")
    body, sig = raw.rsplit(".", 1)
    expected = _b64url(hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(expected, sig):
        raise ValueError("INVALID_PREVIEW_TOKEN")
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception as exc:
        raise ValueError("INVALID_PREVIEW_TOKEN") from exc
    if payload.get("purpose") != "nova_creative_owner_review":
        raise ValueError("INVALID_PREVIEW_TOKEN")
    if payload.get("publish") is not False:
        raise ValueError("INVALID_PREVIEW_TOKEN")
    if int(payload.get("exp") or 0) < int(time.time()):
        raise ValueError("PREVIEW_TOKEN_EXPIRED")
    return payload


def preview_token_store_path(media_root: Path) -> Path:
    path = media_root / "owner_previews"
    path.mkdir(parents=True, exist_ok=True)
    return path
