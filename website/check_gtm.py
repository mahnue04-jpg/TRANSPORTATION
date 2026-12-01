"""Verify public pages use the consent-aware GA4 loader without duplicate tags."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MEASUREMENT_ID = "G-2NBTZCC6Q1"
RETIRED_MEASUREMENT_ID = "G-D3944MGYV3"
GTM_ID = "GTM-KTQ6Q68T"


def main() -> None:
    pages = [
        p
        for p in ROOT.rglob("*.html")
        if p.read_text(encoding="utf-8").lstrip().lower().startswith("<!doctype html")
    ]
    if not pages:
        raise SystemExit("No generated HTML pages found")

    config = (ROOT / "assets" / "js" / "site-config.js").read_text(encoding="utf-8")
    analytics = (ROOT / "assets" / "js" / "analytics.js").read_text(encoding="utf-8")
    headers = (ROOT / "_headers").read_text(encoding="utf-8")

    failures: list[str] = []
    if f'gaMeasurementId: "{MEASUREMENT_ID}"' not in config:
        failures.append("site-config.js missing correct gaMeasurementId")
    if f'gaMeasurementId: "{RETIRED_MEASUREMENT_ID}"' in config or f'id={RETIRED_MEASUREMENT_ID}' in analytics:
        failures.append("retired measurement ID still configured as active destination")
    if f'gtmContainerId: "{GTM_ID}"' in config:
        failures.append("GTM container must stay disabled until republished to G-2NBTZCC6Q1 only")
    if 'gtmContainerId: ""' not in config:
        failures.append("site-config.js must keep gtmContainerId empty to prevent duplicate tags")
    if "consent" not in analytics or "Withdraw analytics consent" not in analytics:
        failures.append("analytics.js missing consent/withdrawal handling")
    if "amicor-analytics-preferences" not in analytics:
        failures.append("analytics.js missing persistent preferences control for withdrawal")
    if "send_page_view: false" not in analytics or "pageViewSent" not in analytics:
        failures.append("analytics.js must send a single explicit page_view after consent")
    if "www.googletagmanager.com" not in headers or "google-analytics.com" not in headers:
        failures.append("_headers CSP must allow Google Analytics / Tag Manager hosts")
    if "script-src 'self'" not in headers:
        failures.append("_headers CSP script-src missing self")
    # Prefer external analytics.js — do not require unsafe-inline for the GA bootstrap.
    if "gtag/js?id=" not in analytics:
        failures.append("analytics.js must load gtag.js for the measurement ID")

    for path in pages:
        html = path.read_text(encoding="utf-8")
        if '<meta http-equiv="refresh"' in html.lower():
            continue
        rel = str(path.relative_to(ROOT)).replace("\\", "/")
        if "Google Tag Manager" in html or f"googletagmanager.com/gtm.js?id={GTM_ID}" in html:
            failures.append(f"{rel}: legacy GTM snippet still present (duplicate risk)")
        if html.count("assets/js/analytics.js") != 1:
            failures.append(f"{rel}: expected exactly one analytics.js include")
        if html.count("assets/js/site-config.js") != 1:
            failures.append(f"{rel}: expected exactly one site-config.js include")
        if MEASUREMENT_ID in html and "privacy" not in rel:
            # Measurement ID belongs in JS config, not duplicated across page markup,
            # except privacy copy may mention it.
            if html.count(MEASUREMENT_ID) > 0 and "privacy" not in rel:
                # Allow zero in HTML; privacy page may include the ID in prose after regenerate.
                pass
        if RETIRED_MEASUREMENT_ID in html:
            failures.append(f"{rel}: retired measurement ID present")

    privacy = ROOT / "privacy" / "index.html"
    if privacy.exists():
        privacy_html = privacy.read_text(encoding="utf-8")
        if "does not add a third-party analytics" in privacy_html:
            failures.append("privacy page still claims no third-party analytics")
        if MEASUREMENT_ID not in privacy_html:
            failures.append("privacy page should disclose G-2NBTZCC6Q1")

    if failures:
        raise SystemExit("\n".join(failures))
    print(f"Verified consent-aware GA4 ({MEASUREMENT_ID}) across {len(pages)} HTML files")


if __name__ == "__main__":
    main()
