"""Owner product directory with separate commercial availability and connection health.

Never fabricates REACHABLE health or treats illustrative KPI values as live metrics.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener, HTTPRedirectHandler

HEALTH = frozenset({"UNKNOWN", "REACHABLE", "UNREACHABLE", "NOT_APPLICABLE", "CHECK_DISABLED"})


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Commercial facts only. Sales flags stay false unless a verified live checkout exists.
CATALOG = (
    {
        "id": "voiceledger-personal",
        "name": "VoiceLedger Personal",
        "commercial_availability": "free preview · $39 edition listed · sales disabled",
        "commercial_sales_enabled": False,
        "public_href": "https://voiceledger-pro-staging-v15.onrender.com/",
        "workspace_anchor": "#module-voiceledger-personal",
        "health_url": "https://voiceledger-pro-staging-v15.onrender.com/",
        "notes": "Browser-local ledger. Live sales disabled.",
    },
    {
        "id": "voiceledger-business",
        "name": "VoiceLedger Business",
        "commercial_availability": "free preview · $39 edition listed · sales disabled",
        "commercial_sales_enabled": False,
        "public_href": "https://voiceledger-pro-staging-v15.onrender.com/",
        "workspace_anchor": "#module-voiceledger-business",
        "health_url": "https://voiceledger-pro-staging-v15.onrender.com/",
        "notes": "Same hosted preview surface; paid delivery not enabled.",
    },
    {
        "id": "nova-operations-agent",
        "name": "Operations Agent",
        "commercial_availability": "paid plans available",
        "commercial_sales_enabled": True,
        "public_href": "https://getamicor.com/nova-operations/",
        "workspace_anchor": "#module-operations",
        "health_url": "https://getamicor.com/nova-operations/",
        "notes": "Commercial catalog claims paid plans; connection health is separate.",
    },
    {
        "id": "nova-growth-agent",
        "name": "Growth Agent",
        "commercial_availability": "development staging",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/nova-growth/",
        "workspace_anchor": "#module-growth",
        "health_url": "https://getamicor.com/nova-growth/",
        "notes": "Not customer-live; outreach disabled.",
    },
    {
        "id": "work-revenue",
        "name": "Work & Revenue",
        "commercial_availability": "early access",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/work-revenue/",
        "workspace_anchor": "#central-owner",
        "health_url": "https://getamicor.com/work-revenue/",
        "notes": "Owner-confirmed revenue only.",
    },
    {
        "id": "nova-creative-studio",
        "name": "Creative Studio",
        "commercial_availability": "supervised release",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/nova-create/",
        "workspace_anchor": "#module-creative",
        "health_url": "https://getamicor.com/nova-create/",
        "notes": "Rendering/export still gated.",
    },
    {
        "id": "cfss-budget-copilot",
        "name": "CFSS Budget Co-Pilot",
        "commercial_availability": "fictional-data preview",
        "commercial_sales_enabled": False,
        "public_href": "https://deploy-preview-564--grand-beignet-6447ea.netlify.app/cfss-copilot/",
        "workspace_anchor": "#module-cfss",
        "health_url": "https://deploy-preview-564--grand-beignet-6447ea.netlify.app/cfss-copilot/",
        "notes": "No participant data; program review pending.",
    },
    {
        "id": "ai-receptionist",
        "name": "AI Receptionist",
        "commercial_availability": "not customer-live",
        "commercial_sales_enabled": False,
        "public_href": None,
        "workspace_anchor": "#module-receptionist",
        "health_url": None,
        "notes": "Simulator/intake readiness only.",
    },
    {
        "id": "nova-snap",
        "name": "Nova Snap",
        "commercial_availability": "coming soon",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/nova-snap/",
        "workspace_anchor": "#module-snap",
        "health_url": "https://getamicor.com/nova-snap/",
        "notes": "Calling not enabled.",
    },
    {
        "id": "nova-today",
        "name": "Nova Today",
        "commercial_availability": "early access",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/nova-today/",
        "workspace_anchor": "#module-today",
        "health_url": "https://getamicor.com/nova-today/",
        "notes": "Signed-in operator center.",
    },
    {
        "id": "nova-casting",
        "name": "Nova Casting & Auditions",
        "commercial_availability": "sandbox preview",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/early-access/?product=Nova%20Casting%20%26%20Auditions",
        "workspace_anchor": "#module-casting",
        "health_url": None,
        "notes": "Public intake disabled.",
    },
    {
        "id": "ask-nova",
        "name": "Ask Nova",
        "commercial_availability": "account access",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/ask-nova/",
        "workspace_anchor": "#workspace-command",
        "health_url": "https://getamicor.com/ask-nova/",
        "notes": "Sign-in required.",
    },
    {
        "id": "amicor-health",
        "name": "AMICOR Health",
        "commercial_availability": "in development",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/health/",
        "workspace_anchor": "#module-health",
        "health_url": None,
        "notes": "No public rides.",
    },
    {
        "id": "amicor-delivery",
        "name": "AMICOR Delivery",
        "commercial_availability": "in development",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/deliver/",
        "workspace_anchor": "#module-delivery",
        "health_url": None,
        "notes": "Ops surfaces frozen; catalog only.",
    },
    {
        "id": "farm-app",
        "name": "AMICOR Farm App",
        "commercial_availability": "coming soon",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/farm-app/",
        "workspace_anchor": "#module-farm",
        "health_url": None,
        "notes": "Concept only.",
    },
    {
        "id": "home-hub",
        "name": "Home Hub",
        "commercial_availability": "future hardware · not for sale",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/home-hub/",
        "workspace_anchor": "#module-home",
        "health_url": None,
        "notes": "Hardware not for sale.",
    },
    {
        "id": "lifesaver",
        "name": "Lifesaver AI Care Cloud",
        "commercial_availability": "in development",
        "commercial_sales_enabled": False,
        "public_href": "https://getamicor.com/lifesaver/",
        "workspace_anchor": "#module-lifesaver",
        "health_url": None,
        "notes": "Not a medical device.",
    },
    {
        "id": "wealth-intelligence",
        "name": "Wealth Intelligence",
        "commercial_availability": "planned",
        "commercial_sales_enabled": False,
        "public_href": None,
        "workspace_anchor": "#module-wealth",
        "health_url": None,
        "notes": "Planned integration.",
    },
    {
        "id": "global-visibility",
        "name": "Global Visibility",
        "commercial_availability": "planned",
        "commercial_sales_enabled": False,
        "public_href": None,
        "workspace_anchor": "#enterprise-global",
        "health_url": None,
        "notes": "Live locale metrics not connected.",
    },
    {
        "id": "nova-scheduler",
        "name": "Nova Scheduler",
        "commercial_availability": "staging controls",
        "commercial_sales_enabled": False,
        "public_href": None,
        "workspace_anchor": "#owner-ops-scheduler",
        "health_url": None,
        "notes": "Controls only; no unauthorized dispatch.",
    },
)

ALLOWLISTED_HEALTH_URLS = frozenset(
    row["health_url"] for row in CATALOG if row.get("health_url")
)

VOICELEDGER_PRODUCT_IDS = frozenset({"voiceledger-personal", "voiceledger-business"})
CHECKOUT_EVIDENCE_VALUES = frozenset({"verified", "absent", "unknown"})


def voiceledger_checkout_evidence() -> str:
    raw = (os.getenv("NOVA_VOICELEDGER_CHECKOUT_EVIDENCE") or "unknown").strip().lower()
    if raw == "absent":
        return "absent"
    if raw == "verified":
        return "verified"
    return "unknown"


def apply_voiceledger_checkout_evidence(row: dict) -> dict:
    if row["id"] not in VOICELEDGER_PRODUCT_IDS:
        return row
    evidence = voiceledger_checkout_evidence()
    merged = dict(row)
    if evidence == "verified":
        merged["commercial_sales_enabled"] = True
        merged["commercial_availability"] = (
            row["commercial_availability"].replace("sales disabled", "sales enabled (verified checkout)")
        )
        merged["notes"] = row["notes"] + " Checkout evidence: verified."
        return merged
    merged["commercial_sales_enabled"] = False
    evidence_note = f"checkout evidence: {evidence}"
    if evidence_note not in merged["commercial_availability"]:
        merged["commercial_availability"] = row["commercial_availability"] + f" · {evidence_note}"
    merged["notes"] = row["notes"] + f" Checkout evidence: {evidence}; live sales remain disabled."
    return merged


def _probe(url: str) -> str:
    request = Request(
        url,
        headers={
            "User-Agent": "AMICOR-Central-Product-Health/1.0",
            "Accept": "*/*",
            "Accept-Encoding": "identity",
        },
        method="HEAD",
    )
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    with opener.open(request, timeout=5) as response:
        if response.geturl() != url:
            raise ValueError("Redirected")
        if not 200 <= response.status < 400:
            raise ValueError("HTTP error")
    return "REACHABLE"


def build_product_directory(*, enable_health_checks=False, fetcher=None, now=None):
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    products = []
    for row in CATALOG:
        commercial_row = apply_voiceledger_checkout_evidence(row)
        health = "CHECK_DISABLED"
        checked_at = None
        if row["health_url"] is None:
            health = "NOT_APPLICABLE"
        elif enable_health_checks is True:
            if row["health_url"] not in ALLOWLISTED_HEALTH_URLS:
                health = "UNKNOWN"
            else:
                try:
                    result = (fetcher or _probe)(row["health_url"])
                    if result not in HEALTH:
                        raise ValueError("Invalid health")
                    health = result
                    checked_at = stamp
                except (OSError, ValueError, TypeError, HTTPError, URLError, TimeoutError):
                    health = "UNREACHABLE"
                    checked_at = stamp
        entry = {
            "id": commercial_row["id"],
            "name": commercial_row["name"],
            "commercial_availability": commercial_row["commercial_availability"],
            "commercial_sales_enabled": commercial_row["commercial_sales_enabled"],
            "connection_health": health,
            "health_checked_at": checked_at,
            "public_href": commercial_row["public_href"],
            "workspace_anchor": commercial_row["workspace_anchor"],
            "notes": commercial_row["notes"],
            "commercial_independent_of_connection_health": True,
        }
        if commercial_row["id"] in VOICELEDGER_PRODUCT_IDS:
            # Offline financial privacy: never request ledger contents for directory health.
            entry["offline_financial_privacy"] = True
            entry["financial_payload_requested"] = False
        products.append(entry)
    return {
        "schema_version": 1,
        "mode": "read_only_product_directory",
        "generated_at": stamp,
        "mock_metrics_as_live": False,
        "owner_authentication_performed": False,
        "least_privilege_product_integration": True,
        "voiceledger_offline_financial_privacy": True,
        "products": products,
    }
