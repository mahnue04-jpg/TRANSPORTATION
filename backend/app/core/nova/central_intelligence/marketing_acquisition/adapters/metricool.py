"""Metricool official API — read-only brand and analytics retrieval.

Requires Advanced/Custom Metricool plan with API access.
Credentials: METRICOOL_API_TOKEN (or METRICOOL_USER_TOKEN), METRICOOL_USER_ID,
and optionally METRICOOL_BLOG_ID (discovered via simpleProfiles when omitted).
Never logs or returns the token value.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

_BASE = "https://app.metricool.com/api"
_TIMEOUT = 20
_SOCIAL_NETWORK_KEYS = (
    "facebook",
    "instagram",
    "tiktok",
    "youtube",
    "pinterest",
    "linkedin",
    "twitter",
    "threads",
    "gbp",
    "googleMyBusiness",
)


def _token() -> str:
    return (
        str(os.getenv("METRICOOL_API_TOKEN") or "").strip()
        or str(os.getenv("METRICOOL_USER_TOKEN") or "").strip()
    )


def _user_id() -> str:
    return str(os.getenv("METRICOOL_USER_ID") or os.getenv("METRICOOL_USERID") or "").strip()


def _blog_id() -> str:
    return str(os.getenv("METRICOOL_BLOG_ID") or os.getenv("METRICOOL_BLOGID") or "").strip()


def credential_requirements() -> dict[str, Any]:
    return {
        "required_env": ["METRICOOL_API_TOKEN", "METRICOOL_USER_ID"],
        "optional_env": ["METRICOOL_BLOG_ID", "METRICOOL_USER_TOKEN"],
        "header": "X-Mc-Auth",
        "subscription": "Advanced or Custom plan required for API access; Free/Starter lack API",
        "owner_steps": [
            "Open Metricool → Account Settings → API",
            "Copy API token into Render env as METRICOOL_API_TOKEN (never commit)",
            "Copy userId from brand URL (?userId=) into METRICOOL_USER_ID",
            "Optionally set METRICOOL_BLOG_ID from brand URL (?blogId=) or leave blank to discover via simpleProfiles",
            "Confirm Facebook, Instagram, TikTok, YouTube, and Pinterest are connected inside Metricool for that brand",
        ],
        "supported_operations": [
            "list_brands",
            "read_brand_networks",
            "read_analytics_timelines",
            "read_inbox_summary",
        ],
        "blocked_operations": ["schedule_post", "publish", "boost", "delete_remote"],
        "potential_charges": "Metricool subscription is separate; API use does not create new Nova charges",
    }


def _headers(token: str) -> dict[str, str]:
    return {"X-Mc-Auth": token, "Accept": "application/json"}


def _get(path: str, token: str, params: dict[str, Any]) -> tuple[int, Any, str]:
    url = f"{_BASE}{path}"
    try:
        res = requests.get(url, headers=_headers(token), params=params, timeout=_TIMEOUT)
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
            detail = str(body.get("message") or body.get("error") or detail)[:200]
        elif isinstance(body, str):
            detail = body[:200]
    return res.status_code, body, detail


def _extract_networks(profile: dict[str, Any]) -> list[dict[str, Any]]:
    networks: list[dict[str, Any]] = []
    raw = profile.get("networks") or profile.get("networkList") or profile.get("socialNetworks") or []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                name = str(item.get("network") or item.get("name") or item.get("type") or "").strip()
                if name:
                    networks.append(
                        {
                            "network": name,
                            "connected": item.get("connected", True) is not False,
                            "account": str(item.get("username") or item.get("name") or "")[:80] or None,
                        }
                    )
            elif isinstance(item, str) and item.strip():
                networks.append({"network": item.strip(), "connected": True, "account": None})
    for key in _SOCIAL_NETWORK_KEYS:
        blob = profile.get(key)
        if isinstance(blob, dict) and (blob.get("id") or blob.get("username") or blob.get("name")):
            networks.append(
                {
                    "network": key,
                    "connected": True,
                    "account": str(blob.get("username") or blob.get("name") or blob.get("id") or "")[:80],
                }
            )
        elif blob is True:
            networks.append({"network": key, "connected": True, "account": None})
    # Dedupe by network name (case-insensitive).
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for row in networks:
        key = str(row.get("network") or "").lower()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique


def retrieve_metricool(*, attempt_live: bool = True) -> dict[str, Any]:
    """Attempt a real Metricool read. Env presence alone never marks operational."""
    token = _token()
    user_id = _user_id()
    blog_id = _blog_id()
    req = credential_requirements()
    base: dict[str, Any] = {
        "platform": "Metricool",
        "category": "scheduler",
        "attempted_at_utc": datetime.now(timezone.utc).isoformat(),
        "credentials_configured": bool(token and user_id),
        "token_present": bool(token),
        "user_id_present": bool(user_id),
        "blog_id_present": bool(blog_id),
        "hosted_runtime_ready": False,
        "operational": False,
        "status": "absent",
        "subscription_limitation": req["subscription"],
        "credential_requirements": req,
        "supported_actions": list(req["supported_operations"]),
        "blocked_actions": list(req["blocked_operations"]),
        "brands": [],
        "connected_networks": [],
        "analytics": None,
        "last_successful_sync_utc": None,
        "failure": None,
        "potential_charges": req["potential_charges"],
        "external_publishing_enabled": False,
    }
    if not token or not user_id:
        missing = []
        if not token:
            missing.append("METRICOOL_API_TOKEN")
        if not user_id:
            missing.append("METRICOOL_USER_ID")
        base["status"] = "unconfigured"
        base["failure"] = {"code": "missing_credentials", "missing": missing}
        return base
    if not attempt_live:
        base["status"] = "configured_not_probed"
        return base

    params: dict[str, Any] = {"userId": user_id}
    if blog_id:
        params["blogId"] = blog_id
    # Entitlement probe without purchasing: API access exists only on Advanced/Custom.
    usage_status, usage_body, usage_detail = _get(
        f"/v2/settings/users/{user_id}/api-usage-stats",
        token,
        {
            "userId": user_id,
            **({"blogId": blog_id} if blog_id else {}),
            "from": (datetime.now(timezone.utc).date() - timedelta(days=7)).isoformat(),
            "to": datetime.now(timezone.utc).date().isoformat(),
            "aggregation": "day",
        },
    )
    entitlement: dict[str, Any] = {
        "probed": True,
        "purchase_attempted": False,
        "advanced_or_custom_required": True,
        "usage_stats_http_status": usage_status or None,
        "usage_stats_detail": usage_detail or None,
    }
    if usage_status in {401, 403} or (
        isinstance(usage_detail, str)
        and any(hint in usage_detail.lower() for hint in ("plan", "subscription", "upgrade", "not allowed", "forbidden"))
    ):
        entitlement["api_entitled"] = False
        entitlement["likely_plan_block"] = True
    elif usage_status == 200:
        entitlement["api_entitled"] = True
        entitlement["likely_plan_block"] = False
        if isinstance(usage_body, dict):
            entitlement["usage_keys"] = sorted(str(k) for k in usage_body.keys())[:20]
    else:
        entitlement["api_entitled"] = None
        entitlement["likely_plan_block"] = None
    base["entitlement_probe"] = entitlement

    status, body, detail = _get("/admin/simpleProfiles", token, params)
    if status != 200:
        plan_blocked = status in {401, 403} or entitlement.get("likely_plan_block") is True
        base["status"] = "plan_insufficient" if plan_blocked else "auth_or_api_failed"
        base["failure"] = {
            "code": "entitlement_denied" if plan_blocked else "simpleProfiles_failed",
            "http_status": status or None,
            "detail": detail or "non_200",
            "hint": (
                "Metricool API requires Advanced or Custom plan. Free/Starter are not entitled. "
                "No subscription was purchased by Nova — owner must decide commercially."
            ),
            "purchase_attempted": False,
        }
        return base

    brands: list[dict[str, Any]] = []
    rows = body if isinstance(body, list) else (body.get("data") if isinstance(body, dict) else None) or []
    if isinstance(rows, dict):
        rows = rows.get("profiles") or rows.get("brands") or []
    if not isinstance(rows, list):
        rows = []
    for row in rows[:25]:
        if not isinstance(row, dict):
            continue
        bid = str(row.get("id") or row.get("blogId") or row.get("blog_id") or "").strip()
        brands.append(
            {
                "blog_id": bid or None,
                "label": str(row.get("label") or row.get("title") or row.get("name") or "")[:120] or None,
                "networks": _extract_networks(row),
            }
        )
    base["brands"] = brands
    selected_blog = blog_id or next((b["blog_id"] for b in brands if b.get("blog_id")), None)
    networks: list[dict[str, Any]] = []
    for brand in brands:
        if selected_blog and brand.get("blog_id") and brand["blog_id"] != selected_blog:
            continue
        networks.extend(brand.get("networks") or [])
    # Dedupe networks
    seen_n: set[str] = set()
    unique_n: list[dict[str, Any]] = []
    for n in networks:
        key = str(n.get("network") or "").lower()
        if key and key not in seen_n:
            seen_n.add(key)
            unique_n.append(n)
    base["connected_networks"] = unique_n

    analytics: dict[str, Any] | None = None
    if selected_blog:
        end = datetime.now(timezone.utc).date()
        start = end - timedelta(days=7)
        a_status, a_body, a_detail = _get(
            "/v2/analytics/timelines",
            token,
            {
                "userId": user_id,
                "blogId": selected_blog,
                "from": start.isoformat(),
                "to": end.isoformat(),
            },
        )
        if a_status == 200:
            # Keep only high-level counts — never raw tokens.
            summary_keys = ("facebook", "instagram", "tiktok", "youtube", "pinterest", "networks", "data")
            trimmed: dict[str, Any] = {"http_status": 200, "period_days": 7}
            if isinstance(a_body, dict):
                for key in summary_keys:
                    if key in a_body:
                        trimmed[key] = a_body.get(key)
                trimmed["keys_present"] = sorted(str(k) for k in a_body.keys())[:40]
            elif a_body is not None:
                trimmed["payload_type"] = type(a_body).__name__
            analytics = trimmed
        else:
            analytics = {
                "http_status": a_status or None,
                "available": False,
                "detail": a_detail or "timelines_unavailable",
            }
    base["analytics"] = analytics
    base["blog_id_used"] = selected_blog
    base["hosted_runtime_ready"] = True
    base["operational"] = True
    base["retrieval_succeeded"] = True
    base["status"] = "connected_readonly"
    base["last_successful_sync_utc"] = datetime.now(timezone.utc).isoformat()
    base["failure"] = None
    return base
