"use strict";

/**
 * Permanent Central Intelligence owner account status.
 * Surfaces Signed Out / Signing In / Signed In / Session Expired states in the
 * Enterprise HQ chrome, wires sidebar sign-in to the dedicated auth page, and
 * only unlocks protected headquarters controls after server owner auth succeeds.
 * Never bypasses allowlists or enables spend/outreach/LIVE payments.
 */
(function () {
  var SIGN_IN_HREF = "/nova/workspace/sign-in";
  var STATE = {
    SIGNED_OUT: "signed-out",
    SIGNING_IN: "signing-in",
    SIGNED_IN: "signed-in",
    SESSION_EXPIRED: "session-expired",
    OWNER_DENIED: "owner-denied",
    CHECKING: "checking"
  };

  var state = {
    status: STATE.SIGNED_OUT,
    identityLabel: "No owner session",
    detail: "",
    ownerAuthorized: false,
    profile: null
  };

  var PROTECTED_CONTROL_IDS = [
    "enterprise-hq-ensure",
    "enterprise-hq-refresh",
    "enterprise-ops-cycle",
    "enterprise-marketing-refresh",
    "enterprise-catalog-refresh",
    "enterprise-activity-refresh",
    "central-activity-refresh",
    "central-growth-refresh",
    "central-procurement-refresh",
    "central-handoff-refresh",
    "owner-ops-comment-form",
    "owner-ops-assignment-form",
    "owner-ops-assignment-update-form",
    "owner-ops-comments-refresh",
    "owner-ops-assignments-refresh",
    "owner-ops-scheduler-pause",
    "owner-ops-scheduler-resume",
    "owner-ops-audit-refresh"
  ];

  function $(id) { return document.getElementById(id); }
  function session() { return window.AmiCorSession || null; }
  function emit() {
    try {
      window.dispatchEvent(new CustomEvent("nova:owner-account", { detail: getSnapshot() }));
    } catch (_) {}
  }
  function getSnapshot() {
    return {
      status: state.status,
      identityLabel: state.identityLabel,
      detail: state.detail,
      ownerAuthorized: state.ownerAuthorized === true,
      profile: state.profile ? Object.assign({}, state.profile) : null
    };
  }

  function setControlsEnabled(enabled) {
    PROTECTED_CONTROL_IDS.forEach(function (id) {
      var el = $(id);
      if (!el) return;
      if (el.tagName === "FORM") {
        Array.prototype.forEach.call(el.querySelectorAll("button, input, textarea, select"), function (control) {
          if (control.id === "owner-account-sign-in" || control.id === "owner-account-sign-out" || control.id === "owner-account-renew") return;
          control.disabled = !enabled;
        });
        return;
      }
      el.disabled = !enabled;
      el.setAttribute("aria-disabled", enabled ? "false" : "true");
    });
  }

  function render() {
    var shell = $("owner-account-status");
    var stateLabel = $("owner-account-state-label");
    var identity = $("owner-account-identity");
    var detail = $("owner-account-detail");
    var signIn = $("owner-account-sign-in");
    var signOut = $("owner-account-sign-out");
    var renew = $("owner-account-renew");
    var nav = $("enterprise-nav-sign-in");
    if (shell) shell.dataset.state = state.status;
    if (stateLabel) {
      var labels = {};
      labels[STATE.SIGNED_OUT] = "Signed Out";
      labels[STATE.SIGNING_IN] = "Signing In";
      labels[STATE.SIGNED_IN] = "Signed In";
      labels[STATE.SESSION_EXPIRED] = "Session Expired";
      labels[STATE.OWNER_DENIED] = "Signed In · Not Authorized Owner";
      labels[STATE.CHECKING] = "Checking Session";
      stateLabel.textContent = labels[state.status] || state.status;
    }
    if (identity) identity.textContent = state.identityLabel || "No owner session";
    if (detail) detail.textContent = state.detail || "";
    var showSignIn = state.status === STATE.SIGNED_OUT
      || state.status === STATE.SESSION_EXPIRED
      || state.status === STATE.SIGNING_IN
      || state.status === STATE.OWNER_DENIED;
    var showSignOut = state.status === STATE.SIGNED_IN
      || state.status === STATE.OWNER_DENIED
      || state.status === STATE.SESSION_EXPIRED
      || state.status === STATE.CHECKING;
    var showRenew = state.status === STATE.SIGNED_IN
      || state.status === STATE.OWNER_DENIED
      || state.status === STATE.SESSION_EXPIRED;
    if (signIn) signIn.classList.toggle("hidden", !showSignIn);
    if (signOut) signOut.classList.toggle("hidden", !showSignOut);
    if (renew) renew.classList.toggle("hidden", !showRenew);
    if (nav) {
      if (state.status === STATE.SIGNED_IN && state.profile) {
        nav.textContent = "Account · " + (state.profile.displayName || state.profile.email || "Signed In");
        nav.setAttribute("aria-label", "Owner account signed in");
      } else if (state.status === STATE.OWNER_DENIED) {
        nav.textContent = "Account · Not authorized owner";
        nav.setAttribute("aria-label", "Signed in but not the authorized owner");
      } else if (state.status === STATE.SESSION_EXPIRED) {
        nav.textContent = "Session expired · Sign in";
        nav.setAttribute("aria-label", "Session expired, sign in again");
      } else if (state.status === STATE.SIGNING_IN || state.status === STATE.CHECKING) {
        nav.textContent = "Checking account…";
      } else {
        nav.textContent = "Sign in";
        nav.setAttribute("aria-label", "Sign in with authorized AMICOR owner account");
      }
    }
    setControlsEnabled(state.ownerAuthorized === true);
    emit();
  }

  function applyLocalProfile() {
    var mgr = session();
    var profile = mgr && mgr.getSessionProfile ? mgr.getSessionProfile() : null;
    state.profile = profile;
    if (!profile || !profile.accessTokenPresent) {
      state.status = STATE.SIGNED_OUT;
      state.identityLabel = "No owner session";
      state.detail = "Sign in with your authorized AMICOR owner account to operate headquarters.";
      state.ownerAuthorized = false;
      return;
    }
    var label = profile.displayName || profile.email || profile.userId || "Owner session";
    if (profile.email && profile.displayName && profile.displayName !== profile.email) {
      label = profile.displayName + " · " + profile.email;
    } else if (profile.email) {
      label = profile.email;
    }
    state.identityLabel = label;
    if (!profile.active) {
      state.status = STATE.SESSION_EXPIRED;
      state.detail = "Session expired. Renew or sign in again.";
      state.ownerAuthorized = false;
      return;
    }
    state.status = STATE.CHECKING;
    state.detail = "Verifying owner authorization with the server…";
    state.ownerAuthorized = false;
  }

  async function verifyOwnerWithServer() {
    var mgr = session();
    var headers = mgr && mgr.getAuthHeaders ? mgr.getAuthHeaders() : null;
    if (!headers || !headers.Authorization) {
      applyLocalProfile();
      render();
      return getSnapshot();
    }
    state.status = STATE.CHECKING;
    state.detail = "Verifying owner authorization with the server…";
    state.ownerAuthorized = false;
    render();
    try {
      var meResponse = await fetch("/api/auth/me", {
        method: "GET",
        headers: headers,
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error"
      });
      if (meResponse.status === 401) {
        state.status = STATE.SESSION_EXPIRED;
        state.detail = "Session expired. Sign in again.";
        state.ownerAuthorized = false;
        render();
        return getSnapshot();
      }
      if (!meResponse.ok) {
        state.status = STATE.OWNER_DENIED;
        state.detail = "Account session found, but owner profile could not be verified.";
        state.ownerAuthorized = false;
        render();
        return getSnapshot();
      }
      var me = await meResponse.json().catch(function () { return {}; });
      var email = me.email || (state.profile && state.profile.email) || null;
      var name = me.display_name || me.name || (state.profile && state.profile.displayName) || null;
      var org = me.organization_id || (state.profile && state.profile.organizationId) || null;
      var userId = me.user_id || me.id || (state.profile && state.profile.userId) || null;
      state.profile = Object.assign({}, state.profile || {}, {
        email: email,
        displayName: name,
        organizationId: org,
        userId: userId,
        active: true,
        accessTokenPresent: true
      });
      state.identityLabel = (name && email && name !== email) ? (name + " · " + email) : (email || name || String(userId || "Owner"));
      if (org) state.identityLabel += " · org " + String(org).slice(0, 12);

      var hqResponse = await fetch("/api/nova/work/enterprise/headquarters", {
        method: "GET",
        headers: headers,
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error"
      });
      if (hqResponse.status === 401) {
        state.status = STATE.SESSION_EXPIRED;
        state.detail = "Session expired while verifying headquarters access.";
        state.ownerAuthorized = false;
      } else if (hqResponse.status === 403) {
        state.status = STATE.OWNER_DENIED;
        state.detail = "Signed in as " + state.identityLabel + ", but this account is not the authorized Central Intelligence owner (email / organization / user ID).";
        state.ownerAuthorized = false;
      } else if (hqResponse.status === 404) {
        state.status = STATE.OWNER_DENIED;
        state.detail = "Signed in, but Central Intelligence owner operations are not enabled on this host.";
        state.ownerAuthorized = false;
      } else if (!hqResponse.ok) {
        state.status = STATE.OWNER_DENIED;
        state.detail = "Signed in, but headquarters verification failed (HTTP " + hqResponse.status + "). Protected controls stay locked.";
        state.ownerAuthorized = false;
      } else {
        var hq = await hqResponse.json().catch(function () { return {}; });
        if (hq && hq.owner_authentication_performed === true && hq.fabricated === false) {
          state.status = STATE.SIGNED_IN;
          state.detail = "Authorized owner session active. Headquarters controls unlocked.";
          state.ownerAuthorized = true;
        } else {
          state.status = STATE.OWNER_DENIED;
          state.detail = "Signed in, but headquarters did not confirm owner authentication.";
          state.ownerAuthorized = false;
        }
      }
    } catch (_) {
      state.status = STATE.OWNER_DENIED;
      state.detail = "Unable to verify owner authorization. Check connection and try renew.";
      state.ownerAuthorized = false;
    }
    render();
    return getSnapshot();
  }

  async function refresh() {
    if (session() && session().restore) {
      try { session().restore(); } catch (_) {}
    }
    applyLocalProfile();
    render();
    if (state.status === STATE.CHECKING || (state.profile && state.profile.accessTokenPresent && state.profile.active)) {
      return verifyOwnerWithServer();
    }
    return getSnapshot();
  }

  function setSigningIn(message) {
    state.status = STATE.SIGNING_IN;
    state.detail = message || "Signing in…";
    state.ownerAuthorized = false;
    render();
  }

  async function renewSession() {
    var mgr = session();
    state.detail = "Renewing session…";
    state.status = STATE.CHECKING;
    state.ownerAuthorized = false;
    render();
    if (!mgr || !mgr.refreshAccessToken) {
      state.status = STATE.SESSION_EXPIRED;
      state.detail = "Session renewal unavailable. Sign in again.";
      render();
      return getSnapshot();
    }
    try {
      var ok = await mgr.refreshAccessToken(true);
      if (!ok) {
        state.status = STATE.SESSION_EXPIRED;
        state.detail = "Session renewal failed. Sign in again.";
        state.ownerAuthorized = false;
        render();
        return getSnapshot();
      }
      return refresh();
    } catch (_) {
      state.status = STATE.SESSION_EXPIRED;
      state.detail = "Session renewal failed. Sign in again.";
      state.ownerAuthorized = false;
      render();
      return getSnapshot();
    }
  }

  async function signOut() {
    var mgr = session();
    state.detail = "Signing out…";
    render();
    try {
      if (mgr && mgr.logout) await mgr.logout();
      else if (mgr && mgr.clear) mgr.clear("owner_account_sign_out");
    } catch (_) {}
    state.status = STATE.SIGNED_OUT;
    state.identityLabel = "No owner session";
    state.detail = "Signed out. Sign in with your authorized AMICOR owner account to operate headquarters.";
    state.ownerAuthorized = false;
    state.profile = null;
    render();
    return getSnapshot();
  }

  function wireControls() {
    var nav = $("enterprise-nav-sign-in");
    if (nav) {
      nav.setAttribute("href", SIGN_IN_HREF);
      nav.addEventListener("click", function (event) {
        // Keep dedicated auth page as the primary path; do not trap into hidden legacy panel.
        if (state.status === STATE.SIGNED_IN || state.status === STATE.OWNER_DENIED) {
          event.preventDefault();
          var shell = $("owner-account-status");
          if (shell && shell.scrollIntoView) shell.scrollIntoView({ behavior: "smooth", block: "start" });
          return;
        }
      });
    }
    var signIn = $("owner-account-sign-in");
    if (signIn) {
      signIn.setAttribute("href", SIGN_IN_HREF);
    }
    $("owner-account-sign-out")?.addEventListener("click", function () {
      signOut().catch(function () {});
    });
    $("owner-account-renew")?.addEventListener("click", function () {
      renewSession().catch(function () {});
    });
    window.addEventListener("amicor:session-invalid", function () {
      state.status = STATE.SESSION_EXPIRED;
      state.detail = "Session expired. Sign in again.";
      state.ownerAuthorized = false;
      render();
    });
    window.addEventListener("storage", function (event) {
      if (!event) return;
      if (String(event.key || "").indexOf("amicor") >= 0) {
        refresh().catch(function () {});
      }
    });
  }

  window.NovaOwnerAccount = {
    STATE: STATE,
    refresh: refresh,
    renewSession: renewSession,
    signOut: signOut,
    setSigningIn: setSigningIn,
    getState: getSnapshot,
    isOwnerAuthorized: function () { return state.ownerAuthorized === true; },
    authMessage: function (errorCode) {
      if (errorCode === "auth") return "Sign in with your authorized AMICOR owner account first.";
      if (errorCode === "denied") return "Signed in, but this account is not the authorized Central Intelligence owner.";
      if (errorCode === "session") return "Session changed or expired. Sign in again.";
      if (errorCode === "expired") return "Session expired. Sign in again.";
      if (errorCode === "http") return "Owner request failed. Protected controls stay locked until server authentication succeeds.";
      return "Owner-authorized headquarters action unavailable.";
    }
  };

  function boot() {
    wireControls();
    setControlsEnabled(false);
    refresh().catch(function () {
      state.status = STATE.SIGNED_OUT;
      state.detail = "Unable to read owner session.";
      state.ownerAuthorized = false;
      render();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
