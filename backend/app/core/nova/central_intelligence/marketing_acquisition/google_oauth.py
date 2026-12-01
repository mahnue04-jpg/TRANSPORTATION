"""Secure org-bound Google OAuth for Central Intelligence (read-only).

Provides authorize start, CSRF/PKCE-protected callback completion, status,
refresh persistence, and revocation. Never echoes access or refresh tokens.
Does not request Maps, Gmail send, or Calendar write scopes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import requests
from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.marketing_acquisition.adapters.google import (
    _SCOPES_BY_CONNECTOR,
)

_TIMEOUT = 20
_SERVICE = "ci_google"
_PROVIDER = "google"
_PENDING_SERVICE = "ci_google_oauth_pending"

# Minimum read-only scopes for the five owner-configured Data Access connectors.
CI_READONLY_CONNECTORS = ("gmail", "drive", "calendar", "ga4", "search_console")

_CONNECTOR_SCOPE_MAP = {
    "gmail": _SCOPES_BY_CONNECTOR["gmail"],
    "drive": _SCOPES_BY_CONNECTOR["drive"],
    "calendar": _SCOPES_BY_CONNECTOR["calendar"],
    "ga4": _SCOPES_BY_CONNECTOR["ga4"],
    "search_console": _SCOPES_BY_CONNECTOR["search_console"],
}

_ALWAYS_INCLUDE = (
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
)


def exact_authorized_redirect_uri() -> str:
    """Canonical redirect URI that must be registered in Google Cloud."""
    explicit = (
        str(os.getenv("GOOGLE_CI_REDIRECT_URI") or "").strip()
        or str(os.getenv("GOOGLE_OAUTH_REDIRECT_URI") or "").strip()
    )
    if explicit:
        return explicit.rstrip("/")
    host = (
        str(os.getenv("RENDER_EXTERNAL_URL") or "").strip()
        or str(os.getenv("AMICOR_PUBLIC_URL") or "").strip()
        or "https://nova-growth-validation-490.onrender.com"
    ).rstrip("/")
    return f"{host}/api/ecosystem/oauth/callback"


def oauth_app_credentials_present() -> dict[str, bool]:
    return {
        "GOOGLE_CLIENT_ID": bool(str(os.getenv("GOOGLE_CLIENT_ID") or "").strip()),
        "GOOGLE_CLIENT_SECRET": bool(str(os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()),
        "NOVA_CI_GOOGLE_BOUND_ORG_ID": bool(str(os.getenv("NOVA_CI_GOOGLE_BOUND_ORG_ID") or "").strip()),
    }


def google_publishing_mode() -> dict[str, Any]:
    """Distinguish Google Cloud Testing mode from permanent autonomous operation."""
    mode = str(os.getenv("NOVA_CI_GOOGLE_OAUTH_PUBLISHING_STATUS") or "testing").strip().lower()
    if mode not in {"testing", "production", "verified", "in_production"}:
        mode = "testing"
    testing = mode == "testing"
    return {
        "publishing_status": "testing" if testing else "production",
        "testing_mode": testing,
        "permanent_autonomous_operation": not testing,
        "refresh_token_lifetime": (
            "Approximately 7 days while the OAuth client remains in Google Cloud Testing mode "
            "and the authorizing Google account is a test user."
            if testing
            else "Long-lived refresh tokens for verified Production OAuth clients (subject to Google revocation and unused-token policies)."
        ),
        "owner_verification_required": [
            "Confirm the OAuth consent screen Publishing status in Google Cloud Console.",
            "While Testing: re-authorize before the ~7-day refresh-token expiry, or add/verify test users.",
            "For permanent autonomous two-hour sync: move the consent screen to Production and complete Google verification if required for sensitive scopes.",
            "Sensitive/restricted scopes (Gmail, Drive, etc.) may require Google app verification before broad production use.",
            "Set NOVA_CI_GOOGLE_OAUTH_PUBLISHING_STATUS=production only after Google shows In production / verified.",
        ],
        "autonomous_sync_ready_when": [
            "Owner completed Connect Google with offline access (refresh_token stored org-bound).",
            "GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET present on the Growth/CI service.",
            "NOVA_CI_GOOGLE_BOUND_ORG_ID matches the executive organization (for env-token fallbacks).",
            "Publishing status is Production (or Testing with active unexpired refresh token and listed test user).",
            "Optional property IDs set: GOOGLE_DRIVE_FOLDER_ID, GA4_PROPERTY_ID, GSC_SITE_URL.",
            "Optional authorized business inbox: NOVA_GROWTH_AUTHORIZED_EMAIL.",
        ],
    }


def scopes_for_connectors(connectors: list[str] | None = None) -> list[str]:
    chosen = [c for c in (connectors or list(CI_READONLY_CONNECTORS)) if c in _CONNECTOR_SCOPE_MAP]
    if not chosen:
        chosen = list(CI_READONLY_CONNECTORS)
    allowed = set(_ALWAYS_INCLUDE)
    for name in chosen:
        allowed.update(_CONNECTOR_SCOPE_MAP[name])
    # Explicit allow-list only — never gmail.send, calendar.events, full drive, or maps.
    return [s for s in _ALWAYS_INCLUDE if s in allowed] + [
        s for s in sorted(allowed) if s not in _ALWAYS_INCLUDE
    ]

def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    pad = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + pad)


def _signing_secret() -> bytes:
    secret = (
        str(os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
        or str(os.getenv("NOVA_CI_OAUTH_STATE_SECRET") or "").strip()
        or "nova-ci-oauth-dev-only"
    )
    return secret.encode("utf-8")


def _sign_state(payload: dict[str, Any]) -> str:
    body = _b64url(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _b64url(hmac.new(_signing_secret(), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def _verify_state(state: str) -> dict[str, Any] | None:
    try:
        body, sig = state.split(".", 1)
    except ValueError:
        return None
    expected = _b64url(hmac.new(_signing_secret(), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(expected, sig):
        return None
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)):
        return None
    if datetime.now(timezone.utc).timestamp() > float(exp):
        return None
    return payload


def _pkce_pair() -> tuple[str, str]:
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def _meta(account: Any) -> dict[str, Any]:
    raw = getattr(account, "meta_json", None)
    if not raw:
        return {}
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _find_ci_account(db: Session, *, organization_id: str, user_id: str | None = None) -> Any | None:
    from app.db.models import IntegrationAccount

    try:
        q = (
            db.query(IntegrationAccount)
            .filter(
                IntegrationAccount.service == _SERVICE,
                IntegrationAccount.provider == _PROVIDER,
            )
            .order_by(IntegrationAccount.updated_at.desc())
        )
        rows = q.limit(40).all()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return None
    preferred = None
    for row in rows:
        meta = _meta(row)
        if str(meta.get("organization_id") or "") != str(organization_id):
            continue
        if user_id and str(row.user_id) == str(user_id):
            return row
        if preferred is None:
            preferred = row
    return preferred


def _upsert_account(
    db: Session,
    *,
    user_id: str,
    service: str,
    provider: str,
    account_email: str | None,
    access_token: str | None,
    refresh_token: str | None,
    token_expires_at: datetime | None,
    scopes: str | None,
    meta: dict[str, Any],
) -> Any:
    from app.db.models import IntegrationAccount

    record = (
        db.query(IntegrationAccount)
        .filter(
            IntegrationAccount.user_id == user_id,
            IntegrationAccount.service == service,
            IntegrationAccount.provider == provider,
        )
        .first()
    )
    if not record:
        record = IntegrationAccount(
            id=str(uuid.uuid4()),
            user_id=user_id,
            service=service,
            provider=provider,
        )
        db.add(record)
    if account_email is not None:
        record.account_email = account_email
    if access_token is not None:
        record.access_token = access_token
    if refresh_token is not None:
        record.refresh_token = refresh_token
    if token_expires_at is not None:
        record.token_expires_at = token_expires_at
    if scopes is not None:
        record.scopes = scopes
    existing = _meta(record)
    existing.update(meta)
    record.meta_json = json.dumps(existing)
    record.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(record)
    return record


def start_google_oauth(
    db: Session,
    *,
    organization_id: str,
    user_id: str,
    connectors: list[str] | None = None,
) -> dict[str, Any]:
    creds = oauth_app_credentials_present()
    if not creds["GOOGLE_CLIENT_ID"] or not creds["GOOGLE_CLIENT_SECRET"]:
        return {
            "ok": False,
            "error": "missing_oauth_app_credentials",
            "credential_presence": creds,
            "required": ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"],
            "authorized_redirect_uri": exact_authorized_redirect_uri(),
            "publishing": google_publishing_mode(),
        }
    bound = str(os.getenv("NOVA_CI_GOOGLE_BOUND_ORG_ID") or "").strip()
    if bound and bound != organization_id:
        return {
            "ok": False,
            "error": "organization_not_bound",
            "detail": "NOVA_CI_GOOGLE_BOUND_ORG_ID does not match the executive organization",
            "credential_presence": creds,
            "authorized_redirect_uri": exact_authorized_redirect_uri(),
        }

    chosen = [c for c in (connectors or list(CI_READONLY_CONNECTORS)) if c in _CONNECTOR_SCOPE_MAP]
    if not chosen:
        chosen = list(CI_READONLY_CONNECTORS)
    scopes = scopes_for_connectors(chosen)
    redirect_uri = exact_authorized_redirect_uri()
    verifier, challenge = _pkce_pair()
    nonce = secrets.token_urlsafe(24)
    now = datetime.now(timezone.utc)
    payload = {
        "uid": user_id,
        "org": organization_id,
        "nonce": nonce,
        "connectors": chosen,
        "redirect_uri": redirect_uri,
        "exp": int((now + timedelta(minutes=15)).timestamp()),
        "v": 1,
    }
    state = _sign_state(payload)
    # Fresh authorization recovery: overwrite any failed/consumed pending session.
    _upsert_account(
        db,
        user_id=user_id,
        service=_PENDING_SERVICE,
        provider=_PROVIDER,
        account_email=None,
        access_token=None,
        refresh_token=None,
        token_expires_at=None,
        scopes=" ".join(scopes),
        meta={
            "organization_id": organization_id,
            "oauth_state": state,
            "oauth_nonce": nonce,
            "code_verifier": verifier,
            "redirect_uri": redirect_uri,
            "connectors": chosen,
            "pending": True,
            "created_at_utc": now.isoformat(),
            "consumed": False,
            "completed": False,
            "exchange_in_progress": False,
            "exchange_failed": False,
            "exchange_lease_until_utc": None,
            "completed_code_fp": None,
            "completed_state_fp": None,
            "claimed_code_fps": [],
            "last_exchange_error": None,
            "consumed_reason": None,
            "recovery_session": True,
            "atomic_lease": True,
        },
    )
    client_id = str(os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(scopes),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "false",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return {
        "ok": True,
        "authorization_url": f"https://accounts.google.com/o/oauth2/v2/auth?{query}",
        "authorized_redirect_uri": redirect_uri,
        "scopes": scopes,
        "connectors": chosen,
        "expires_in_seconds": 900,
        "maps_enabled": False,
        "live_email_send": False,
        "credential_presence": creds,
        "publishing": google_publishing_mode(),
        "note": "Browser will return to the server callback; tokens are stored org-bound and never shown in the UI.",
    }


def _exchange_code(*, code: str, redirect_uri: str, code_verifier: str) -> dict[str, Any]:
    client_id = str(os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    client_secret = str(os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    res = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        },
        timeout=_TIMEOUT,
    )
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code >= 400:
        return {"ok": False, "error": f"token_exchange_http_{res.status_code}", "detail": str(body.get("error") or "")[:120]}
    access = str(body.get("access_token") or "").strip()
    refresh = str(body.get("refresh_token") or "").strip() or None
    if not access:
        return {"ok": False, "error": "empty_access_token"}
    expires_in = int(body.get("expires_in") or 3600)
    return {
        "ok": True,
        "access_token": access,
        "refresh_token": refresh,
        "expires_in": expires_in,
        "scope": str(body.get("scope") or ""),
        "id_token": body.get("id_token"),
    }


def _fetch_account_email(access_token: str) -> str | None:
    try:
        res = requests.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=_TIMEOUT,
        )
        if res.status_code >= 400:
            return None
        body = res.json()
        email = str(body.get("email") or "").strip().lower()
        return email or None
    except Exception:
        return None


def _sanitize_oauth_diagnostic(payload: dict[str, Any]) -> dict[str, Any]:
    """Return owner-safe diagnostics with secrets stripped."""
    blocked = {
        "access_token",
        "refresh_token",
        "id_token",
        "code",
        "code_verifier",
        "client_secret",
        "authorization_url",
    }
    out: dict[str, Any] = {}
    allow_tokenish = {
        "refresh_token_present",
        "refresh_token_stored",
        "token_expires_at_utc",
        "expired_access_token",
        "tokens_stored",
    }
    for key, value in payload.items():
        if key in blocked:
            continue
        if "token" in key.lower() and key not in allow_tokenish:
            continue
        if isinstance(value, dict):
            out[key] = _sanitize_oauth_diagnostic(value)
        else:
            out[key] = value
    return out


def _code_fingerprint(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()[:24]


def _state_fingerprint(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()[:24]


def _lease_active(meta: dict[str, Any]) -> bool:
    if not meta.get("exchange_in_progress"):
        return False
    lease_until = meta.get("exchange_lease_until_utc")
    if not lease_until:
        return False
    try:
        lease_dt = datetime.fromisoformat(str(lease_until).replace("Z", "+00:00"))
        if lease_dt.tzinfo is None:
            lease_dt = lease_dt.replace(tzinfo=timezone.utc)
        return lease_dt > datetime.now(timezone.utc)
    except Exception:
        return False


def _idempotent_success_payload(
    db: Session,
    *,
    organization_id: str,
    user_id: str,
    connectors: list[str],
    redirect_uri: str,
) -> dict[str, Any] | None:
    """Return idempotent success only when fingerprints already matched AND credentials exist."""
    existing = _find_ci_account(db, organization_id=organization_id, user_id=user_id)
    if not existing or not existing.refresh_token:
        return None
    return _sanitize_oauth_diagnostic(
        {
            "ok": True,
            "idempotent": True,
            "organization_id": organization_id,
            "account_email_present": bool(getattr(existing, "account_email", None)),
            "connectors": connectors,
            "refresh_token_stored": True,
            "authorized_redirect_uri": redirect_uri,
            "publishing": google_publishing_mode(),
            "next_step": "POST /api/nova/central-intelligence/marketing-acquisition/sync",
            "workspace": "/nova/central-intelligence",
            "diagnostic": {
                "reason": "callback_already_completed_with_stored_credentials",
                "tokens_stored": True,
            },
        }
    )


def _claim_exchange_lease_atomic(
    db: Session,
    *,
    user_id: str,
    organization_id: str,
    state: str,
    nonce: str,
    code_fp: str,
    state_fp: str,
) -> tuple[Any | None, dict[str, Any] | None, str | None]:
    """Atomically claim the pending OAuth row for a single authorization-code exchange.

    Uses ``SELECT … FOR UPDATE`` so concurrent callbacks cannot both exchange the same code.
    Returns ``(pending, early_response, code_verifier)``.
    """
    from app.db.models import IntegrationAccount

    pending = (
        db.query(IntegrationAccount)
        .filter(
            IntegrationAccount.user_id == user_id,
            IntegrationAccount.service == _PENDING_SERVICE,
            IntegrationAccount.provider == _PROVIDER,
        )
        .order_by(IntegrationAccount.updated_at.desc())
        .with_for_update()
        .first()
    )
    if not pending:
        return None, _sanitize_oauth_diagnostic(
            {
                "ok": False,
                "error": "pending_oauth_not_found",
                "recovery": "start_fresh_connect",
                "detail": "No pending authorization found. Start Connect Google again.",
            }
        ), None

    meta = _meta(pending)
    if str(meta.get("organization_id") or "") != organization_id:
        return pending, _sanitize_oauth_diagnostic(
            {"ok": False, "error": "organization_mismatch", "recovery": "start_fresh_connect"}
        ), None

    # Strict idempotent success: BOTH fingerprints must match AND credentials must exist.
    if (
        meta.get("completed")
        and meta.get("completed_code_fp") == code_fp
        and meta.get("completed_state_fp") == state_fp
    ):
        early = _idempotent_success_payload(
            db,
            organization_id=organization_id,
            user_id=user_id,
            connectors=list(meta.get("connectors") or CI_READONLY_CONNECTORS),
            redirect_uri=str(meta.get("redirect_uri") or exact_authorized_redirect_uri()),
        )
        if early:
            return pending, early, None
        return pending, _sanitize_oauth_diagnostic(
            {
                "ok": False,
                "error": "completed_without_stored_credentials",
                "recovery": "start_fresh_connect",
                "detail": "Prior callback marked complete but org-bound refresh credentials are missing.",
                "diagnostic": {"tokens_stored": False},
            }
        ), None

    if meta.get("completed") and meta.get("consumed"):
        return pending, _sanitize_oauth_diagnostic(
            {
                "ok": False,
                "error": "state_already_used",
                "recovery": "start_fresh_connect",
                "detail": "This authorization was already completed. Use Connect Google for a new session.",
            }
        ), None

    if str(meta.get("oauth_state") or "") != state:
        return pending, _sanitize_oauth_diagnostic(
            {"ok": False, "error": "state_mismatch", "recovery": "start_fresh_connect"}
        ), None
    if str(meta.get("oauth_nonce") or "") != nonce:
        return pending, _sanitize_oauth_diagnostic(
            {"ok": False, "error": "nonce_mismatch", "recovery": "start_fresh_connect"}
        ), None

    claimed = set(meta.get("claimed_code_fps") or [])
    if _lease_active(meta):
        return pending, _sanitize_oauth_diagnostic(
            {
                "ok": False,
                "error": "exchange_in_progress",
                "recovery": "wait_then_refresh_workspace",
                "detail": "Authorization exchange is already running for this session. Concurrent code exchange is blocked.",
                "diagnostic": {
                    "same_code": meta.get("exchange_attempt_code_fp") == code_fp,
                    "atomic_lease": True,
                },
            }
        ), None

    if code_fp in claimed and not meta.get("completed"):
        return pending, _sanitize_oauth_diagnostic(
            {
                "ok": False,
                "error": "authorization_code_already_claimed",
                "recovery": "start_fresh_connect",
                "detail": "This authorization code was already claimed. Google codes are single-use; start Connect Google again.",
                "diagnostic": {"tokens_stored": False, "atomic_lease": True},
            }
        ), None

    code_verifier = str(meta.get("code_verifier") or "")
    if not code_verifier:
        return pending, _sanitize_oauth_diagnostic(
            {
                "ok": False,
                "error": "missing_pkce_verifier",
                "recovery": "start_fresh_connect",
                "detail": "PKCE verifier missing from pending authorization.",
            }
        ), None

    now = datetime.now(timezone.utc)
    claimed.add(code_fp)
    meta["claimed_code_fps"] = sorted(claimed)
    meta["exchange_in_progress"] = True
    meta["exchange_lease_until_utc"] = (now + timedelta(seconds=45)).isoformat()
    meta["exchange_attempt_code_fp"] = code_fp
    meta["last_exchange_started_utc"] = now.isoformat()
    meta["atomic_lease"] = True
    meta.pop("last_exchange_error", None)
    pending.meta_json = json.dumps(meta)
    pending.updated_at = now
    db.commit()
    return pending, None, code_verifier


def complete_google_oauth_callback(
    db: Session,
    *,
    code: str | None,
    state: str | None,
    error: str | None = None,
) -> dict[str, Any]:
    """Complete OAuth with atomic lease, single-code exchange, and fail-closed recovery.

    Root cause corrected: previously ``consumed`` was set *before* token exchange.
    A failed Google exchange (or a concurrent/prefetch callback) left the pending
    state burned, so retries returned ``state_already_used`` with no tokens stored.
    Now an atomic DB lease claims the authorization code before exchange, and
    permanent consumption happens only after successful org-bound token persistence.
    """
    if error:
        return _sanitize_oauth_diagnostic(
            {"ok": False, "error": "provider_denied", "detail": str(error)[:200], "recovery": "start_fresh_connect"}
        )
    if not code or not state:
        return _sanitize_oauth_diagnostic(
            {"ok": False, "error": "missing_code_or_state", "recovery": "start_fresh_connect"}
        )
    payload = _verify_state(state)
    if not payload:
        return _sanitize_oauth_diagnostic(
            {
                "ok": False,
                "error": "invalid_or_expired_state",
                "recovery": "start_fresh_connect",
                "detail": "State signature invalid or expired. Click Connect Google again.",
            }
        )
    user_id = str(payload.get("uid") or "")
    organization_id = str(payload.get("org") or "")
    nonce = str(payload.get("nonce") or "")
    redirect_uri = str(payload.get("redirect_uri") or exact_authorized_redirect_uri())
    connectors = list(payload.get("connectors") or CI_READONLY_CONNECTORS)
    if not user_id or not organization_id or not nonce:
        return _sanitize_oauth_diagnostic({"ok": False, "error": "incomplete_state", "recovery": "start_fresh_connect"})

    code_fp = _code_fingerprint(code)
    state_fp = _state_fingerprint(state)

    pending, early, code_verifier = _claim_exchange_lease_atomic(
        db,
        user_id=user_id,
        organization_id=organization_id,
        state=state,
        nonce=nonce,
        code_fp=code_fp,
        state_fp=state_fp,
    )
    if early is not None:
        return early
    if pending is None or not code_verifier:
        return _sanitize_oauth_diagnostic(
            {"ok": False, "error": "pending_oauth_not_found", "recovery": "start_fresh_connect"}
        )

    exchanged = _exchange_code(code=code, redirect_uri=redirect_uri, code_verifier=code_verifier)
    if not exchanged.get("ok"):
        # Release claim so owner can start fresh (authorization codes are one-time at Google).
        fail_meta = _meta(pending)
        fail_meta["exchange_in_progress"] = False
        fail_meta["exchange_lease_until_utc"] = None
        fail_meta["exchange_failed"] = True
        fail_meta["last_exchange_error"] = {
            "error": exchanged.get("error"),
            "detail": exchanged.get("detail"),
            "at_utc": datetime.now(timezone.utc).isoformat(),
            "code_fp": code_fp,
        }
        # Invalidate this pending session — Google auth codes cannot be retried.
        fail_meta["consumed"] = True
        fail_meta["consumed_reason"] = "exchange_failed_code_spent"
        fail_meta["oauth_state"] = None
        fail_meta["code_verifier"] = None
        pending.meta_json = json.dumps(fail_meta)
        pending.updated_at = datetime.now(timezone.utc)
        db.commit()
        return _sanitize_oauth_diagnostic(
            {
                "ok": False,
                "error": exchanged.get("error") or "token_exchange_failed",
                "detail": exchanged.get("detail")
                or "Google token exchange failed. Start Connect Google again for a fresh authorization code.",
                "recovery": "start_fresh_connect",
                "diagnostic": {
                    "root_cause_class": "token_exchange_failed_after_consent",
                    "pending_invalidated": True,
                    "tokens_stored": False,
                },
                "publishing": google_publishing_mode(),
            }
        )

    access = exchanged["access_token"]
    refresh = exchanged.get("refresh_token")
    # Preserve prior refresh token if Google omits a new one on re-consent.
    existing = _find_ci_account(db, organization_id=organization_id, user_id=user_id)
    if not refresh and existing and existing.refresh_token:
        refresh = existing.refresh_token
    if not refresh:
        fail_meta = _meta(pending)
        fail_meta["exchange_in_progress"] = False
        fail_meta["exchange_failed"] = True
        fail_meta["consumed"] = True
        fail_meta["consumed_reason"] = "refresh_token_missing"
        fail_meta["oauth_state"] = None
        fail_meta["code_verifier"] = None
        fail_meta["last_exchange_error"] = {
            "error": "refresh_token_missing",
            "at_utc": datetime.now(timezone.utc).isoformat(),
        }
        pending.meta_json = json.dumps(fail_meta)
        pending.updated_at = datetime.now(timezone.utc)
        db.commit()
        return _sanitize_oauth_diagnostic(
            {
                "ok": False,
                "error": "refresh_token_missing",
                "detail": "Google did not return a refresh_token. Re-authorize with prompt=consent as a listed Testing test user.",
                "recovery": "start_fresh_connect",
                "publishing": google_publishing_mode(),
                "diagnostic": {"tokens_stored": False},
            }
        )

    email = _fetch_account_email(access)
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(exchanged.get("expires_in") or 3600))
    scopes = str(exchanged.get("scope") or pending.scopes or "")
    common_meta = {
        "organization_id": organization_id,
        "connectors": connectors,
        "readonly": True,
        "maps_enabled": False,
        "live_email_send": False,
        "authorized_redirect_uri": redirect_uri,
        "connected_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": "ci_google_oauth",
    }
    ci = _upsert_account(
        db,
        user_id=user_id,
        service=_SERVICE,
        provider=_PROVIDER,
        account_email=email,
        access_token=access,
        refresh_token=refresh,
        token_expires_at=expires_at,
        scopes=scopes,
        meta=common_meta,
    )
    # Mirror into calendar/email services so existing adapters pick them up.
    if "calendar" in connectors:
        _upsert_account(
            db,
            user_id=user_id,
            service="calendar",
            provider="google",
            account_email=email,
            access_token=access,
            refresh_token=refresh,
            token_expires_at=expires_at,
            scopes=scopes,
            meta={**common_meta, "mirrored_from": _SERVICE},
        )
    if "gmail" in connectors:
        _upsert_account(
            db,
            user_id=user_id,
            service="email",
            provider="gmail",
            account_email=email,
            access_token=access,
            refresh_token=refresh,
            token_expires_at=expires_at,
            scopes=scopes,
            meta={**common_meta, "mirrored_from": _SERVICE, "readonly": True, "send_forbidden": True},
        )
    # Permanent consume only after tokens are stored.
    done_meta = _meta(pending)
    done_meta["code_verifier"] = None
    done_meta["oauth_state"] = None
    done_meta["completed"] = True
    done_meta["consumed"] = True
    done_meta["consumed_reason"] = "exchange_succeeded"
    done_meta["completed_code_fp"] = code_fp
    done_meta["completed_state_fp"] = state_fp
    done_meta["exchange_in_progress"] = False
    done_meta["exchange_failed"] = False
    done_meta["exchange_lease_until_utc"] = None
    done_meta["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    done_meta["atomic_lease"] = True
    pending.meta_json = json.dumps(done_meta)
    pending.access_token = None
    pending.refresh_token = None
    pending.updated_at = datetime.now(timezone.utc)
    db.commit()

    return _sanitize_oauth_diagnostic(
        {
            "ok": True,
            "organization_id": organization_id,
            "account_email_present": bool(email),
            "connectors": connectors,
            "scopes_granted_present": bool(scopes),
            "refresh_token_stored": True,
            "integration_id": ci.id,
            "authorized_redirect_uri": redirect_uri,
            "publishing": google_publishing_mode(),
            "next_step": "POST /api/nova/central-intelligence/marketing-acquisition/sync",
            "workspace": "/nova/central-intelligence",
            "diagnostic": {
                "tokens_stored": True,
                "mirrored_calendar": "calendar" in connectors,
                "mirrored_gmail": "gmail" in connectors,
            },
        }
    )


def google_oauth_status(db: Session, *, organization_id: str, user_id: str | None = None) -> dict[str, Any]:
    creds = oauth_app_credentials_present()
    publishing = google_publishing_mode()
    try:
        account = _find_ci_account(db, organization_id=organization_id, user_id=user_id)
    except Exception:
        account = None
    if not account or not account.refresh_token:
        return {
            "connected": False,
            "authorized": False,
            "credential_presence": creds,
            "authorized_redirect_uri": exact_authorized_redirect_uri(),
            "scopes_by_connector": {k: list(v) for k, v in _CONNECTOR_SCOPE_MAP.items()},
            "publishing": publishing,
            "account_email_present": False,
            "token_expires_at_utc": None,
            "organization_bound": True,
        }
    meta = _meta(account)
    expires = account.token_expires_at
    expired = False
    if expires is not None:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        expired = expires < datetime.now(timezone.utc)
    return {
        "connected": True,
        "authorized": True,
        "expired_access_token": expired,
        "refresh_token_present": bool(account.refresh_token),
        "account_email_present": bool(account.account_email),
        "connectors": list(meta.get("connectors") or CI_READONLY_CONNECTORS),
        "credential_presence": creds,
        "authorized_redirect_uri": exact_authorized_redirect_uri(),
        "scopes_by_connector": {k: list(v) for k, v in _CONNECTOR_SCOPE_MAP.items()},
        "publishing": publishing,
        "token_expires_at_utc": expires.isoformat() if expires else None,
        "organization_id_match": str(meta.get("organization_id") or "") == str(organization_id),
        "organization_bound": True,
        "maps_enabled": False,
        "live_email_send": False,
    }


def revoke_google_oauth(db: Session, *, organization_id: str, user_id: str) -> dict[str, Any]:
    from app.db.models import IntegrationAccount

    revoked = 0
    rows = (
        db.query(IntegrationAccount)
        .filter(IntegrationAccount.user_id == user_id)
        .filter(IntegrationAccount.provider.in_(["google", "gmail"]))
        .all()
    )
    for row in rows:
        meta = _meta(row)
        if str(meta.get("organization_id") or "") not in {"", str(organization_id)} and str(
            meta.get("organization_id") or ""
        ) != str(organization_id):
            continue
        if row.service not in {_SERVICE, _PENDING_SERVICE, "calendar", "email"}:
            continue
        if str(meta.get("organization_id") or "") != str(organization_id) and row.service != _PENDING_SERVICE:
            # Only revoke clearly org-bound CI rows or mirrored CI rows.
            if meta.get("source") != "ci_google_oauth" and meta.get("mirrored_from") != _SERVICE:
                continue
        token = row.refresh_token or row.access_token
        if token:
            try:
                requests.post(
                    "https://oauth2.googleapis.com/revoke",
                    data={"token": token},
                    timeout=_TIMEOUT,
                )
            except requests.RequestException:
                pass
        row.access_token = None
        row.refresh_token = None
        row.token_expires_at = None
        meta["revoked_at_utc"] = datetime.now(timezone.utc).isoformat()
        meta["revoked"] = True
        row.meta_json = json.dumps(meta)
        row.updated_at = datetime.now(timezone.utc)
        revoked += 1
    db.commit()
    return {
        "ok": True,
        "revoked_records": revoked,
        "organization_id": organization_id,
        "connected": False,
        "publishing": google_publishing_mode(),
    }


def org_bound_refresh_token(db: Session | None, *, organization_id: str | None, actor_user_id: str | None = None) -> str | None:
    if db is None or not organization_id:
        return None
    account = _find_ci_account(db, organization_id=organization_id, user_id=actor_user_id)
    if not account or not account.refresh_token:
        return None
    meta = _meta(account)
    if str(meta.get("organization_id") or "") != str(organization_id):
        return None
    if meta.get("revoked"):
        return None
    return str(account.refresh_token)


def persist_refreshed_access_token(
    db: Session | None,
    *,
    organization_id: str | None,
    access_token: str,
    expires_in: int = 3600,
    actor_user_id: str | None = None,
) -> None:
    if db is None or not organization_id or not access_token:
        return
    account = _find_ci_account(db, organization_id=organization_id, user_id=actor_user_id)
    if not account:
        return
    account.access_token = access_token
    account.token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(60, int(expires_in)))
    account.updated_at = datetime.now(timezone.utc)
    try:
        db.commit()
    except Exception:
        db.rollback()


def owner_oauth_controls_payload(db: Session | None = None, *, organization_id: str | None = None, user_id: str | None = None) -> dict[str, Any]:
    try:
        status = (
            google_oauth_status(db, organization_id=str(organization_id), user_id=user_id)
            if db is not None and organization_id
            else {
                "connected": False,
                "credential_presence": oauth_app_credentials_present(),
                "authorized_redirect_uri": exact_authorized_redirect_uri(),
                "publishing": google_publishing_mode(),
                "scopes_by_connector": {k: list(v) for k, v in _CONNECTOR_SCOPE_MAP.items()},
            }
        )
    except Exception:
        status = {
            "connected": False,
            "credential_presence": oauth_app_credentials_present(),
            "authorized_redirect_uri": exact_authorized_redirect_uri(),
            "publishing": google_publishing_mode(),
            "scopes_by_connector": {k: list(v) for k, v in _CONNECTOR_SCOPE_MAP.items()},
        }
    return {
        "title": "Connect Google account (Central Intelligence)",
        "authorized_redirect_uri": exact_authorized_redirect_uri(),
        "start_endpoint": "POST /api/nova/central-intelligence/google-oauth/start",
        "status_endpoint": "GET /api/nova/central-intelligence/google-oauth/status",
        "disconnect_endpoint": "POST /api/nova/central-intelligence/google-oauth/disconnect",
        "callback_path": "/api/ecosystem/oauth/callback",
        "minimum_readonly_scopes": scopes_for_connectors(list(CI_READONLY_CONNECTORS)),
        "connectors": list(CI_READONLY_CONNECTORS),
        "credential_presence": status.get("credential_presence") or oauth_app_credentials_present(),
        "status": status,
        "publishing": status.get("publishing") or google_publishing_mode(),
        "blocked_scopes": ["gmail.send", "calendar.events", "drive (non-readonly)", "maps"],
        "security": [
            "OAuth state is HMAC-signed and single-use",
            "PKCE S256 is required on authorize and token exchange",
            "Tokens are stored in platform_integrations with organization_id metadata",
            "Access tokens are refreshed for the durable two-hour marketing sync",
            "Disconnect revokes Google tokens when possible and clears stored secrets",
            "Never paste client secrets or refresh tokens into the Master Workspace UI",
        ],
    }
