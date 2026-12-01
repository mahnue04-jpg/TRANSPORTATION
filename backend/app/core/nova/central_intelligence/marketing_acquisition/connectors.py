"""Honest connector and credential audits for marketing platforms.

Presence of an environment variable is not proof of a working hosted connection.
ChatGPT / Cursor plugin sessions do not transfer to Nova's Render runtime.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any


def _present(*names: str) -> bool:
    return any(bool(str(os.getenv(name) or "").strip()) for name in names)


def _env_names_present(names: tuple[str, ...]) -> list[str]:
    return [name for name in names if bool(str(os.getenv(name) or "").strip())]


def _connector(
    *,
    platform: str,
    category: str,
    status: str,
    credential_env: tuple[str, ...] = (),
    supported_actions: list[str] | None = None,
    blocked_actions: list[str] | None = None,
    notes: str = "",
    renewal: str = "unavailable",
    potential_charges: str = "none_confirmed",
    hosted_runtime_ready: bool = False,
) -> dict[str, Any]:
    present = _env_names_present(credential_env)
    return {
        "platform": platform,
        "category": category,
        "status": status,
        "credential_env_checked": list(credential_env),
        "credential_env_present": present,
        "credentials_configured": bool(present),
        "hosted_runtime_ready": hosted_runtime_ready and bool(present),
        "supported_actions": list(supported_actions or []),
        "blocked_actions": list(blocked_actions or []),
        "access_renewal": renewal,
        "platform_restrictions": notes,
        "potential_charges": potential_charges,
        "chatgpt_plugin_transferable": False,
        "last_successful_sync_utc": None,
        "fabricated_connection": False,
    }


def audit_social_connectors() -> list[dict[str, Any]]:
    """Audit social platforms. Metricool and direct APIs are not wired unless noted."""
    publish_blocked = [
        "publish_post",
        "boost_paid",
        "delete_remote_content",
        "fake_engagement",
    ]
    return [
        _connector(
            platform="Facebook",
            category="social",
            status="content_prep_only",
            credential_env=("META_ACCESS_TOKEN", "FACEBOOK_ACCESS_TOKEN", "FB_ACCESS_TOKEN"),
            supported_actions=["creative_studio_caption", "export_package", "profile_website_url_prep"],
            blocked_actions=publish_blocked,
            notes="Creative Studio prepares content. No Meta Graph publish path in Nova hosted runtime. Metricool not integrated.",
            renewal="owner_must_supply_long_lived_page_token_when_publish_authorized",
        ),
        _connector(
            platform="Instagram",
            category="social",
            status="content_prep_only",
            credential_env=("INSTAGRAM_ACCESS_TOKEN", "META_ACCESS_TOKEN", "IG_ACCESS_TOKEN"),
            supported_actions=["creative_studio_caption", "export_package", "profile_website_url_prep"],
            blocked_actions=publish_blocked + ["caption_click_links"],
            notes="Captions are not clickable; Website field prep only. No live Instagram Graph calls from CI.",
            renewal="owner_must_authorize_instagram_business_token_when_publish_authorized",
        ),
        _connector(
            platform="TikTok",
            category="social",
            status="content_prep_only",
            credential_env=("TIKTOK_ACCESS_TOKEN", "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"),
            supported_actions=["creative_studio_caption", "export_package", "profile_website_url_prep"],
            blocked_actions=publish_blocked,
            notes="Token presence audited only. No TikTok Content Posting API calls.",
            renewal="tiktok_developer_app_renewal_required_before_any_publish",
        ),
        _connector(
            platform="YouTube",
            category="social",
            status="content_prep_only",
            credential_env=("YOUTUBE_API_KEY", "YOUTUBE_ACCESS_TOKEN", "GOOGLE_YOUTUBE_REFRESH_TOKEN"),
            supported_actions=["creative_studio_script", "export_package"],
            blocked_actions=publish_blocked + ["upload_video"],
            notes="No YouTube Data API upload/analytics client in this release.",
            potential_charges="YouTube Data API quota; paid features require owner approval",
        ),
        _connector(
            platform="Pinterest",
            category="social",
            status="absent",
            credential_env=("PINTEREST_ACCESS_TOKEN", "PINTEREST_APP_ID"),
            supported_actions=[],
            blocked_actions=publish_blocked + ["create_pin"],
            notes="No Pinterest module or Creative Studio platform entry yet.",
        ),
        _connector(
            platform="LinkedIn",
            category="social",
            status="content_prep_only",
            credential_env=("LINKEDIN_ACCESS_TOKEN", "LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET"),
            supported_actions=["creative_studio_professional_copy", "export_package"],
            blocked_actions=publish_blocked,
            notes="Professional copy generation only. No LinkedIn Marketing API publish path.",
        ),
        _connector(
            platform="Google Business Profile",
            category="social",
            status="absent",
            credential_env=("GOOGLE_BUSINESS_PROFILE_ACCESS_TOKEN", "GBP_ACCOUNT_ID", "GOOGLE_MY_BUSINESS_REFRESH_TOKEN"),
            supported_actions=[],
            blocked_actions=["post_update", "reply_review", "edit_listing"],
            notes="GaBusinessProfile is an internal Growth org profile, not Google Business Profile API.",
            potential_charges="Google Business Profile API usage may incur quotas; paid activation needs approval",
        ),
        _connector(
            platform="Metricool",
            category="scheduler",
            status="absent",
            credential_env=("METRICOOL_API_TOKEN", "METRICOOL_USER_TOKEN", "METRICOOL_BLOG_ID"),
            supported_actions=[],
            blocked_actions=["schedule_post", "sync_analytics", "manage_inbox"],
            notes="No Metricool integration exists in the Nova codebase. Do not assume ChatGPT Metricool access transfers.",
            potential_charges="Metricool subscription is a separate commercial cost — do not activate without approval",
        ),
    ]


def audit_google_ecosystem() -> list[dict[str, Any]]:
    google_oauth = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")
    return [
        _connector(
            platform="Google Search / permitted research",
            category="google",
            status="permitted_public_research_via_existing_discovery",
            credential_env=(),
            supported_actions=["work_revenue_public_feeds", "growth_public_sources"],
            blocked_actions=["unauthorized_scraping", "bypass_robots", "paid_ads_without_approval"],
            notes="Uses existing permitted public procurement/job feeds. No custom Search API client.",
            hosted_runtime_ready=True,
        ),
        _connector(
            platform="Google Maps / business discovery",
            category="google",
            status="absent",
            credential_env=("GOOGLE_MAPS_API_KEY", "GOOGLE_PLACES_API_KEY"),
            supported_actions=[],
            blocked_actions=["places_search", "geocode"],
            notes="No Maps/Places client in Nova hosted runtime.",
            potential_charges="Maps Platform billing may apply once keys are enabled — owner approval required",
        ),
        _connector(
            platform="Google Analytics",
            category="google",
            status="absent",
            credential_env=("GA4_PROPERTY_ID", "GOOGLE_ANALYTICS_CREDENTIALS_JSON", "GA4_ACCESS_TOKEN"),
            supported_actions=[],
            blocked_actions=["read_reports", "attribute_revenue"],
            notes="No GA4 Data API client. Website visitor metrics remain unavailable until authorized.",
            potential_charges="usually included in Google Analytics; API quotas apply",
        ),
        _connector(
            platform="Google Search Console",
            category="google",
            status="absent",
            credential_env=("GSC_SITE_URL", "GOOGLE_SEARCH_CONSOLE_CREDENTIALS_JSON"),
            supported_actions=[],
            blocked_actions=["query_performance", "submit_sitemap"],
            notes="No Search Console API client.",
        ),
        _connector(
            platform="Google Drive",
            category="google",
            status="taxonomy_ready_api_absent",
            credential_env=("GOOGLE_DRIVE_REFRESH_TOKEN", "GOOGLE_DRIVE_FOLDER_ID") + google_oauth,
            supported_actions=["logical_category_plan", "least_privilege_policy"],
            blocked_actions=["import_personal_files", "import_healthcare_records", "broad_drive_scan"],
            notes="Category taxonomy and security policy are implemented. Hosted Drive import API is not connected.",
            potential_charges="Google Workspace / Drive API quotas; no new spend without approval",
        ),
        _connector(
            platform="Google Calendar",
            category="google",
            status="ecosystem_oauth_available_growth_write_off",
            credential_env=google_oauth + ("GOOGLE_CALENDAR_REDIRECT_URI",),
            supported_actions=["oauth_connect_via_ecosystem"],
            blocked_actions=["autonomous_calendar_write_from_growth"],
            notes="Ecosystem OAuth exists. Growth REAL_CALENDAR_WRITE remains false.",
            hosted_runtime_ready=_present(*google_oauth),
            renewal="oauth_refresh_via_ecosystem",
        ),
        _connector(
            platform="Google business correspondence (Gmail OAuth)",
            category="google",
            status="ecosystem_oauth_available_live_send_off",
            credential_env=google_oauth + ("GOOGLE_EMAIL_REDIRECT_URI", "NOVA_GROWTH_AUTHORIZED_EMAIL", "NOVA_GROWTH_AUTHORIZED_INBOX"),
            supported_actions=["oauth_connect_via_ecosystem", "mailbox_readiness_probe"],
            blocked_actions=["unauthorized_send", "spam", "bulk_cold_outreach"],
            notes="Live email send remains hard-off until separately authorized. Prefer dedicated business mailbox over personal/healthcare Gmail.",
            hosted_runtime_ready=_present(*google_oauth),
        ),
        _connector(
            platform="Google Business Profile API",
            category="google",
            status="absent",
            credential_env=("GOOGLE_BUSINESS_PROFILE_ACCESS_TOKEN", "GBP_ACCOUNT_ID"),
            supported_actions=[],
            blocked_actions=["manage_listing", "reply_reviews"],
            notes="Not the same as internal GaBusinessProfile rows.",
        ),
    ]


def audit_all_connectors() -> dict[str, Any]:
    social = audit_social_connectors()
    google = audit_google_ecosystem()
    all_rows = social + google
    ready = [r for r in all_rows if r.get("hosted_runtime_ready")]
    missing = [
        {
            "platform": r["platform"],
            "status": r["status"],
            "missing_env": [n for n in r["credential_env_checked"] if n not in r["credential_env_present"]],
            "notes": r["platform_restrictions"],
            "potential_charges": r["potential_charges"],
        }
        for r in all_rows
        if r["status"] in {"absent", "content_prep_only", "taxonomy_ready_api_absent"}
        or not r.get("credentials_configured")
    ]
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "social": social,
        "google": google,
        "connected_count": len(ready),
        "audited_count": len(all_rows),
        "metricool_integrated": False,
        "external_publishing_enabled": False,
        "unauthorized_scraping": False,
        "chatgpt_plugin_access_transfers_to_hosted_runtime": False,
        "missing_or_incomplete": missing,
        "owner_actions": [
            "Supply Metricool or direct platform credentials only if commercial use is approved",
            "Do not enable paid Google Maps/Ads/Workspace add-ons without cost approval",
            "Authorize publishing separately — content preparation is not publication",
            "Keep live email, customer charges, tender submission, and auto-accept disabled until explicitly approved",
        ],
    }
