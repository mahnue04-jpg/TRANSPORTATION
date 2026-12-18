"use strict";
/**
 * Strict reader for the existing Workspace session.
 *
 * amicor_session holds the session record: id, expiresAt, runtimeHost.
 * amicor_identity holds the hydrated identity, including accessToken.
 * An identity object alone is not authentication. A usable session needs
 * both records, an unexpired session, and a JWT access token whose exp
 * is still in the future. The backend remains the authority that verifies
 * the Bearer token, account, and owner role.
 */
(function (global) {
  const SESSION_KEY = "amicor_session";
  const IDENTITY_KEY = "amicor_identity";
  const RUNTIME_KEY = "amicor_runtime_marker";

  function parseJson(raw) {
    if (!raw) return null;
    try {
      const value = JSON.parse(raw);
      return value && typeof value === "object" ? value : null;
    } catch (_) {
      return null;
    }
  }

  function decodeJwtPayload(token) {
    const parts = String(token || "").split(".");
    if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) return null;
    try {
      const b64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
      const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
      const json = typeof atob === "function"
        ? atob(padded)
        : Buffer.from(padded, "base64").toString("utf8");
      const payload = JSON.parse(json);
      return payload && typeof payload === "object" ? payload : null;
    } catch (_) {
      return null;
    }
  }

  function readWorkspaceSession(storage, nowMs) {
    const now = Number(nowMs || Date.now());
    const session = parseJson(storage.getItem(SESSION_KEY));
    const identity = parseJson(storage.getItem(IDENTITY_KEY));
    if (!session) {
      return { authenticated: false, reason: identity ? "identity_without_session" : "missing_session", token: "" };
    }
    if (!session.id || typeof session.id !== "string") {
      return { authenticated: false, reason: "session_id_missing", token: "" };
    }
    const expiresAt = Number(session.expiresAt || 0);
    if (!Number.isFinite(expiresAt) || expiresAt <= 0 || now >= expiresAt) {
      return { authenticated: false, reason: "session_expired", token: "" };
    }
    if (!identity) {
      return { authenticated: false, reason: "missing_identity", token: "" };
    }
    const token = String(identity.accessToken || identity.access_token || "").trim();
    if (!token) {
      return { authenticated: false, reason: "identity_without_token", token: "" };
    }
    const payload = decodeJwtPayload(token);
    const exp = Number(payload && payload.exp ? payload.exp : 0);
    if (!payload || !Number.isFinite(exp) || exp <= 0) {
      return { authenticated: false, reason: "token_not_jwt", token: "" };
    }
    if (now >= exp * 1000) {
      return {
        authenticated: false,
        reason: "token_expired",
        token: "",
        refreshToken: String(identity.refreshToken || identity.refresh_token || "").trim(),
        sessionValid: true,
      };
    }
    return {
      authenticated: true,
      reason: "workspace_session",
      token,
      refreshToken: String(identity.refreshToken || identity.refresh_token || "").trim(),
      sessionValid: true,
    };
  }

  function browserStorage() {
    return global.localStorage;
  }

  async function refreshExpiredAccessToken(storage, state) {
    if (!state || state.reason !== "token_expired" || !state.sessionValid || !state.refreshToken) {
      return "";
    }
    const response = await fetch("/api/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: state.refreshToken }),
    });
    if (!response.ok) return "";
    const payload = await response.json();
    const next = String(payload.access_token || "").trim();
    if (!next || !decodeJwtPayload(next)) return "";
    const identity = parseJson(storage.getItem(IDENTITY_KEY)) || {};
    identity.accessToken = next;
    identity.access_token = next;
    if (payload.expires_in) {
      identity.tokenExpiresAt = Date.now() + Number(payload.expires_in) * 1000;
    }
    storage.setItem(IDENTITY_KEY, JSON.stringify(identity));
    const checked = readWorkspaceSession(storage, Date.now());
    return checked.authenticated ? checked.token : "";
  }

  async function accessToken() {
    const storage = browserStorage();
    const state = readWorkspaceSession(storage, Date.now());
    if (state.authenticated) return state.token;
    if (state.reason === "token_expired") {
      return refreshExpiredAccessToken(storage, state);
    }
    return "";
  }

  async function logout() {
    const storage = browserStorage();
    const identity = parseJson(storage.getItem(IDENTITY_KEY)) || {};
    const refresh = String(identity.refreshToken || identity.refresh_token || "").trim();
    if (refresh) {
      try {
        await fetch("/api/auth/logout", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refresh }),
        });
      } catch (_) {}
    }
    storage.removeItem(SESSION_KEY);
    storage.removeItem(IDENTITY_KEY);
    storage.removeItem(RUNTIME_KEY);
  }

  const api = {
    SESSION_KEY,
    IDENTITY_KEY,
    readWorkspaceSession,
    accessToken,
    logout,
  };

  global.AmiCorOwnerSession = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
}(typeof window !== "undefined" ? window : global));
