"""Pre-deployment privacy acceptance for public-site GA4 tracking."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEASUREMENT_ID = "G-2NBTZCC6Q1"
RETIRED_ID = "G-D3944MGYV3"
GTM_ID = "GTM-KTQ6Q68T"


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_only_correct_measurement_destination_configured() -> None:
    config = _read("assets/js/site-config.js")
    analytics = _read("assets/js/analytics.js")
    assert f'gaMeasurementId: "{MEASUREMENT_ID}"' in config
    assert f'gtmContainerId: ""' in config
    assert RETIRED_ID not in config
    assert RETIRED_ID not in analytics
    assert "gtag/js?id=" in analytics
    assert "send_page_view: false" in analytics
    assert "pageViewSent" in analytics


def test_affirmative_consent_decline_and_withdrawal() -> None:
    analytics = _read("assets/js/analytics.js")
    assert "Accept analytics" in analytics
    assert "Essential only" in analytics
    assert "Withdraw analytics consent" in analytics
    assert "amicor-analytics-preferences" in analytics
    assert "AMICOR_ANALYTICS" in analytics
    assert "withdraw:" in analytics or "withdraw: function" in analytics
    assert "hardDenyAndUnload" in analytics
    assert "location.replace" in analytics or "location.reload" in analytics
    assert "grantAnalytics" in analytics
    # Denied path must not load gtag.js.
    assert 'if (readConsent() !== "granted") return;' in analytics
    assert "googletagmanager.com/gtag/js" in analytics


def test_sensitive_data_excluded_from_analytics_payloads() -> None:
    analytics = _read("assets/js/analytics.js")
    assert "sanitizedPageLocation" in analytics
    assert "sanitizedReferrer" in analytics
    assert "scrubUrlString" in analytics
    for token in ("email", "password", "token", "mrn", "diagnosis", "patient", "hipaa"):
        assert token in analytics.lower()
    # Must not wire form fields or enhanced-measurement auto events into gtag.
    assert "FormData" not in analytics
    assert "data.email" not in analytics
    assert "early-access" not in analytics
    for auto_event in (
        "form_start",
        "form_submit",
        "file_download",
        "video_start",
        "video_progress",
        "video_complete",
        "view_search_results",
    ):
        assert f'event", "{auto_event}"' not in analytics
        assert f"event', '{auto_event}'" not in analytics
    # Only explicit page_view is emitted; no other gtag event names.
    event_names = re.findall(r'gtag\(\s*"event"\s*,\s*"([^"]+)"', analytics)
    assert event_names == ["page_view"]


def test_denied_path_never_emits_consent_mode_network_hooks() -> None:
    analytics = _read("assets/js/analytics.js")
    # Prior soft-deny path left gtag loaded and emitted consent updates after withdraw.
    assert "denyAnalytics" not in analytics
    assert "ensureConsentDefaults" not in analytics
    assert 'gtag("consent", "default"' not in analytics
    assert "hardDenyAndUnload({ reload: true })" in analytics
    # Denied boot must return without initializing gtag/dataLayer.
    denied_boot = re.search(
        r'if \(consent === "denied"\) \{.*?return;',
        analytics,
        flags=re.S,
    )
    assert denied_boot is not None
    assert "gtag" not in denied_boot.group(0)
    assert "ensureGtagQueue" not in denied_boot.group(0)


def test_pages_have_single_analytics_loader_no_gtm_duplicate() -> None:
    pages = [
        p
        for p in ROOT.rglob("*.html")
        if p.read_text(encoding="utf-8").lstrip().lower().startswith("<!doctype html")
    ]
    assert len(pages) >= 34
    for path in pages:
        html = path.read_text(encoding="utf-8")
        if '<meta http-equiv="refresh"' in html.lower():
            continue
        assert html.count("assets/js/analytics.js") == 1, path
        assert html.count("assets/js/site-config.js") == 1, path
        assert f"gtm.js?id={GTM_ID}" not in html
        assert "Google Tag Manager" not in html
        assert RETIRED_ID not in html


def test_csp_allows_ga_without_reverting_to_self_only_block() -> None:
    headers = _read("_headers")
    assert "www.googletagmanager.com" in headers
    assert "google-analytics.com" in headers
    assert "script-src 'self' https://www.googletagmanager.com" in headers
    # Old blocking policy must not remain.
    assert (
        "script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'"
        not in headers
    )


def test_privacy_page_discloses_optional_analytics() -> None:
    privacy = _read("privacy/index.html")
    assert MEASUREMENT_ID in privacy
    assert "does not add a third-party analytics" not in privacy


def test_design_pricing_and_inquiry_surfaces_intact() -> None:
    home = _read("index.html")
    pricing = _read("pricing/index.html")
    early = _read("early-access/index.html")
    assert "Business support and practical Nova tools" in home or "AMICOR" in home
    assert "$" in pricing or "Pricing" in pricing
    assert 'data-early-access-form' in early or 'name="email"' in early
    assert 'href="/products/"' in home
    assert "VoiceLedger" in home
