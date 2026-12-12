"""Service-to-service auth for Nova Growth → AMICOR enterprise dashboard.

Uses a shared secret already managed via env / App Secrets (no new infrastructure).
Header: X-Amicor-Nova-Growth-Service-Token
Env:    NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN (or NOVA_ENTERPRISE_SERVICE_TOKEN)

Tokens are normalized (trim, strip wrapping quotes/BOM) on both expected and
provided values so Render/App Secret formatting quirks do not cause false rejects.
Secret values are never logged or returned.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.auth import ROLE_ANALYTICS_READONLY, UserContext

SERVICE_HEADER = "X-Amicor-Nova-Growth-Service-Token"
SERVICE_ENV_NAMES = (
    "NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN",
    "NOVA_ENTERPRISE_SERVICE_TOKEN",
)


def normalize_service_token(raw: str | None) -> str:
    """Normalize opaque service tokens without exposing their values."""
    value = str(raw or "")
    # Strip UTF-8 BOM and surrounding whitespace / wrapping quotes.
    value = value.lstrip("\ufeff").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1].strip()
    # Reject control characters that break HTTP headers / hmac.
    if any(ord(ch) < 32 for ch in value):
        return ""
    return value


def expected_nova_growth_service_token() -> str:
    for name in SERVICE_ENV_NAMES:
        value = normalize_service_token(os.getenv(name))
        if value:
            return value
    return ""


def _extract_provided_token(request: Request) -> str:
    header = normalize_service_token(request.headers.get(SERVICE_HEADER))
    if header:
        return header
    auth = (request.headers.get("Authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        token = normalize_service_token(auth[7:])
        # JWTs contain two dots; opaque service tokens do not.
        if token.count(".") >= 2:
            return ""
        return token
    return ""


def token_fingerprint(token: str) -> str:
    """Non-reversible short fingerprint for mismatch diagnostics (never the secret)."""
    if not token:
        return ""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def _resolve_service_org_id(db: Session | None) -> str | None:
    configured = normalize_service_token(
        os.getenv("NOVA_GROWTH_ENTERPRISE_ORG_ID") or os.getenv("DEFAULT_ORGANIZATION_ID")
    )
    if configured:
        return configured
    if db is None:
        return None
    try:
        from app.db.models import Organization  # type: ignore

        row = db.query(Organization).order_by(Organization.created_at.asc()).first()  # type: ignore
        if row is not None and getattr(row, "id", None):
            return str(row.id)
    except Exception:
        return None
    return None


def try_nova_growth_service_user(
    request: Request,
    db: Session | None = None,
) -> UserContext | None:
    """Return a read-only service UserContext when the shared S2S token matches.

    Returns None when no service token is configured or provided (caller should
    fall back to normal JWT auth). Raises 401 when a token is provided but wrong.
    """
    expected = expected_nova_growth_service_token()
    provided = _extract_provided_token(request)
    if not expected:
        if provided:
            raise HTTPException(
                status_code=401,
                detail={
                    "message": "Growth enterprise service auth is not configured",
                    "code": "service_token_not_configured",
                    "owner_action_required": (
                        "Set matching NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN on "
                        "amicor-health-isf-py and the Growth pilot App Secrets"
                    ),
                },
            )
        return None
    if not provided:
        return None
    if len(provided) != len(expected) or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=401,
            detail={
                "message": "Invalid growth enterprise service token",
                "code": "service_token_mismatch",
                "provided_len": len(provided),
                "expected_len": len(expected),
                "fingerprint_match": token_fingerprint(provided) == token_fingerprint(expected),
                "owner_action_required": (
                    "Sync NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN so Cursor App Secrets "
                    "and Render amicor-health-isf-py use the identical value "
                    "(no wrapping quotes)"
                ),
            },
        )

    org_id = _resolve_service_org_id(db)
    if not org_id:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Growth enterprise service org scope is not configured",
                "code": "service_org_unconfigured",
                "owner_action_required": "Set NOVA_GROWTH_ENTERPRISE_ORG_ID on Health ISF",
            },
        )
    return UserContext(
        user_id="svc:nova-growth-pilot",
        email="nova-growth-service@amicor.local",
        role=ROLE_ANALYTICS_READONLY,
        organization_name="Amicor Health",
        organization_id=org_id,
    )


def require_nova_growth_service_user(
    request: Request,
    db: Session | None = None,
) -> UserContext:
    """Require a valid Growth S2S token (no JWT fallback)."""
    user = try_nova_growth_service_user(request, db)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail={
                "message": "Growth enterprise service token required",
                "code": "service_token_required",
                "header": SERVICE_HEADER,
            },
        )
    return user


def service_auth_metadata() -> dict[str, Any]:
    expected = expected_nova_growth_service_token()
    return {
        "header": SERVICE_HEADER,
        "env": SERVICE_ENV_NAMES[0],
        "configured": bool(expected),
        "expected_len": len(expected) if expected else 0,
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
    }
