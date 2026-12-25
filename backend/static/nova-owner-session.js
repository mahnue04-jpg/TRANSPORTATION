"use strict";
/**
 * Owner-page gate for the existing Workspace session.
 *
 * Runtime-host checks, token refresh, and logout use AmiCorSession from
 * /static/ux/sessionManager.js. This gate reads both storage records itself,
 * because the session manager token fallback can accept an identity record
 * alone as a session.
 *
 * amicor_session holds id, expiresAt, runtimeHost.
 * amicor_identity holds the hydrated identity, including accessToken.
 * An identity object alone is not authentication.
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

  function workspaceSession() {
    return global.AmiCorSession || null;
  }

  function runtimeAccepted(storage, session, identity) {
    const manager = workspaceSession();
    if (!manager || typeof manager.runtimeCompatible !== "function") {
      return false;
    }
    if (session && !manager.runtimeCompatible(session, storage)) return false;
    if (identity && !manager.runtimeCompatible(identity, storage)) return false;
    return true;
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
    if (!runtimeAccepted(storage, session, identity)) {
      return { authenticated: false, reason: "runtime_mismatch", token: "" };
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
    const refreshToken = String(identity.refreshToken || identity.refresh_token || "").trim();
    if (now >= exp * 1000) {
      return {
        authenticated: false,
        reason: "token_expired",
        token: "",
        refreshToken,
        sessionId: session.id,
        sessionValid: true,
      };
    }
    return {
      authenticated: true,
      reason: "workspace_session",
      token,
      refreshToken,
      sessionId: session.id,
      sessionValid: true,
    };
  }

  function browserStorage() {
    return global.localStorage;
  }

  async function accessToken() {
    const storage = browserStorage();
    const state = readWorkspaceSession(storage, Date.now());
    if (state.authenticated) return state.token;
    if (state.reason === "runtime_mismatch") {
      const manager = workspaceSession();
      if (manager && typeof manager.restore === "function") manager.restore();
      return "";
    }
    if (state.reason !== "token_expired" || !state.sessionValid || !state.refreshToken) {
      return "";
    }
    const manager = workspaceSession();
    if (!manager || typeof manager.refreshAccessToken !== "function") return "";
    manager.restore();
    const refreshed = await manager.refreshAccessToken(true);
    if (!refreshed) return "";
    const checked = readWorkspaceSession(storage, Date.now());
    if (!checked.authenticated || checked.sessionId !== state.sessionId) return "";
    return checked.token;
  }

  async function logout() {
    const storage = browserStorage();
    const manager = workspaceSession();
    if (manager && typeof manager.logout === "function") {
      await manager.logout();
    } else {
      storage.removeItem(SESSION_KEY);
      storage.removeItem(IDENTITY_KEY);
      storage.removeItem(RUNTIME_KEY);
    }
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
