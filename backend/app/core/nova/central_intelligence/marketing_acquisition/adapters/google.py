"""Google ecosystem read-only connectors for Marketing Acquisition.

Uses owner-authorized OAuth refresh tokens from env or IntegrationAccount.
Never returns access/refresh tokens in payloads. Does not enable paid APIs
or Maps calls that would incur new spend without explicit GOOGLE_MAPS_READ_ENABLED=true.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from sqlalchemy.orm import Session

_TIMEOUT = 20

_SCOPES_BY_CONNECTOR = {
    "drive": ("https://www.googleapis.com/auth/drive.readonly",),
    "ga4": ("https://www.googleapis.com/auth/analytics.readonly",),
    "search_console": ("https://www.googleapis.com/auth/webmasters.readonly",),
    "business_profile": ("https://www.googleapis.com/auth/business.manage",),  # minimum available for Locations API
    "calendar": ("https://www.googleapis.com/auth/calendar.readonly",),
    "gmail": ("https://www.googleapis.com/auth/gmail.readonly",),
    "openid_email": ("https://www.googleapis.com/auth/userinfo.email",),
}


def google_owner_authorization_workflow() -> dict[str, Any]:
    from app.core.nova.central_intelligence.marketing_acquisition.google_oauth import (
        exact_authorized_redirect_uri,
        google_publishing_mode,
        oauth_app_credentials_present,
    )

    redirect = exact_authorized_redirect_uri()
    return {
        "title": "Owner Google authorization for Central Intelligence",
        "security": [
            "Store tokens only in Render env or platform_integrations — never in git, logs, or dashboard JSON",
            "Use a dedicated business Google account; do not connect personal or healthcare Gmail/Drive",
            "Request only the minimum scope set for each connector — never a blanket Google access grant",
            "Env refresh tokens require NOVA_CI_GOOGLE_BOUND_ORG_ID matching the requesting organization",
            "IntegrationAccount rows are filtered to users in the same organization_id",
            "Prefer Master Workspace Connect Google (PKCE + signed state) over pasting refresh tokens",
        ],
        "required_env_oauth_app": ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"],
        "credential_presence": oauth_app_credentials_present(),
        "authorized_redirect_uri": redirect,
        "connect_endpoint": "POST /api/nova/central-intelligence/google-oauth/start",
        "required_env_per_service": {
            "drive": ["GOOGLE_DRIVE_FOLDER_ID (optional folder scope)", "org-bound OAuth via Connect Google or GOOGLE_DRIVE_REFRESH_TOKEN + NOVA_CI_GOOGLE_BOUND_ORG_ID"],
            "ga4": ["GA4_PROPERTY_ID", "org-bound OAuth or GOOGLE_ANALYTICS_REFRESH_TOKEN + NOVA_CI_GOOGLE_BOUND_ORG_ID"],
            "search_console": ["GSC_SITE_URL", "org-bound OAuth or GOOGLE_SEARCH_CONSOLE_REFRESH_TOKEN + NOVA_CI_GOOGLE_BOUND_ORG_ID"],
            "business_profile": ["GBP_ACCOUNT_ID", "GOOGLE_BUSINESS_PROFILE_REFRESH_TOKEN or shared token", "NOVA_CI_GOOGLE_BOUND_ORG_ID"],
            "calendar": "Connect Google (calendar.readonly) from Master Workspace",
            "gmail": "Connect Google (gmail.readonly) for authorized business inbox only",
            "maps": "DISABLED — Google Maps remains off in this release",
        },
        "scopes_by_connector": {k: list(v) for k, v in _SCOPES_BY_CONNECTOR.items()},
        "publishing": google_publishing_mode(),
        "owner_steps": [
            "1. Register this exact authorized redirect URI in Google Cloud: " + redirect,
            "2. Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and NOVA_CI_GOOGLE_BOUND_ORG_ID on nova-growth-validation-490.",
            "3. Enable APIs: Drive, Analytics Data, Search Console, Calendar, Gmail (Maps stays off).",
            "4. In Master Workspace → Marketing, click Connect Google account (read-only scopes only).",
            "5. Optionally set GA4_PROPERTY_ID, GSC_SITE_URL, GOOGLE_DRIVE_FOLDER_ID, NOVA_GROWTH_AUTHORIZED_EMAIL.",
            "6. While Google OAuth remains in Testing mode, re-authorize before ~7-day refresh-token expiry.",
            "7. For permanent autonomous sync, move the consent screen to Production / complete verification, then set NOVA_CI_GOOGLE_OAUTH_PUBLISHING_STATUS=production.",
            "8. Trigger POST /api/nova/central-intelligence/marketing-acquisition/sync to verify live retrieval.",
        ],
        "scopes": sorted({s for scopes in _SCOPES_BY_CONNECTOR.values() for s in scopes}),
        "blocked": [
            "token_echo",
            "personal_drive_scan",
            "healthcare_mailbox",
            "cross_organization_credentials",
            "google_maps",
            "gmail_send",
        ],
        "maps_enabled": False,
        "new_expenses": False,
    }

def _env(*names: str) -> str:
    for name in names:
        value = str(os.getenv(name) or "").strip()
        if value:
            return value
    return ""


def _env_refresh_allowed_for_org(organization_id: str | None) -> tuple[bool, str | None]:
    bound = _env("NOVA_CI_GOOGLE_BOUND_ORG_ID")
    if not organization_id:
        return False, "organization_id_required"
    if not bound:
        return False, "NOVA_CI_GOOGLE_BOUND_ORG_ID_required_for_env_tokens"
    if bound != organization_id:
        return False, "env_token_bound_to_another_organization"
    return True, None


def _refresh_access_token(
    refresh_token: str,
    *,
    db: Session | None = None,
    organization_id: str | None = None,
    actor_user_id: str | None = None,
) -> tuple[str | None, str | None]:
    client_id = _env("GOOGLE_CLIENT_ID")
    client_secret = _env("GOOGLE_CLIENT_SECRET")
    if not client_id or not client_secret or not refresh_token:
        return None, "missing_oauth_client_or_refresh_token"
    try:
        res = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=_TIMEOUT,
        )
    except requests.RequestException as exc:
        return None, f"network_error:{type(exc).__name__}"
    if res.status_code >= 400:
        # 400 invalid_grant typically means Testing-mode expiry or revocation.
        return None, f"token_refresh_http_{res.status_code}"
    try:
        body = res.json()
    except ValueError:
        return None, "token_refresh_invalid_json"
    token = str(body.get("access_token") or "").strip()
    if not token:
        return None, "token_refresh_empty"
    if db is not None and organization_id:
        try:
            from app.core.nova.central_intelligence.marketing_acquisition.google_oauth import (
                persist_refreshed_access_token,
            )

            persist_refreshed_access_token(
                db,
                organization_id=organization_id,
                access_token=token,
                expires_in=int(body.get("expires_in") or 3600),
                actor_user_id=actor_user_id,
            )
        except Exception:
            pass
    return token, None


def _org_oauth_refresh(
    db: Session | None,
    *,
    organization_id: str | None,
    actor_user_id: str | None = None,
) -> str | None:
    try:
        from app.core.nova.central_intelligence.marketing_acquisition.google_oauth import (
            org_bound_refresh_token,
        )

        return org_bound_refresh_token(db, organization_id=organization_id, actor_user_id=actor_user_id)
    except Exception:
        return None


def _bearer_get(url: str, access_token: str, params: dict[str, Any] | None = None) -> tuple[int, Any, str]:
    try:
        res = requests.get(
            url,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            params=params or {},
            timeout=_TIMEOUT,
        )
    except requests.RequestException as exc:
        return 0, None, f"network_error:{type(exc).__name__}"
    try:
        body: Any = res.json() if res.content else None
    except ValueError:
        body = None
    detail = ""
    if res.status_code >= 400:
        detail = f"http_{res.status_code}"
        if isinstance(body, dict):
            err = body.get("error")
            if isinstance(err, dict):
                detail = str(err.get("message") or detail)[:200]
            else:
                detail = str(body.get("message") or detail)[:200]
    return res.status_code, body, detail


def _connector_shell(platform: str, *, category: str = "google") -> dict[str, Any]:
    return {
        "platform": platform,
        "category": category,
        "status": "unconfigured",
        "credentials_configured": False,
        "hosted_runtime_ready": False,
        "operational": False,
        "supported_actions": [],
        "blocked_actions": [],
        "records": [],
        "last_successful_sync_utc": None,
        "failure": None,
        "potential_charges": "none_confirmed",
    }


def _drive(
    access_token: str | None,
    *,
    organization_id: str | None,
    db: Session | None = None,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    row = _connector_shell("Google Drive")
    folder = _env("GOOGLE_DRIVE_FOLDER_ID")
    env_refresh = _env("GOOGLE_DRIVE_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN")
    org_refresh = _org_oauth_refresh(db, organization_id=organization_id, actor_user_id=actor_user_id)
    refresh = env_refresh or org_refresh
    row["scopes_required"] = list(_SCOPES_BY_CONNECTOR["drive"])
    row["credential_env_present"] = [n for n in ("GOOGLE_DRIVE_FOLDER_ID", "GOOGLE_DRIVE_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN", "GOOGLE_CLIENT_ID") if _env(n)]
    row["supported_actions"] = ["list_folder_metadata"]
    row["blocked_actions"] = ["import_personal_files", "import_healthcare_records", "broad_drive_scan", "write", "cross_org_credentials"]
    allowed, bind_err = _env_refresh_allowed_for_org(organization_id)
    using_org_oauth = bool(org_refresh) and not env_refresh
    token_ok = bool(access_token or refresh) and bool(_env("GOOGLE_CLIENT_ID"))
    # Org-bound Connect Google may list without a folder id (about/user probe + optional folder).
    row["credentials_configured"] = bool(token_ok and (folder or using_org_oauth) and (allowed or using_org_oauth))
    if env_refresh and not allowed:
        row["status"] = "blocked_cross_account"
        row["failure"] = {"code": "cross_organization_credentials", "detail": bind_err}
        return row
    if not row["credentials_configured"]:
        row["failure"] = {
            "code": "missing_credentials",
            "missing": ["Connect Google or GOOGLE_DRIVE_REFRESH_TOKEN", "GOOGLE_DRIVE_FOLDER_ID (recommended)", "NOVA_CI_GOOGLE_BOUND_ORG_ID (env tokens)"],
        }
        return row
    token = access_token
    err = None
    if not token:
        token, err = _refresh_access_token(
            refresh or "",
            db=db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
        )
    if not token:
        row["status"] = "expired" if err and "400" in str(err) else "auth_failed"
        row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
        return row
    if folder:
        query = f"'{folder}' in parents and trashed=false"
    else:
        query = "trashed=false and mimeType != 'application/vnd.google-apps.folder'"
    status, body, detail = _bearer_get(
        "https://www.googleapis.com/drive/v3/files",
        token,
        {
            "q": query,
            "pageSize": 25,
            "fields": "files(id,name,mimeType,modifiedTime,size,owners/emailAddress)",
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        },
    )
    if status != 200:
        row["status"] = "api_failed"
        row["failure"] = {"code": "drive_list_failed", "http_status": status or None, "detail": detail}
        return row
    files = []
    for item in (body or {}).get("files") or []:
        if not isinstance(item, dict):
            continue
        owners = item.get("owners") or []
        owner_email = None
        if owners and isinstance(owners[0], dict):
            owner_email = str(owners[0].get("emailAddress") or "")[:120] or None
        files.append(
            {
                "id": str(item.get("id") or "")[:80],
                "name": str(item.get("name") or "")[:200],
                "mime_type": str(item.get("mimeType") or "")[:120],
                "modified_time": item.get("modifiedTime"),
                "owner_email": owner_email,
            }
        )
    row["records"] = files
    row["record_count"] = len(files)
    row["folder_id_configured"] = bool(folder)
    row["status"] = "connected_readonly"
    row["hosted_runtime_ready"] = True
    row["operational"] = True
    row["retrieval_succeeded"] = True
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _ga4(
    access_token: str | None,
    *,
    organization_id: str | None,
    db: Session | None = None,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    row = _connector_shell("Google Analytics")
    property_id = _env("GA4_PROPERTY_ID")
    env_refresh = _env("GOOGLE_ANALYTICS_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN", "GA4_REFRESH_TOKEN")
    org_refresh = _org_oauth_refresh(db, organization_id=organization_id, actor_user_id=actor_user_id)
    refresh = env_refresh or org_refresh
    row["scopes_required"] = list(_SCOPES_BY_CONNECTOR["ga4"])
    row["supported_actions"] = ["run_report_sessions"]
    row["blocked_actions"] = ["attribute_revenue_without_verified_source", "write", "cross_org_credentials"]
    allowed, bind_err = _env_refresh_allowed_for_org(organization_id)
    using_org_oauth = bool(org_refresh) and not env_refresh
    row["credentials_configured"] = bool(
        property_id and (access_token or refresh) and _env("GOOGLE_CLIENT_ID") and (allowed or using_org_oauth)
    )
    if env_refresh and not allowed:
        row["status"] = "blocked_cross_account"
        row["failure"] = {"code": "cross_organization_credentials", "detail": bind_err}
        return row
    if not row["credentials_configured"]:
        row["failure"] = {
            "code": "missing_credentials",
            "missing": ["GA4_PROPERTY_ID", "Connect Google or analytics refresh token", "NOVA_CI_GOOGLE_BOUND_ORG_ID (env tokens)"],
        }
        return row
    token = access_token
    err = None
    if not token:
        token, err = _refresh_access_token(
            refresh or "",
            db=db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
        )
    if not token:
        row["status"] = "auth_failed"
        row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
        return row
    prop = property_id if property_id.startswith("properties/") else f"properties/{property_id}"
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=7)
    try:
        res = requests.post(
            f"https://analyticsdata.googleapis.com/v1beta/{prop}:runReport",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
                "metrics": [{"name": "sessions"}, {"name": "totalUsers"}, {"name": "screenPageViews"}],
                "dimensions": [{"name": "sessionDefaultChannelGroup"}],
            },
            timeout=_TIMEOUT,
        )
    except requests.RequestException as exc:
        row["status"] = "api_failed"
        row["failure"] = {"code": "network_error", "detail": type(exc).__name__}
        return row
    if res.status_code >= 400:
        row["status"] = "api_failed"
        row["failure"] = {"code": "ga4_report_failed", "http_status": res.status_code, "detail": res.text[:200]}
        return row
    try:
        body = res.json()
    except ValueError:
        body = {}
    channels = []
    for r in body.get("rows") or []:
        dims = r.get("dimensionValues") or []
        mets = r.get("metricValues") or []
        channels.append(
            {
                "channel": (dims[0].get("value") if dims else None),
                "sessions": (mets[0].get("value") if len(mets) > 0 else None),
                "users": (mets[1].get("value") if len(mets) > 1 else None),
                "views": (mets[2].get("value") if len(mets) > 2 else None),
            }
        )
    totals = body.get("totals") or []
    row["records"] = channels[:20]
    row["website_visitors"] = None
    if totals and isinstance(totals[0], dict):
        mets = totals[0].get("metricValues") or []
        if len(mets) > 1:
            try:
                row["website_visitors"] = int(float(mets[1].get("value") or 0))
            except (TypeError, ValueError):
                row["website_visitors"] = mets[1].get("value")
    row["traffic_sources"] = channels[:20]
    row["status"] = "connected_readonly"
    row["hosted_runtime_ready"] = True
    row["operational"] = True
    row["retrieval_succeeded"] = True
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _gsc(
    access_token: str | None,
    *,
    organization_id: str | None,
    db: Session | None = None,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    row = _connector_shell("Google Search Console")
    site = _env("GSC_SITE_URL", "GOOGLE_SEARCH_CONSOLE_SITE_URL")
    env_refresh = _env("GOOGLE_SEARCH_CONSOLE_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN")
    org_refresh = _org_oauth_refresh(db, organization_id=organization_id, actor_user_id=actor_user_id)
    refresh = env_refresh or org_refresh
    row["scopes_required"] = list(_SCOPES_BY_CONNECTOR["search_console"])
    row["supported_actions"] = ["query_performance"]
    row["blocked_actions"] = ["submit_sitemap_without_approval", "write", "cross_org_credentials"]
    allowed, bind_err = _env_refresh_allowed_for_org(organization_id)
    using_org_oauth = bool(org_refresh) and not env_refresh
    row["credentials_configured"] = bool(
        site and (access_token or refresh) and _env("GOOGLE_CLIENT_ID") and (allowed or using_org_oauth)
    )
    if env_refresh and not allowed:
        row["status"] = "blocked_cross_account"
        row["failure"] = {"code": "cross_organization_credentials", "detail": bind_err}
        return row
    if not row["credentials_configured"]:
        row["failure"] = {
            "code": "missing_credentials",
            "missing": ["GSC_SITE_URL", "Connect Google or search-console refresh token", "NOVA_CI_GOOGLE_BOUND_ORG_ID (env tokens)"],
        }
        return row
    token = access_token
    err = None
    if not token:
        token, err = _refresh_access_token(
            refresh or "",
            db=db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
        )
    if not token:
        row["status"] = "auth_failed"
        row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
        return row
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=7)
    try:
        res = requests.post(
            f"https://www.googleapis.com/webmasters/v3/sites/{requests.utils.quote(site, safe='')}/searchAnalytics/query",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "startDate": start.isoformat(),
                "endDate": end.isoformat(),
                "dimensions": ["query"],
                "rowLimit": 25,
            },
            timeout=_TIMEOUT,
        )
    except requests.RequestException as exc:
        row["status"] = "api_failed"
        row["failure"] = {"code": "network_error", "detail": type(exc).__name__}
        return row
    if res.status_code >= 400:
        row["status"] = "api_failed"
        row["failure"] = {"code": "gsc_query_failed", "http_status": res.status_code, "detail": res.text[:200]}
        return row
    try:
        body = res.json()
    except ValueError:
        body = {}
    rows = []
    for item in body.get("rows") or []:
        keys = item.get("keys") or []
        rows.append(
            {
                "query": keys[0] if keys else None,
                "clicks": item.get("clicks"),
                "impressions": item.get("impressions"),
                "ctr": item.get("ctr"),
                "position": item.get("position"),
            }
        )
    row["records"] = rows
    row["status"] = "connected_readonly"
    row["hosted_runtime_ready"] = True
    row["operational"] = True
    row["retrieval_succeeded"] = True
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _gbp(access_token: str | None, *, organization_id: str | None) -> dict[str, Any]:
    row = _connector_shell("Google Business Profile API")
    account = _env("GBP_ACCOUNT_ID", "GOOGLE_BUSINESS_PROFILE_ACCOUNT_ID")
    refresh = _env("GOOGLE_BUSINESS_PROFILE_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN")
    row["scopes_required"] = list(_SCOPES_BY_CONNECTOR["business_profile"])
    row["supported_actions"] = ["list_locations_readonly"]
    row["blocked_actions"] = ["post_update", "reply_review", "edit_listing", "cross_org_credentials"]
    allowed, bind_err = _env_refresh_allowed_for_org(organization_id)
    row["credentials_configured"] = bool(account and (access_token or refresh) and _env("GOOGLE_CLIENT_ID") and allowed)
    row["notes"] = "Distinct from internal GaBusinessProfile rows."
    if refresh and not allowed:
        row["status"] = "blocked_cross_account"
        row["failure"] = {"code": "cross_organization_credentials", "detail": bind_err}
        return row
    if not row["credentials_configured"]:
        row["failure"] = {"code": "missing_credentials", "missing": ["GBP_ACCOUNT_ID", "refresh_token", "NOVA_CI_GOOGLE_BOUND_ORG_ID"]}
        return row
    token = access_token
    err = None
    if not token:
        token, err = _refresh_access_token(refresh)
    if not token:
        row["status"] = "auth_failed"
        row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
        return row
    acct = account if account.startswith("accounts/") else f"accounts/{account}"
    status, body, detail = _bearer_get(
        f"https://mybusinessbusinessinformation.googleapis.com/v1/{acct}/locations",
        token,
        {"readMask": "name,title,storefrontAddress,websiteUri", "pageSize": 20},
    )
    if status != 200:
        row["status"] = "api_failed"
        row["failure"] = {"code": "gbp_list_failed", "http_status": status or None, "detail": detail}
        return row
    locations = []
    for item in (body or {}).get("locations") or []:
        if not isinstance(item, dict):
            continue
        locations.append(
            {
                "name": item.get("name"),
                "title": item.get("title"),
                "website": item.get("websiteUri"),
            }
        )
    row["records"] = locations
    row["status"] = "connected_readonly"
    row["hosted_runtime_ready"] = True
    row["operational"] = True
    row["retrieval_succeeded"] = True
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _maps() -> dict[str, Any]:
    """Google Maps remains hard-disabled — no Places calls, no new spend."""
    row = _connector_shell("Google Maps / business discovery")
    row["supported_actions"] = []
    row["blocked_actions"] = ["places_search", "geocode", "maps_enabled_flag_ignored"]
    row["potential_charges"] = "none — Maps disabled in this release"
    row["credentials_configured"] = False
    row["status"] = "unconfigured"
    row["maps_enabled"] = False
    row["failure"] = {
        "code": "maps_hard_disabled",
        "detail": "Google Maps / Places retrieval is disabled. No API calls are made.",
    }
    return row


def _org_user_ids(db: Session, organization_id: str) -> set[str]:
    try:
        from app.db.models import User

        rows = db.query(User.id).filter(User.organization_id == organization_id).all()
        return {str(r[0]) for r in rows if r and r[0]}
    except Exception:
        return set()


def _account_meta_org(account: Any) -> str | None:
    raw = getattr(account, "meta_json", None)
    if not raw:
        return None
    try:
        meta = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return None
    if isinstance(meta, dict):
        value = meta.get("organization_id") or meta.get("org_id")
        return str(value) if value else None
    return None


def _integration_accounts(
    db: Session | None,
    *,
    service: str,
    organization_id: str | None,
    actor_user_id: str | None = None,
) -> list[Any]:
    if db is None or not organization_id:
        return []
    try:
        from app.db.models import IntegrationAccount

        org_users = _org_user_ids(db, organization_id)
        if not org_users:
            return []
        allowed_users = set(org_users)
        if actor_user_id and actor_user_id in org_users:
            # Prefer the acting owner account when present; still org-bound.
            candidate_users = {actor_user_id}
        else:
            candidate_users = allowed_users
        rows = (
            db.query(IntegrationAccount)
            .filter(
                IntegrationAccount.service == service,
                IntegrationAccount.user_id.in_(candidate_users),
            )
            .order_by(IntegrationAccount.updated_at.desc())
            .limit(20)
            .all()
        )
        safe: list[Any] = []
        for account in rows:
            meta_org = _account_meta_org(account)
            if meta_org and meta_org != organization_id:
                continue
            if str(account.user_id) not in allowed_users:
                continue
            safe.append(account)
        return safe[:5]
    except Exception:
        return []


def _token_expired(account: Any) -> bool:
    expires = getattr(account, "token_expires_at", None)
    if expires is None:
        return False
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return expires < datetime.now(timezone.utc)


def _calendar(
    db: Session | None,
    *,
    organization_id: str | None,
    actor_user_id: str | None,
) -> dict[str, Any]:
    row = _connector_shell("Google Calendar")
    row["scopes_required"] = list(_SCOPES_BY_CONNECTOR["calendar"])
    row["supported_actions"] = ["list_upcoming_events_readonly"]
    row["blocked_actions"] = ["autonomous_calendar_write_from_growth", "cross_org_credentials"]
    accounts = [
        a
        for a in _integration_accounts(
            db, service="calendar", organization_id=organization_id, actor_user_id=actor_user_id
        )
        if str(a.provider or "").lower() in {"gmail", "google"}
    ]
    row["credentials_configured"] = bool(accounts)
    if not accounts:
        refresh = _env("GOOGLE_CALENDAR_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN")
        allowed, bind_err = _env_refresh_allowed_for_org(organization_id)
        if refresh and not allowed:
            row["status"] = "blocked_cross_account"
            row["failure"] = {"code": "cross_organization_credentials", "detail": bind_err}
            return row
        if not refresh or not _env("GOOGLE_CLIENT_ID") or not allowed:
            row["status"] = "unconfigured"
            row["failure"] = {
                "code": "missing_integration",
            "detail": "Connect Google account from Master Workspace (calendar.readonly)",
        }
            return row
        token, err = _refresh_access_token(
            refresh,
            db=db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
        )
        if not token:
            row["status"] = "expired" if err else "auth_failed"
            row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
            return row
        return _calendar_fetch(row, token, account_email=None)
    account = accounts[0]
    if _token_expired(account) and not account.refresh_token:
        row["status"] = "expired"
        row["failure"] = {"code": "token_expired", "detail": "Calendar access token expired"}
        return row
    token = account.access_token
    if (not token or _token_expired(account)) and account.refresh_token:
        token, err = _refresh_access_token(
            account.refresh_token,
            db=db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
        )
        if not token:
            row["status"] = "expired"
            row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
            return row
        if token and db is not None:
            try:
                account.access_token = token
                account.updated_at = datetime.now(timezone.utc)
                db.commit()
            except Exception:
                db.rollback()
    if not token:
        row["status"] = "auth_failed"
        row["failure"] = {"code": "no_access_token"}
        return row
    return _calendar_fetch(row, token, account_email=account.account_email)


def _calendar_fetch(row: dict[str, Any], token: str, *, account_email: str | None) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    status, body, detail = _bearer_get(
        "https://www.googleapis.com/calendar/v3/calendars/primary/events",
        token,
        {
            "maxResults": 15,
            "singleEvents": "true",
            "orderBy": "startTime",
            "timeMin": now.isoformat(),
            "timeMax": (now + timedelta(days=14)).isoformat(),
        },
    )
    if status != 200:
        row["status"] = "api_failed"
        row["failure"] = {"code": "calendar_list_failed", "http_status": status or None, "detail": detail}
        return row
    events = []
    for item in (body or {}).get("items") or []:
        start = item.get("start") or {}
        events.append(
            {
                "id": item.get("id"),
                "summary": str(item.get("summary") or "")[:200],
                "start": start.get("dateTime") or start.get("date"),
                "status": item.get("status"),
            }
        )
    row["records"] = events
    row["account_email"] = account_email
    row["status"] = "connected_readonly"
    row["hosted_runtime_ready"] = True
    row["operational"] = True
    row["retrieval_succeeded"] = True
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _gmail(
    db: Session | None,
    *,
    organization_id: str | None,
    actor_user_id: str | None,
) -> dict[str, Any]:
    row = _connector_shell("Google business correspondence (Gmail OAuth)")
    row["scopes_required"] = list(_SCOPES_BY_CONNECTOR["gmail"])
    row["supported_actions"] = [
        "list_full_messages",
        "threads",
        "attachment_metadata",
        "historical_import",
        "correspondence_to_opportunity_linking",
    ]
    row["blocked_actions"] = [
        "unauthorized_send",
        "spam",
        "bulk_cold_outreach",
        "read_personal_or_healthcare_mailbox",
        "cross_org_credentials",
    ]
    accounts = [
        a
        for a in _integration_accounts(
            db, service="email", organization_id=organization_id, actor_user_id=actor_user_id
        )
        if str(a.provider or "").lower() == "gmail"
    ]
    authorized = _env("NOVA_GROWTH_AUTHORIZED_EMAIL", "NOVA_GROWTH_AUTHORIZED_INBOX")
    if authorized and accounts:
        matched = [a for a in accounts if str(a.account_email or "").lower() == authorized.lower()]
        if matched:
            accounts = matched
        else:
            row["status"] = "blocked_cross_account"
            row["credentials_configured"] = True
            row["failure"] = {
                "code": "inbox_not_authorized",
                "detail": "Org Gmail accounts do not match the authorized business inbox",
            }
            return row
    row["credentials_configured"] = bool(accounts)
    if not accounts:
        row["status"] = "unconfigured"
        row["failure"] = {
            "code": "missing_integration",
            "detail": "Owner must Connect Google (gmail.readonly) for the authorized business inbox",
        }
        return row
    account = accounts[0]
    email = str(account.account_email or "")
    if authorized and email and email.lower() != authorized.lower():
        row["status"] = "blocked_cross_account"
        row["failure"] = {
            "code": "inbox_not_authorized",
            "detail": "Connected Gmail is not the authorized business inbox",
        }
        return row
    if _token_expired(account) and not account.refresh_token:
        row["status"] = "expired"
        row["failure"] = {"code": "token_expired", "detail": "Gmail access token expired"}
        return row
    token = account.access_token
    if (not token or _token_expired(account)) and account.refresh_token:
        token, err = _refresh_access_token(
            account.refresh_token,
            db=db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
        )
        if not token:
            row["status"] = "expired"
            row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
            return row
        if token and db is not None:
            try:
                account.access_token = token
                account.updated_at = datetime.now(timezone.utc)
                db.commit()
            except Exception:
                db.rollback()
    if not token:
        row["status"] = "auth_failed"
        row["failure"] = {"code": "no_access_token"}
        return row
    try:
        from app.core.nova.central_intelligence.marketing_acquisition.correspondence import (
            retrieve_business_correspondence,
        )

        correspondence = retrieve_business_correspondence(
            db,
            organization_id=str(organization_id or ""),
            access_token=token,
            account_email=email or None,
            authorized_inbox=authorized or None,
            historical=True,
            limit=20,
        )
    except Exception as exc:  # noqa: BLE001
        row["status"] = "api_failed"
        row["failure"] = {"code": "gmail_correspondence_failed", "detail": type(exc).__name__}
        return row
    if not correspondence.get("authorized"):
        row["status"] = "blocked_cross_account"
        row["failure"] = {
            "code": (correspondence.get("authorization") or {}).get("code") or "mailbox_not_authorized",
            "detail": "Business mailbox authorization failed",
        }
        row["correspondence"] = correspondence
        return row
    if correspondence.get("retrieval_succeeded") is not True:
        row["status"] = "api_failed"
        row["failure"] = {"code": "correspondence_retrieval_incomplete"}
        row["correspondence"] = correspondence
        return row
    row["records"] = correspondence.get("messages") or []
    row["threads"] = correspondence.get("threads") or []
    row["correspondence"] = {
        "message_count": correspondence.get("message_count"),
        "historical_import": correspondence.get("historical_import"),
        "historical_import_verified": correspondence.get("historical_import_verified"),
        "attachments_supported": correspondence.get("attachments_supported"),
        "attachment_access": correspondence.get("attachment_access"),
        "complete_message_retrieval": correspondence.get("complete_message_retrieval"),
        "correspondence_to_opportunity_linking": correspondence.get("correspondence_to_opportunity_linking"),
        "personal_healthcare_separation": correspondence.get("personal_healthcare_separation"),
        "organization_isolation": correspondence.get("organization_isolation"),
        "authorization": correspondence.get("authorization"),
    }
    row["account_email"] = email or None
    row["retrieval_succeeded"] = True
    row["status"] = "connected_readonly"
    row["hosted_runtime_ready"] = True
    row["operational"] = True
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    row["live_email_send"] = False
    return row


def retrieve_google_ecosystem(
    db: Session | None = None,
    *,
    organization_id: str | None = None,
    actor_user_id: str | None = None,
    attempt_live: bool = True,
) -> dict[str, Any]:
    workflow = google_owner_authorization_workflow()
    shared_refresh = _env("GOOGLE_CI_REFRESH_TOKEN")
    shared_token = None
    shared_err = None
    allowed, bind_err = _env_refresh_allowed_for_org(organization_id)
    org_refresh = _org_oauth_refresh(db, organization_id=organization_id, actor_user_id=actor_user_id)
    if attempt_live and shared_refresh and _env("GOOGLE_CLIENT_ID"):
        if allowed:
            shared_token, shared_err = _refresh_access_token(
                shared_refresh,
                db=db,
                organization_id=organization_id,
                actor_user_id=actor_user_id,
            )
        else:
            shared_err = bind_err
    elif attempt_live and org_refresh and _env("GOOGLE_CLIENT_ID") and not shared_token:
        shared_token, shared_err = _refresh_access_token(
            org_refresh,
            db=db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
        )

    if not attempt_live:
        connectors = [
            _connector_shell("Google Drive"),
            _connector_shell("Google Analytics"),
            _connector_shell("Google Search Console"),
            _connector_shell("Google Business Profile API"),
            _connector_shell("Google Calendar"),
            _connector_shell("Google business correspondence (Gmail OAuth)"),
            _maps(),
        ]
    else:
        live_token = shared_token if (allowed or org_refresh) else None
        connectors = [
            _drive(
                live_token,
                organization_id=organization_id,
                db=db,
                actor_user_id=actor_user_id,
            ),
            _ga4(
                live_token,
                organization_id=organization_id,
                db=db,
                actor_user_id=actor_user_id,
            ),
            _gsc(
                live_token,
                organization_id=organization_id,
                db=db,
                actor_user_id=actor_user_id,
            ),
            _gbp(shared_token if allowed else None, organization_id=organization_id),
            _calendar(db, organization_id=organization_id, actor_user_id=actor_user_id),
            _gmail(db, organization_id=organization_id, actor_user_id=actor_user_id),
            _maps(),
        ]
    public = _connector_shell("Google Search / permitted research")
    public["status"] = "permitted_public_research_via_existing_discovery"
    public["hosted_runtime_ready"] = True
    public["operational"] = True
    public["credentials_configured"] = True
    public["supported_actions"] = ["work_revenue_public_feeds", "growth_public_sources"]
    public["blocked_actions"] = ["unauthorized_scraping", "bypass_robots", "paid_ads_without_approval"]
    public["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()

    operational = [c for c in connectors if c.get("operational")]
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "organization_id": organization_id,
        "connectors": [public] + connectors,
        "operational_count": len(operational) + 1,
        "shared_oauth_refresh_configured": bool(shared_refresh or org_refresh),
        "shared_oauth_refresh_ok": bool(shared_token) if (shared_refresh and allowed) or org_refresh else False,
        "shared_oauth_error": shared_err if (shared_refresh or org_refresh) else None,
        "org_bound_env_tokens": allowed,
        "org_bound_oauth_connected": bool(org_refresh),
        "owner_authorization_workflow": workflow,
        "maps_enabled": False,
        "service_account_json_supported": bool(_env("GOOGLE_ANALYTICS_CREDENTIALS_JSON")),
        "note": "Unconfigured connectors are never reported as operational. Cross-org credentials are refused.",
    }
