/**
 * Consent-aware Google Analytics 4 loader for the AMICOR public website.
 * - Single destination: AMICOR_SITE.gaMeasurementId (G-2NBTZCC6Q1)
 * - Affirmative consent required before any Google Analytics network request
 * - Decline never loads gtag.js
 * - Withdrawal reloads the page with consent denied so no post-withdraw collect/consent pings remain
 * - Single explicit page_view after grant (send_page_view disabled on config)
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

  if (config.gtmContainerId) {
    try {
      console.info(
        "AMICOR analytics: gtmContainerId is ignored until republished to",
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

  function measurementScriptPresent() {
    return !!document.querySelector('script[data-amicor-analytics="' + measurementId + '"]');
  }

  function loadGtag() {
    if (loaded) return;
    if (readConsent() !== "granted") return;
    loaded = true;
    ensureGtagQueue();

    window.gtag("js", new Date());
    window.gtag(
      "config",
      measurementId,
      Object.assign(
        {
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

  function grantAnalytics() {
    if (readConsent() !== "granted") return;
    // Do not emit consent-mode defaults to the network before the library is needed.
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

  /**
   * Hard stop: persist denial and reload so gtag.js is not present and no
   * collect/consent-mode pings can continue from a prior granted session.
   */
  function hardDenyAndUnload(options) {
    options = options || {};
    writeConsent("denied");
    loaded = false;
    pageViewSent = false;
    if (options.reload !== false) {
      try {
        var url = new URL(window.location.href);
        url.searchParams.set("analytics_consent", "denied");
        window.location.replace(url.toString());
        return;
      } catch (err) {
        window.location.reload();
        return;
      }
    }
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
      (managing ? "You can accept analytics or withdraw consent at any time. " : "") +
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
      hideBanner(banner);
      ensurePreferencesControl();
      grantAnalytics();
    });
    banner.querySelector("[data-analytics-decline]").addEventListener("click", function () {
      hideBanner(banner);
      if (consent === "granted" || loaded || measurementScriptPresent()) {
        hardDenyAndUnload({ reload: true });
        return;
      }
      writeConsent("denied");
      ensurePreferencesControl();
    });
  }

  function stripConsentQuery() {
    try {
      var url = new URL(window.location.href);
      if (url.searchParams.has("analytics_consent")) {
        url.searchParams.delete("analytics_consent");
        window.history.replaceState({}, "", url.pathname + url.search + url.hash);
      }
    } catch (err) { /* ignore */ }
  }

  function boot() {
    stripConsentQuery();
    ensurePreferencesControl();
    var consent = readConsent();
    if (consent === "granted") {
      grantAnalytics();
      return;
    }
    if (consent === "denied") {
      // Denied: zero Google Analytics network activity.
      return;
    }
    showBanner(false);
  }

  window.AMICOR_ANALYTICS = {
    measurementId: measurementId,
    getConsent: readConsent,
    accept: function () {
      writeConsent("granted");
      ensurePreferencesControl();
      grantAnalytics();
    },
    decline: function () {
      if (loaded || measurementScriptPresent() || readConsent() === "granted") {
        hardDenyAndUnload({ reload: true });
        return;
      }
      writeConsent("denied");
      ensurePreferencesControl();
    },
    withdraw: function () {
      hardDenyAndUnload({ reload: true });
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
