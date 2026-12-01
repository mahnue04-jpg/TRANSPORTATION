/**
 * Consent-aware Google Analytics 4 loader for the AMICOR public website.
 * - Single destination: AMICOR_SITE.gaMeasurementId (G-2NBTZCC6Q1)
 * - Does not load GTM while the published container points at a different property
 * - Does not send form fields, emails, health data, or credentials to Analytics
 */
(function () {
  var config = window.AMICOR_SITE || {};
  var measurementId = String(config.gaMeasurementId || "").trim();
  var storageKey = "amicor-analytics-consent";
  var loaded = false;

  if (!measurementId || !/^G-[A-Z0-9]+$/i.test(measurementId)) {
    return;
  }

  // Refuse to also boot a GTM container from this file (duplicate prevention).
  if (config.gtmContainerId) {
    try {
      console.info(
        "AMICOR analytics: gtmContainerId is set but ignored until the published container uses",
        measurementId,
        "only."
      );
    } catch (err) { /* ignore */ }
  }

  function readConsent() {
    try {
      return localStorage.getItem(storageKey) || "";
    } catch (err) {
      return "";
    }
  }

  function writeConsent(value) {
    try {
      localStorage.setItem(storageKey, value);
    } catch (err) { /* Storage may be unavailable. */ }
  }

  function debugEnabled() {
    try {
      var params = new URLSearchParams(window.location.search);
      if (params.get("ga_debug") === "1" || params.get("debug_mode") === "1") return true;
      return localStorage.getItem("amicor-ga-debug") === "1";
    } catch (err) {
      return false;
    }
  }

  /** Strip query values that look like email/tokens before any page_location use. */
  function sanitizedPageLocation() {
    try {
      var url = new URL(window.location.href);
      url.hash = "";
      var blocked = /email|token|password|secret|auth|session|phone|ssn|dob|mrn|diagnosis/i;
      Array.from(url.searchParams.keys()).forEach(function (key) {
        var value = url.searchParams.get(key) || "";
        if (blocked.test(key) || /@/.test(value) || value.length > 120) {
          url.searchParams.delete(key);
        }
      });
      return url.toString();
    } catch (err) {
      return window.location.origin + window.location.pathname;
    }
  }

  function ensureConsentDefaults(analyticsGranted) {
    window.dataLayer = window.dataLayer || [];
    function gtag() {
      window.dataLayer.push(arguments);
    }
    window.gtag = window.gtag || gtag;
    // Consent Mode v2 defaults — ads remain denied; analytics follows visitor choice.
    window.gtag("consent", "default", {
      ad_storage: "denied",
      ad_user_data: "denied",
      ad_personalization: "denied",
      analytics_storage: analyticsGranted ? "granted" : "denied",
      functionality_storage: "granted",
      security_storage: "granted",
      wait_for_update: 500
    });
  }

  function loadGtag(analyticsGranted) {
    if (loaded) return;
    loaded = true;
    ensureConsentDefaults(analyticsGranted);

    window.gtag("js", new Date());
    window.gtag(
      "config",
      measurementId,
      Object.assign(
        {
          send_page_view: true,
          anonymize_ip: true,
          allow_google_signals: false,
          allow_ad_personalization_signals: false,
          page_location: sanitizedPageLocation(),
          page_title: document.title || undefined
        },
        debugEnabled() ? { debug_mode: true } : {}
      )
    );

    var script = document.createElement("script");
    script.async = true;
    script.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(measurementId);
    script.setAttribute("data-amicor-analytics", measurementId);
    document.head.appendChild(script);
  }

  function updateConsent(analyticsGranted) {
    if (typeof window.gtag !== "function") {
      ensureConsentDefaults(analyticsGranted);
    }
    window.gtag("consent", "update", {
      analytics_storage: analyticsGranted ? "granted" : "denied",
      ad_storage: "denied",
      ad_user_data: "denied",
      ad_personalization: "denied"
    });
    if (analyticsGranted) {
      loadGtag(true);
      // Explicit page_view only if gtag already loaded without one (config send_page_view handles first).
    }
  }

  function hideBanner(banner) {
    if (banner && banner.parentNode) banner.parentNode.removeChild(banner);
  }

  function showBanner() {
    if (document.getElementById("amicor-analytics-consent")) return;
    var banner = document.createElement("div");
    banner.id = "amicor-analytics-consent";
    banner.className = "analytics-consent";
    banner.setAttribute("role", "dialog");
    banner.setAttribute("aria-live", "polite");
    banner.setAttribute("aria-label", "Analytics cookies");
    banner.innerHTML =
      '<div class="analytics-consent-inner">' +
      "<p>AMICOR uses optional Google Analytics to understand public website usage. " +
      "We do not send form answers, health information, passwords, or payment details to Analytics. " +
      '<a href="/privacy/">Privacy Policy</a></p>' +
      '<div class="analytics-consent-actions">' +
      '<button type="button" class="btn btn-ghost" data-analytics-decline>Essential only</button>' +
      '<button type="button" class="btn btn-primary" data-analytics-accept>Accept analytics</button>' +
      "</div></div>";
    document.body.appendChild(banner);
    banner.querySelector("[data-analytics-accept]").addEventListener("click", function () {
      writeConsent("granted");
      updateConsent(true);
      hideBanner(banner);
    });
    banner.querySelector("[data-analytics-decline]").addEventListener("click", function () {
      writeConsent("denied");
      updateConsent(false);
      hideBanner(banner);
    });
  }

  function boot() {
    var consent = readConsent();
    if (consent === "granted") {
      loadGtag(true);
      return;
    }
    if (consent === "denied") {
      ensureConsentDefaults(false);
      return;
    }
    ensureConsentDefaults(false);
    showBanner();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
