"""Google ecosystem read-only connectors for Marketing Acquisition.

Uses owner-authorized OAuth refresh tokens from env or IntegrationAccount.
Never returns access/refresh tokens in payloads. Does not enable paid APIs
or Maps calls that would incur new spend without explicit GOOGLE_MAPS_READ_ENABLED=true.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from sqlalchemy.orm import Session

_TIMEOUT = 20

_CI_SCOPES = (
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/business.manage",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/userinfo.email",
)


def google_owner_authorization_workflow() -> dict[str, Any]:
    redirect = (
        str(os.getenv("GOOGLE_CI_REDIRECT_URI") or "").strip()
        or str(os.getenv("GOOGLE_DRIVE_REDIRECT_URI") or "").strip()
        or "https://<growth-ci-host>/api/ecosystem/oauth/callback"
    )
    return {
        "title": "Owner Google authorization for Central Intelligence",
        "security": [
            "Store tokens only in Render env or platform_integrations — never in git, logs, or dashboard JSON",
            "Use a dedicated business Google account; do not connect personal or healthcare Gmail/Drive",
            "Prefer least-privilege readonly scopes; publishing and send remain separately gated",
        ],
        "required_env_oauth_app": ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"],
        "required_env_per_service": {
            "drive": ["GOOGLE_DRIVE_REFRESH_TOKEN", "GOOGLE_DRIVE_FOLDER_ID"],
            "ga4": ["GA4_PROPERTY_ID", "GOOGLE_ANALYTICS_REFRESH_TOKEN or shared GOOGLE_CI_REFRESH_TOKEN"],
            "search_console": ["GSC_SITE_URL", "GOOGLE_SEARCH_CONSOLE_REFRESH_TOKEN or shared GOOGLE_CI_REFRESH_TOKEN"],
            "business_profile": ["GBP_ACCOUNT_ID", "GOOGLE_BUSINESS_PROFILE_REFRESH_TOKEN or shared token"],
            "calendar": "Existing ecosystem calendar OAuth via /api/ecosystem/calendar/connect",
            "gmail": "Existing ecosystem email OAuth via /api/ecosystem/email/connect (read only for CI)",
            "maps": ["GOOGLE_MAPS_API_KEY or GOOGLE_PLACES_API_KEY", "GOOGLE_MAPS_READ_ENABLED=true"],
        },
        "owner_steps": [
            "1. Confirm Google Cloud OAuth client (Web) with authorized redirect URI: " + redirect,
            "2. Enable APIs: Google Drive, Google Analytics Data API, Search Console API, "
            "Business Profile API, Calendar API, Gmail API. Do not enable billing-only Maps until cost-approved.",
            "3. Complete OAuth consent for a dedicated business account with scopes: " + " ".join(_CI_SCOPES),
            "4. Place refresh token(s) in Render env (GOOGLE_CI_REFRESH_TOKEN and/or service-specific vars).",
            "5. Set GA4_PROPERTY_ID, GSC_SITE_URL, GOOGLE_DRIVE_FOLDER_ID (business marketing folder only), GBP_ACCOUNT_ID.",
            "6. For Calendar/Gmail reuse ecosystem connect flows; CI reads IntegrationAccount without exposing tokens.",
            "7. Maps research stays off unless GOOGLE_MAPS_READ_ENABLED=true after owner cost approval.",
            "8. Trigger POST /api/nova/central-intelligence/marketing-acquisition/sync to verify live retrieval.",
        ],
        "scopes": list(_CI_SCOPES),
        "blocked": ["token_echo", "personal_drive_scan", "healthcare_mailbox", "maps_without_cost_approval", "gmail_send"],
        "new_expenses": False,
    }


def _env(*names: str) -> str:
    for name in names:
        value = str(os.getenv(name) or "").strip()
        if value:
            return value
    return ""


def _refresh_access_token(refresh_token: str) -> tuple[str | None, str | None]:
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
        return None, f"token_refresh_http_{res.status_code}"
    try:
        body = res.json()
    except ValueError:
        return None, "token_refresh_invalid_json"
    token = str(body.get("access_token") or "").strip()
    if not token:
        return None, "token_refresh_empty"
    return token, None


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


def _drive(access_token: str | None) -> dict[str, Any]:
    row = _connector_shell("Google Drive")
    folder = _env("GOOGLE_DRIVE_FOLDER_ID")
    refresh = _env("GOOGLE_DRIVE_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN")
    row["credential_env_present"] = [n for n in ("GOOGLE_DRIVE_FOLDER_ID", "GOOGLE_DRIVE_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN", "GOOGLE_CLIENT_ID") if _env(n)]
    row["supported_actions"] = ["list_folder_metadata"]
    row["blocked_actions"] = ["import_personal_files", "import_healthcare_records", "broad_drive_scan", "write"]
    row["credentials_configured"] = bool(folder and (access_token or refresh) and _env("GOOGLE_CLIENT_ID"))
    if not row["credentials_configured"]:
        row["failure"] = {"code": "missing_credentials", "missing": ["GOOGLE_DRIVE_FOLDER_ID", "GOOGLE_DRIVE_REFRESH_TOKEN or GOOGLE_CI_REFRESH_TOKEN"]}
        return row
    token = access_token
    err = None
    if not token:
        token, err = _refresh_access_token(refresh)
    if not token:
        row["status"] = "auth_failed"
        row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
        return row
    status, body, detail = _bearer_get(
        "https://www.googleapis.com/drive/v3/files",
        token,
        {
            "q": f"'{folder}' in parents and trashed=false",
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
    row["folder_id_configured"] = True
    row["status"] = "connected_readonly"
    row["hosted_runtime_ready"] = True
    row["operational"] = True
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _ga4(access_token: str | None) -> dict[str, Any]:
    row = _connector_shell("Google Analytics")
    property_id = _env("GA4_PROPERTY_ID")
    refresh = _env("GOOGLE_ANALYTICS_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN", "GA4_REFRESH_TOKEN")
    row["supported_actions"] = ["run_report_sessions"]
    row["blocked_actions"] = ["attribute_revenue_without_verified_source", "write"]
    row["credentials_configured"] = bool(property_id and (access_token or refresh) and _env("GOOGLE_CLIENT_ID"))
    if not row["credentials_configured"]:
        row["failure"] = {"code": "missing_credentials", "missing": ["GA4_PROPERTY_ID", "GOOGLE_ANALYTICS_REFRESH_TOKEN or GOOGLE_CI_REFRESH_TOKEN"]}
        return row
    token = access_token
    err = None
    if not token:
        token, err = _refresh_access_token(refresh)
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
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _gsc(access_token: str | None) -> dict[str, Any]:
    row = _connector_shell("Google Search Console")
    site = _env("GSC_SITE_URL", "GOOGLE_SEARCH_CONSOLE_SITE_URL")
    refresh = _env("GOOGLE_SEARCH_CONSOLE_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN")
    row["supported_actions"] = ["query_performance"]
    row["blocked_actions"] = ["submit_sitemap_without_approval", "write"]
    row["credentials_configured"] = bool(site and (access_token or refresh) and _env("GOOGLE_CLIENT_ID"))
    if not row["credentials_configured"]:
        row["failure"] = {"code": "missing_credentials", "missing": ["GSC_SITE_URL", "refresh_token"]}
        return row
    token = access_token
    err = None
    if not token:
        token, err = _refresh_access_token(refresh)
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
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _gbp(access_token: str | None) -> dict[str, Any]:
    row = _connector_shell("Google Business Profile API")
    account = _env("GBP_ACCOUNT_ID", "GOOGLE_BUSINESS_PROFILE_ACCOUNT_ID")
    refresh = _env("GOOGLE_BUSINESS_PROFILE_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN")
    row["supported_actions"] = ["list_locations_readonly"]
    row["blocked_actions"] = ["post_update", "reply_review", "edit_listing"]
    row["credentials_configured"] = bool(account and (access_token or refresh) and _env("GOOGLE_CLIENT_ID"))
    row["notes"] = "Distinct from internal GaBusinessProfile rows."
    if not row["credentials_configured"]:
        row["failure"] = {"code": "missing_credentials", "missing": ["GBP_ACCOUNT_ID", "refresh_token"]}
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
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _maps() -> dict[str, Any]:
    row = _connector_shell("Google Maps / business discovery")
    key = _env("GOOGLE_MAPS_API_KEY", "GOOGLE_PLACES_API_KEY")
    enabled = str(os.getenv("GOOGLE_MAPS_READ_ENABLED") or "").strip().lower() in {"1", "true", "yes"}
    row["supported_actions"] = ["places_text_search_readonly"] if enabled else []
    row["blocked_actions"] = ["places_search_without_cost_approval", "geocode_bulk"]
    row["potential_charges"] = "Maps Platform billing may apply — owner cost approval required"
    row["credentials_configured"] = bool(key)
    if not key:
        row["failure"] = {"code": "missing_credentials", "missing": ["GOOGLE_MAPS_API_KEY"]}
        return row
    if not enabled:
        row["status"] = "configured_cost_gated"
        row["failure"] = {
            "code": "maps_read_disabled",
            "detail": "Set GOOGLE_MAPS_READ_ENABLED=true only after owner cost approval",
        }
        return row
    query = _env("GOOGLE_MAPS_BUSINESS_QUERY") or "AMICOR"
    try:
        res = requests.get(
            "https://maps.googleapis.com/maps/api/place/textsearch/json",
            params={"query": query, "key": key},
            timeout=_TIMEOUT,
        )
    except requests.RequestException as exc:
        row["status"] = "api_failed"
        row["failure"] = {"code": "network_error", "detail": type(exc).__name__}
        return row
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code >= 400 or body.get("status") not in {"OK", "ZERO_RESULTS"}:
        row["status"] = "api_failed"
        row["failure"] = {
            "code": "places_failed",
            "http_status": res.status_code,
            "detail": str(body.get("status") or body.get("error_message") or "")[:200],
        }
        return row
    results = []
    for item in body.get("results") or []:
        results.append(
            {
                "name": item.get("name"),
                "place_id": item.get("place_id"),
                "address": item.get("formatted_address"),
                "rating": item.get("rating"),
            }
        )
    row["records"] = results[:15]
    row["status"] = "connected_readonly"
    row["hosted_runtime_ready"] = True
    row["operational"] = True
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _integration_accounts(db: Session | None, *, service: str) -> list[Any]:
    if db is None:
        return []
    try:
        from app.db.models import IntegrationAccount

        return (
            db.query(IntegrationAccount)
            .filter(IntegrationAccount.service == service)
            .order_by(IntegrationAccount.updated_at.desc())
            .limit(5)
            .all()
        )
    except Exception:
        return []


def _calendar(db: Session | None) -> dict[str, Any]:
    row = _connector_shell("Google Calendar")
    row["supported_actions"] = ["list_upcoming_events_readonly"]
    row["blocked_actions"] = ["autonomous_calendar_write_from_growth"]
    accounts = [a for a in _integration_accounts(db, service="calendar") if str(a.provider or "").lower() in {"gmail", "google"}]
    row["credentials_configured"] = bool(accounts) or bool(_env("GOOGLE_CLIENT_ID", "GOOGLE_CALENDAR_REFRESH_TOKEN"))
    if not accounts:
        # Env-only refresh path
        refresh = _env("GOOGLE_CALENDAR_REFRESH_TOKEN", "GOOGLE_CI_REFRESH_TOKEN")
        if not refresh or not _env("GOOGLE_CLIENT_ID"):
            row["status"] = "unconfigured"
            row["failure"] = {
                "code": "missing_integration",
                "detail": "Connect via /api/ecosystem/calendar/connect or set GOOGLE_CALENDAR_REFRESH_TOKEN",
            }
            return row
        token, err = _refresh_access_token(refresh)
        if not token:
            row["status"] = "auth_failed"
            row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
            return row
        return _calendar_fetch(row, token, account_email=None)
    account = accounts[0]
    token = account.access_token
    if not token and account.refresh_token:
        token, err = _refresh_access_token(account.refresh_token)
        if not token:
            row["status"] = "auth_failed"
            row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
            return row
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
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    return row


def _gmail(db: Session | None) -> dict[str, Any]:
    row = _connector_shell("Google business correspondence (Gmail OAuth)")
    row["supported_actions"] = ["list_inbox_metadata_readonly"]
    row["blocked_actions"] = ["unauthorized_send", "spam", "bulk_cold_outreach", "read_personal_or_healthcare_mailbox"]
    accounts = [a for a in _integration_accounts(db, service="email") if str(a.provider or "").lower() == "gmail"]
    # Prefer authorized business inbox env if set.
    authorized = _env("NOVA_GROWTH_AUTHORIZED_EMAIL", "NOVA_GROWTH_AUTHORIZED_INBOX")
    if authorized and accounts:
        matched = [a for a in accounts if str(a.account_email or "").lower() == authorized.lower()]
        if matched:
            accounts = matched
    row["credentials_configured"] = bool(accounts)
    if not accounts:
        row["status"] = "unconfigured"
        row["failure"] = {
            "code": "missing_integration",
            "detail": "Owner must connect business Gmail via ecosystem email OAuth",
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
    token = account.access_token
    if not token and account.refresh_token:
        token, err = _refresh_access_token(account.refresh_token)
        if not token:
            row["status"] = "auth_failed"
            row["failure"] = {"code": "oauth_refresh_failed", "detail": err}
            return row
    if not token:
        row["status"] = "auth_failed"
        row["failure"] = {"code": "no_access_token"}
        return row
    try:
        from app.ecosystem import _gmail_inbox

        messages = list(_gmail_inbox(token, 12) or [])
    except Exception as exc:  # noqa: BLE001
        row["status"] = "api_failed"
        row["failure"] = {"code": "gmail_inbox_failed", "detail": type(exc).__name__}
        return row
    # Metadata only — strip bodies if present.
    safe = []
    for msg in messages[:12]:
        if not isinstance(msg, dict):
            continue
        safe.append(
            {
                "id": msg.get("id") or msg.get("external_message_id"),
                "subject": str(msg.get("subject") or "")[:200],
                "from": str(msg.get("from") or msg.get("from_email") or "")[:200],
                "date": msg.get("date") or msg.get("received_at"),
                "unread": msg.get("unread"),
            }
        )
    row["records"] = safe
    row["account_email"] = email or None
    row["status"] = "connected_readonly"
    row["hosted_runtime_ready"] = True
    row["operational"] = True
    row["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    row["live_email_send"] = False
    return row


def retrieve_google_ecosystem(
    db: Session | None = None,
    *,
    attempt_live: bool = True,
) -> dict[str, Any]:
    workflow = google_owner_authorization_workflow()
    shared_refresh = _env("GOOGLE_CI_REFRESH_TOKEN")
    shared_token = None
    shared_err = None
    if attempt_live and shared_refresh and _env("GOOGLE_CLIENT_ID"):
        shared_token, shared_err = _refresh_access_token(shared_refresh)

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
        connectors = [
            _drive(shared_token),
            _ga4(shared_token),
            _gsc(shared_token),
            _gbp(shared_token),
            _calendar(db),
            _gmail(db),
            _maps(),
        ]
    # Always include permitted public research row (no secrets).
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
        "connectors": [public] + connectors,
        "operational_count": len(operational) + 1,
        "shared_oauth_refresh_configured": bool(shared_refresh),
        "shared_oauth_refresh_ok": bool(shared_token) if shared_refresh else None,
        "shared_oauth_error": shared_err if shared_refresh and not shared_token else None,
        "owner_authorization_workflow": workflow,
        "service_account_json_supported": bool(_env("GOOGLE_ANALYTICS_CREDENTIALS_JSON")),
        "note": "Unconfigured connectors are never reported as operational.",
    }
