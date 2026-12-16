"""Service-to-service auth for Nova Growth → AMICOR enterprise dashboard.

Uses a shared secret already managed via env / App Secrets (no new infrastructure).
Header: X-Amicor-Nova-Growth-Service-Token
Env:    NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN (or NOVA_ENTERPRISE_SERVICE_TOKEN)

Tokens are normalized (trim, strip wrapping quotes/BOM, drop CR/LF) on both
expected and provided values so Render/App Secret formatting quirks do not
cause false rejects. Secret values are never logged or returned.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.auth import ROLE_ANALYTICS_READONLY, UserContext

SERVICE_HEADER = "X-Amicor-Nova-Growth-Service-Token"
SERVICE_ENV_NAMES = (
    "NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN",
    "NOVA_ENTERPRISE_SERVICE_TOKEN",
)
# Optional path env vars (Render secret-file style) — value is a filesystem path.
SERVICE_FILE_ENV_NAMES = (
    "NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN_FILE",
    "NOVA_ENTERPRISE_SERVICE_TOKEN_FILE",
)
# Common Render / container secret-file locations (basename = env key).
SERVICE_SECRET_FILE_DIRS = (
    Path("/etc/secrets"),
    Path("/var/secrets"),
    Path("/secrets"),
)


# Invisible / copy-paste artifacts that must never participate in HMAC compare.
_INVISIBLE_TOKEN_CHARS = (
    "\ufeff",  # BOM
    "\u200b",  # zero-width space
    "\u200c",
    "\u200d",
    "\u2060",
)
# ASCII + typographic quotes commonly wrapped around secrets pasted from dashboards.
_WRAPPING_QUOTE_CHARS = frozenset("\"'\u201c\u201d\u2018\u2019\u00ab\u00bb\u2039\u203a")
# Bracket/brace/paren/backtick pairs from secret-manager / shell paste artifacts.
_WRAPPING_PAIRS = (
    ('"', '"'),
    ("'", "'"),
    ("\u201c", "\u201d"),
    ("\u2018", "\u2019"),
    ("\u00ab", "\u00bb"),
    ("\u2039", "\u203a"),
    ("`", "`"),
    ("(", ")"),
    ("[", "]"),
    ("{", "}"),
    ("<", ">"),
)


def _strip_wrapping_quotes(value: str) -> str:
    """Strip matching quote/bracket wrappers from both ends (repeatable)."""
    guard = 0
    while len(value) >= 2 and guard < 8:
        left, right = value[0], value[-1]
        paired = any(left == l and right == r for l, r in _WRAPPING_PAIRS)
        quoted = left in _WRAPPING_QUOTE_CHARS and right in _WRAPPING_QUOTE_CHARS
        if not paired and not quoted:
            break
        value = value[1:-1].strip()
        guard += 1
    return value


def _strip_unpaired_quotes(value: str) -> str:
    """Strip quote characters from either end when unpaired (secret paste artifacts)."""
    guard = 0
    while value and value[0] in _WRAPPING_QUOTE_CHARS and guard < 8:
        value = value[1:].strip()
        guard += 1
    while value and value[-1] in _WRAPPING_QUOTE_CHARS and guard < 16:
        value = value[:-1].strip()
        guard += 1
    return value


def _strip_escaped_wrapping_quotes(value: str) -> str:
    """Undo JSON-style backslash-escaped wrapping quotes."""
    value = value.strip()
    if len(value) >= 4 and (
        (value.startswith('\\"') and value.endswith('\\"'))
        or (value.startswith("\\'") and value.endswith("\\'"))
    ):
        value = value[2:-2].strip()
    if (
        len(value) >= 4
        and value[0] == "\\"
        and value[1] in _WRAPPING_QUOTE_CHARS
        and value[-2] == "\\"
        and value[-1] in _WRAPPING_QUOTE_CHARS
    ):
        value = value[2:-2].strip()
    return value


def normalize_service_token(raw: str | None) -> str:
    """Normalize opaque service tokens without exposing their values."""
    value = str(raw or "")
    for ch in _INVISIBLE_TOKEN_CHARS:
        value = value.replace(ch, "")
    value = value.replace("\u00a0", " ").strip()
    value = _strip_escaped_wrapping_quotes(value)
    value = _strip_wrapping_quotes(value)
    value = _strip_unpaired_quotes(value)
    # Secret managers / dashboards often embed CR/LF inside the value.
    # Opaque S2S tokens are single-line; drop CR/LF rather than rejecting the
    # entire configured secret (which previously surfaced as configured:false).
    if "\r" in value or "\n" in value:
        value = value.replace("\r", "").replace("\n", "").strip()
        value = _strip_wrapping_quotes(value)
        value = _strip_unpaired_quotes(value)
    # Reject remaining control characters that break HTTP headers / hmac.
    if any(ord(ch) < 32 for ch in value):
        return ""
    return value


def _read_secret_file(path: Path) -> str | None:
    try:
        if not path.is_file():
            return None
        # Bound read — S2S tokens are short opaque strings.
        raw = path.read_text(encoding="utf-8", errors="ignore")[:8192]
        return raw
    except OSError:
        return None


def _environ_raw_for_name(name: str) -> tuple[str | None, str | None]:
    """Return (raw_value, source_label) for an exact or whitespace-fuzzy env key.

    Empty-string values are treated as unset so a blank dotenv placeholder cannot
    mask a secret-file fallback.
    """
    if name in os.environ:
        return os.environ.get(name), f"env:{name}"
    # Fuzzy: key with accidental leading/trailing whitespace in the name.
    target = name.strip()
    for key, value in os.environ.items():
        if key.strip() == target:
            return value, f"env_fuzzy:{key.strip()}"
    return None, None


def _resolve_service_token_raw() -> tuple[str | None, str | None]:
    """Locate the raw token from env, path-env, or secret-file dirs."""
    for name in SERVICE_ENV_NAMES:
        raw, source = _environ_raw_for_name(name)
        if raw is not None and str(raw).strip() != "":
            return raw, source

    for name in SERVICE_FILE_ENV_NAMES:
        path_raw, _ = _environ_raw_for_name(name)
        path_str = str(path_raw or "").strip().strip("'\"")
        if not path_str:
            continue
        file_raw = _read_secret_file(Path(path_str))
        if file_raw is not None and str(file_raw).strip() != "":
            return file_raw, f"file_env:{name}"

    for directory in SERVICE_SECRET_FILE_DIRS:
        for name in SERVICE_ENV_NAMES:
            file_raw = _read_secret_file(directory / name)
            if file_raw is not None and str(file_raw).strip() != "":
                return file_raw, f"secret_dir:{directory.name}/{name}"

    return None, None


def normalize_status_for_raw(raw: str | None) -> str:
    """Safe classify why a raw value did or did not become a usable token."""
    if raw is None:
        return "missing"
    if str(raw).strip() == "":
        return "empty"
    normalized = normalize_service_token(raw)
    if normalized:
        return "ok"
    probe = str(raw).lstrip("\ufeff").strip()
    if len(probe) >= 2 and probe[0] == probe[-1] and probe[0] in {"'", '"'}:
        probe = probe[1:-1].strip()
    probe = probe.replace("\r", "").replace("\n", "").strip()
    if not probe:
        return "empty"
    if any(ord(ch) < 32 for ch in probe):
        return "control_chars_rejected"
    return "empty"


def expected_nova_growth_service_token() -> str:
    raw, _source = _resolve_service_token_raw()
    return normalize_service_token(raw)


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
    value = normalize_service_token(token) or str(token)
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


def _normalize_org_id(raw: str | None) -> str:
    """Normalize organization ids (not service tokens)."""
    value = str(raw or "").lstrip("\ufeff").strip().strip("'\"")
    if any(ord(ch) < 32 for ch in value):
        return ""
    return value


# Canonical AMICOR Health ISF tenant codes (existing production org; never invent a new tenant).
_AMICOR_ORG_CODES = ("AMICOR-DEFAULT", "AMICOR-ISF")


def resolve_service_org_diagnostics(db: Session | None = None) -> dict[str, Any]:
    """Safe diagnostics for org scope resolution (no secrets)."""
    env_org = _normalize_org_id(
        os.getenv("NOVA_GROWTH_ENTERPRISE_ORG_ID") or os.getenv("DEFAULT_ORGANIZATION_ID")
    )
    info: dict[str, Any] = {
        "env_org_id_configured": bool(env_org),
        "resolved": False,
        "resolution_source": "none",
        "matched_code": None,
        "organization_id_present": False,
        "health_isf_org_rows_seen": 0,
        "amicor_code_match": False,
    }
    org_id, source, matched_code = _resolve_service_org_id_detailed(db)
    if org_id:
        info.update(
            {
                "resolved": True,
                "resolution_source": source,
                "matched_code": matched_code,
                "organization_id_present": True,
                "amicor_code_match": matched_code in _AMICOR_ORG_CODES if matched_code else source.startswith("env"),
            }
        )
    if db is not None:
        try:
            from app.modules.health_isf.models import HealthISFOrganization  # type: ignore

            info["health_isf_org_rows_seen"] = int(db.query(HealthISFOrganization).count())  # type: ignore
        except Exception:
            info["health_isf_org_rows_seen"] = -1
    return info


def _resolve_service_org_id_detailed(
    db: Session | None,
) -> tuple[str | None, str, str | None]:
    """Return (org_id, source, matched_code) for the existing AMICOR tenant.

    Never creates organizations. Prefers AMICOR-DEFAULT / AMICOR-ISF Health ISF rows.
    """
    env_org = _normalize_org_id(
        os.getenv("NOVA_GROWTH_ENTERPRISE_ORG_ID") or os.getenv("DEFAULT_ORGANIZATION_ID")
    )
    if env_org and db is not None:
        try:
            from app.modules.health_isf.models import HealthISFOrganization  # type: ignore

            row = (
                db.query(HealthISFOrganization)
                .filter(HealthISFOrganization.id == env_org)
                .first()
            )
            if row is not None and getattr(row, "id", None):
                return str(row.id), "env_validated", getattr(row, "code", None)
            # Env set but unknown id — do not invent; fall through to canonical AMICOR lookup.
        except Exception:
            pass
    elif env_org:
        # No DB handle; honor configured id (deploy-time pin).
        return env_org, "env", None

    if db is None:
        return None, "none", None

    try:
        from app.modules.health_isf.models import HealthISFOrganization  # type: ignore

        # Prefer existing canonical AMICOR codes (same as Health ISF default-org path).
        candidates = (
            db.query(HealthISFOrganization)
            .filter(HealthISFOrganization.code.in_(_AMICOR_ORG_CODES))
            .all()
        )
        if candidates:
            # Prefer AMICOR-DEFAULT when both legacy codes exist.
            by_code = {str(getattr(c, "code", "") or ""): c for c in candidates}
            chosen = by_code.get("AMICOR-DEFAULT") or candidates[0]
            return str(chosen.id), "health_isf_amicor_code", str(getattr(chosen, "code", "") or None)

        # Fall back to the oldest active Health ISF organization (no create).
        row = (
            db.query(HealthISFOrganization)
            .filter(HealthISFOrganization.is_active.is_(True))
            .order_by(HealthISFOrganization.created_at.asc())
            .first()
        )
        if row is not None and getattr(row, "id", None):
            return str(row.id), "health_isf_oldest_active", getattr(row, "code", None)
    except Exception:
        return None, "lookup_error", None
    return None, "none", None


def _resolve_service_org_id(db: Session | None) -> str | None:
    org_id, _source, _code = _resolve_service_org_id_detailed(db)
    return org_id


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
            meta = service_auth_metadata()
            raise HTTPException(
                status_code=401,
                detail={
                    "message": "Growth enterprise service auth is not configured",
                    "code": "service_token_not_configured",
                    "env_key_present": meta.get("env_key_present"),
                    "normalize_status": meta.get("normalize_status"),
                    "token_source_kind": meta.get("token_source_kind"),
                    "owner_action_required": (
                        "Runtime does not resolve a usable "
                        "NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN. Confirm the web "
                        "service env/secret-file is non-empty and restart; see "
                        "/api/enterprise/nova-growth/auth-metadata"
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
        diag = resolve_service_org_diagnostics(db)
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Growth enterprise service org scope is not configured",
                "code": "service_org_unconfigured",
                "org_resolution": diag,
                "owner_action_required": (
                    "Ensure health_isf_organizations contains the existing AMICOR-DEFAULT "
                    "(or AMICOR-ISF) tenant. Optional pin: NOVA_GROWTH_ENTERPRISE_ORG_ID."
                ),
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


def service_auth_metadata(db: Session | None = None) -> dict[str, Any]:
    """Operator-safe diagnostics — never includes secret values.

    Includes a short non-reversible expected_token_fingerprint so Growth can
    compare App Secret vs Render without exchanging the token. When ``db`` is
    provided, nested org_scope uses the same Health ISF AMICOR resolution as
    authenticated S2S (avoids false ``resolved:false`` next to a passing
    top-level self-check org_scope).
    """
    raw, source = _resolve_service_token_raw()
    primary_raw, _primary_source = _environ_raw_for_name(SERVICE_ENV_NAMES[0])
    key_present = primary_raw is not None or any(
        k.strip() == SERVICE_ENV_NAMES[0] for k in os.environ
    )
    alt_raw, _ = _environ_raw_for_name(SERVICE_ENV_NAMES[1])
    alt_present = alt_raw is not None

    expected = normalize_service_token(raw)
    status = normalize_status_for_raw(raw)
    source_kind = "none"
    if source:
        if source.startswith("env"):
            source_kind = "environment"
        elif source.startswith("file_env"):
            source_kind = "token_file_env"
        elif source.startswith("secret_dir"):
            source_kind = "secret_file"
        else:
            source_kind = "other"

    # Health ISF never grants Growth Stripe LIVE or automatic outreach itself.
    # Echo the latest Growth ops snapshot when present so operators can reconcile
    # owner App Secret approvals without reading secret values here.
    ops_echo: dict[str, Any] = {
        "ops_report_present": False,
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
    }
    try:
        from app.core.nova.growth_enterprise_ops_report import (  # type: ignore
            latest_ops_authorization_echo,
        )

        ops_echo = latest_ops_authorization_echo()
    except Exception:
        pass

    org_scope = resolve_service_org_diagnostics(db)
    production_owner: dict[str, Any] = {"connected": False}
    financial_intelligence: dict[str, Any] = {"fabricated": False}
    try:
        from app.core.nova.enterprise_financial_intelligence import (  # type: ignore
            build_financial_intelligence_strip,
            build_production_owner_integration,
        )
        from app.core.nova.growth_enterprise_ops_report import get_ops_report  # type: ignore

        production_owner = build_production_owner_integration(org_scope=org_scope)
        org_id = None
        if isinstance(org_scope, dict) and org_scope.get("organization_id_present"):
            # Prefer matched AMICOR tenant; get_ops_report tolerates None (latest).
            org_id = None
        financial_intelligence = build_financial_intelligence_strip(
            organization_id=org_id,
            growth_ops=get_ops_report(org_id),
        )
    except Exception:
        pass

    return {
        "header": SERVICE_HEADER,
        "env": SERVICE_ENV_NAMES[0],
        "configured": bool(expected),
        "expected_len": len(expected) if expected else 0,
        # Short SHA-256 prefix — safe to publish; never the secret itself.
        "expected_token_fingerprint": token_fingerprint(expected) if expected else "",
        "env_key_present": bool(key_present or alt_present or (raw is not None)),
        "env_raw_nonempty": bool(str(raw or "").strip()),
        "normalize_status": status,
        "token_source_kind": source_kind,
        # Enterprise-side defaults (this service does not authorize Growth billing/outreach).
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
        "enterprise_grants_growth_stripe_live": False,
        "enterprise_grants_automatic_outreach": False,
        "growth_ops_echo": {
            "ops_report_present": bool(ops_echo.get("ops_report_present")),
            "stripe_live_authorized": bool(ops_echo.get("stripe_live_authorized")),
            "automatic_outreach_authorized": bool(ops_echo.get("automatic_outreach_authorized")),
            "received_at": ops_echo.get("received_at"),
            "autonomous_runs": ops_echo.get("autonomous_runs"),
            "genuine_prospects": ops_echo.get("genuine_prospects"),
            "followups_queued": ops_echo.get("followups_queued"),
            "deploy_sha_short": ops_echo.get("deploy_sha_short"),
        },
        "production_owner": production_owner,
        "financial_intelligence": financial_intelligence,
        "policy_notes": {
            "automatic_outreach": (
                "Growth pilot keeps automatic_outreach_authorized=false by design; "
                "delivery requires owner-approved controlled send."
            ),
            "stripe_live": (
                "Growth Stripe LIVE is gated by App Secret NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED "
                "on nova-growth-pilot; Health ISF only echoes the ops snapshot."
            ),
            "organization_scope": (
                "S2S maps to existing Health ISF tenant AMICOR-DEFAULT / AMICOR-ISF; "
                "never creates a duplicate organization."
            ),
            "financial_intelligence": (
                "TEST and LIVE are separated; Enterprise never invents settled revenue "
                "or mixes TEST Stripe into LIVE totals."
            ),
        },
        "org_scope": org_scope,
    }
