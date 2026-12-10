"""Service-to-service auth for Nova Growth → AMICOR enterprise dashboard.

Uses a shared secret already managed via env / App Secrets (no new infrastructure).
Header: X-Amicor-Nova-Growth-Service-Token
Env:    NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN (or NOVA_ENTERPRISE_SERVICE_TOKEN)
"""
from __future__ import annotations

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


def expected_nova_growth_service_token() -> str:
    for name in SERVICE_ENV_NAMES:
        value = (os.getenv(name) or "").strip()
        if value:
            return value
    return ""


def _extract_provided_token(request: Request) -> str:
    header = (request.headers.get(SERVICE_HEADER) or "").strip()
    if header:
        return header
    auth = (request.headers.get("Authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        # JWTs contain two dots; opaque service tokens do not.
        if token.count(".") >= 2:
            return ""
        return token
    return ""


def _resolve_service_org_id(db: Session | None) -> str | None:
    configured = (
        os.getenv("NOVA_GROWTH_ENTERPRISE_ORG_ID")
        or os.getenv("DEFAULT_ORGANIZATION_ID")
        or ""
    ).strip()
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
                detail="Growth enterprise service auth is not configured",
            )
        return None
    if not provided:
        return None
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid growth enterprise service token")

    org_id = _resolve_service_org_id(db)
    if not org_id:
        raise HTTPException(
            status_code=503,
            detail="Growth enterprise service org scope is not configured",
        )
    return UserContext(
        user_id="svc:nova-growth-pilot",
        email="nova-growth-service@amicor.local",
        role=ROLE_ANALYTICS_READONLY,
        organization_name="Amicor Health",
        organization_id=org_id,
    )


def service_auth_metadata() -> dict[str, Any]:
    return {
        "header": SERVICE_HEADER,
        "env": SERVICE_ENV_NAMES[0],
        "configured": bool(expected_nova_growth_service_token()),
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
    }
