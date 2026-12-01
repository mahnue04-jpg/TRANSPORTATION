/**
 * Consent-aware Google Analytics 4 loader for the AMICOR public website.
 * - Single destination: AMICOR_SITE.gaMeasurementId (G-2NBTZCC6Q1)
 * - Affirmative consent required before analytics collection
 * - Decline and later withdrawal both keep analytics_storage denied
 * - Does not load GTM while the published container points at a different property
 * - Does not send form fields, emails, health data, or credentials to Analytics
 */
(function () {
  var config = window.AMICOR_SITE || {};
  var measurementId = String(config.gaMeasurementId || "").trim();
  var storageKey = "amicor-analytics-consent";
  var loaded = false;
  var pageViewSent = false;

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

  function scrubUrlString(raw) {
    try {
      var url = new URL(raw, window.location.origin);
      url.hash = "";
      var blocked = /email|token|password|secret|auth|session|phone|ssn|dob|mrn|diagnosis|credential|patient|health|hipaa/i;
      Array.from(url.searchParams.keys()).forEach(function (key) {
        var value = url.searchParams.get(key) || "";
        if (blocked.test(key) || /@/.test(value) || value.length > 120) {
          url.searchParams.delete(key);
        }
      });
      return url.origin + url.pathname + (url.search || "");
    } catch (err) {
      return "";
    }
  }

  /** Strip query values that look like email/tokens before any page_location use. */
  function sanitizedPageLocation() {
    return scrubUrlString(window.location.href) || window.location.origin + window.location.pathname;
  }

  function sanitizedReferrer() {
    if (!document.referrer) return "";
    return scrubUrlString(document.referrer);
  }

  function ensureGtagQueue() {
    window.dataLayer = window.dataLayer || [];
    if (typeof window.gtag !== "function") {
      window.gtag = function gtag() {
        window.dataLayer.push(arguments);
      };
    }
  }

  function ensureConsentDefaults(analyticsGranted) {
    ensureGtagQueue();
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

  function measurementScriptPresent() {
    return !!document.querySelector('script[data-amicor-analytics="' + measurementId + '"]');
  }

  function loadGtag() {
    if (loaded) return;
    loaded = true;
    ensureGtagQueue();

    window.gtag("js", new Date());
    window.gtag(
      "config",
      measurementId,
      Object.assign(
        {
          // First page_view is sent explicitly once after consent to avoid duplicates.
          send_page_view: false,
          anonymize_ip: true,
          allow_google_signals: false,
          allow_ad_personalization_signals: false,
          page_location: sanitizedPageLocation(),
          page_referrer: sanitizedReferrer(),
          page_title: document.title || undefined
        },
        debugEnabled() ? { debug_mode: true } : {}
      )
    );

    if (!measurementScriptPresent()) {
      var script = document.createElement("script");
      script.async = true;
      script.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(measurementId);
      script.setAttribute("data-amicor-analytics", measurementId);
      document.head.appendChild(script);
    }
  }

  function sendPageViewOnce() {
    if (pageViewSent || readConsent() !== "granted") return;
    ensureGtagQueue();
    window.gtag("event", "page_view", {
      page_location: sanitizedPageLocation(),
      page_referrer: sanitizedReferrer(),
      page_title: document.title || undefined,
      send_to: measurementId
    });
    pageViewSent = true;
  }

  function denyAnalytics() {
    ensureGtagQueue();
    window.gtag("consent", "update", {
      analytics_storage: "denied",
      ad_storage: "denied",
      ad_user_data: "denied",
      ad_personalization: "denied"
    });
  }

  function grantAnalytics() {
    ensureGtagQueue();
    window.gtag("consent", "update", {
      analytics_storage: "granted",
      ad_storage: "denied",
      ad_user_data: "denied",
      ad_personalization: "denied"
    });
    loadGtag();
    sendPageViewOnce();
  }

  function hideBanner(banner) {
    if (banner && banner.parentNode) banner.parentNode.removeChild(banner);
  }

  function ensurePreferencesControl() {
    if (document.getElementById("amicor-analytics-preferences")) return;
    var btn = document.createElement("button");
    btn.id = "amicor-analytics-preferences";
    btn.type = "button";
    btn.className = "analytics-preferences";
    btn.textContent = "Analytics preferences";
    btn.setAttribute("aria-label", "Open analytics cookie preferences");
    btn.addEventListener("click", function () {
      showBanner(true);
    });
    document.body.appendChild(btn);
  }

  function showBanner(forceManage) {
    if (document.getElementById("amicor-analytics-consent") && !forceManage) return;
    var existing = document.getElementById("amicor-analytics-consent");
    if (existing) hideBanner(existing);

    var consent = readConsent();
    var managing = forceManage || consent === "granted" || consent === "denied";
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
      (managing
        ? "You can accept analytics or withdraw consent at any time. "
        : "") +
      '<a href="/privacy/">Privacy Policy</a></p>' +
      '<div class="analytics-consent-actions">' +
      '<button type="button" class="btn btn-ghost" data-analytics-decline>' +
      (consent === "granted" ? "Withdraw analytics consent" : "Essential only") +
      "</button>" +
      '<button type="button" class="btn btn-primary" data-analytics-accept>Accept analytics</button>' +
      "</div></div>";
    document.body.appendChild(banner);

    banner.querySelector("[data-analytics-accept]").addEventListener("click", function () {
      writeConsent("granted");
      grantAnalytics();
      hideBanner(banner);
      ensurePreferencesControl();
    });
    banner.querySelector("[data-analytics-decline]").addEventListener("click", function () {
      writeConsent("denied");
      denyAnalytics();
      hideBanner(banner);
      ensurePreferencesControl();
    });
  }

  function boot() {
    ensurePreferencesControl();
    var consent = readConsent();
    if (consent === "granted") {
      ensureConsentDefaults(true);
      grantAnalytics();
      return;
    }
    if (consent === "denied") {
      ensureConsentDefaults(false);
      return;
    }
    ensureConsentDefaults(false);
    showBanner(false);
  }

  // Public hook for privacy-page / tests — withdraw without waiting for UI.
  window.AMICOR_ANALYTICS = {
    measurementId: measurementId,
    getConsent: readConsent,
    accept: function () {
      writeConsent("granted");
      grantAnalytics();
      ensurePreferencesControl();
    },
    decline: function () {
      writeConsent("denied");
      denyAnalytics();
      ensurePreferencesControl();
    },
    withdraw: function () {
      writeConsent("denied");
      denyAnalytics();
      ensurePreferencesControl();
    },
    openPreferences: function () {
      showBanner(true);
    },
    sanitizedPageLocation: sanitizedPageLocation,
    sanitizedReferrer: sanitizedReferrer
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
