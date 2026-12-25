import crypto from "node:crypto";
import { sql } from "./db.js";
import { exposeError } from "./errors.js";
import { resolveEnterpriseApiBase } from "./pilot-store.js";

export const OWNER_SESSION_COOKIE = "nova_growth_owner_session";
const SESSION_TTL_MS = 12 * 60 * 60 * 1000;
const LOGIN_WINDOW_MS = 15 * 60 * 1000;
const LOGIN_MAX_ATTEMPTS = 8;
const loginAttempts = globalThis;

function attempts() {
  loginAttempts.growthOwnerLoginAttempts ??= new Map();
  return loginAttempts.growthOwnerLoginAttempts;
}

function normalizeEmail(raw) {
  return String(raw || "")
    .trim()
    .toLowerCase();
}

export function ownerEmailAllowlist() {
  const raw = (
    process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST ||
    process.env.NOVA_GROWTH_ALLOWED_OWNER_EMAILS ||
    ""
  ).trim();
  if (!raw) return [];
  return raw
    .split(/[,;\s]+/)
    .map((item) => item.trim().toLowerCase())
    .filter(Boolean);
}

export function emailOnOwnerAllowlist(email) {
  const allowed = ownerEmailAllowlist();
  if (!allowed.length) {
    return process.env.NODE_ENV !== "production";
  }
  return allowed.includes(normalizeEmail(email));
}

function cookieSecure(request) {
  try {
    return new URL(request.url).protocol === "https:";
  } catch {
    return process.env.NODE_ENV === "production";
  }
}

export function readCookie(request, name) {
  const header = request.headers.get("cookie") || "";
  for (const part of header.split(";")) {
    const idx = part.indexOf("=");
    if (idx < 0) continue;
    const key = part.slice(0, idx).trim();
    if (key === name) return decodeURIComponent(part.slice(idx + 1).trim());
  }
  return "";
}

export function sessionCookieHeader(token, request, { clear = false } = {}) {
  const secure = cookieSecure(request) ? "; Secure" : "";
  if (clear) {
    return `${OWNER_SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0${secure}`;
  }
  const maxAge = Math.floor(SESSION_TTL_MS / 1000);
  return `${OWNER_SESSION_COOKIE}=${encodeURIComponent(token)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${maxAge}${secure}`;
}

async function sessionPepper() {
  const rows = await sql(`select value from pilot_app_secrets where name=$1`, ["owner_session_pepper"]);
  if (rows[0]?.value) return rows[0].value;
  const generated = crypto.randomBytes(32).toString("hex");
  await sql(
    `insert into pilot_app_secrets (name, value) values ($1,$2)
     on conflict (name) do nothing`,
    ["owner_session_pepper", generated],
  );
  const again = await sql(`select value from pilot_app_secrets where name=$1`, ["owner_session_pepper"]);
  return again[0]?.value || generated;
}

async function hashToken(token) {
  const pepper = await sessionPepper();
  return crypto.createHmac("sha256", pepper).update(String(token), "utf8").digest("hex");
}

async function rateLimitLogin(key) {
  const bucket = crypto.createHash("sha256").update(String(key || "anon"), "utf8").digest("hex");
  const now = Date.now();
  try {
    const windowSeconds = Math.floor(LOGIN_WINDOW_MS / 1000);
    const rows = await sql(
      `insert into pilot_owner_login_attempts (bucket, attempt_count, window_started_at)
       values ($1, 1, now())
       on conflict (bucket) do update set
         attempt_count = case
           when pilot_owner_login_attempts.window_started_at < now() - ($2 || ' seconds')::interval
           then 1
           else pilot_owner_login_attempts.attempt_count + 1
         end,
         window_started_at = case
           when pilot_owner_login_attempts.window_started_at < now() - ($2 || ' seconds')::interval
           then now()
           else pilot_owner_login_attempts.window_started_at
         end
       returning attempt_count`,
      [bucket, String(windowSeconds)],
    );
    if (Number(rows[0]?.attempt_count || 0) > LOGIN_MAX_ATTEMPTS) {
      throw exposeError("owner_login_rate_limited", 429);
    }
    return;
  } catch (error) {
    if (error?.expose) throw error;
    // Existing durable store unavailable: keep the in-process limiter and
    // do not treat that fallback as multi-instance protection.
  }
  const map = attempts();
  const row = map.get(bucket) || { count: 0, start: now };
  if (now - row.start > LOGIN_WINDOW_MS) {
    row.count = 0;
    row.start = now;
  }
  row.count += 1;
  map.set(bucket, row);
  if (row.count > LOGIN_MAX_ATTEMPTS) {
    throw exposeError("owner_login_rate_limited", 429);
  }
}

export async function verifyHealthIsfOwnerLogin({ email, password, fetchImpl = fetch } = {}) {
  const normalized = normalizeEmail(email);
  const secret = String(password || "");
  if (!normalized || !secret) {
    throw exposeError("invalid_owner_credentials", 401);
  }
  const base = resolveEnterpriseApiBase();
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 12_000);
  let res;
  try {
    res = await fetchImpl(`${base}/api/auth/login`, {
      method: "POST",
      headers: { "content-type": "application/json", accept: "application/json" },
      body: JSON.stringify({ email: normalized, password: secret }),
      signal: ctrl.signal,
    });
  } catch {
    throw exposeError("owner_login_upstream_unavailable", 503);
  } finally {
    clearTimeout(timer);
  }
  if (res.status === 401 || res.status === 403) {
    throw exposeError("invalid_owner_credentials", 401);
  }
  if (!res.ok) {
    throw exposeError("owner_login_upstream_unavailable", 503);
  }
  const body = await res.json().catch(() => ({}));
  const verifiedEmail = normalizeEmail(body?.email || normalized);
  const userId = String(body?.user_id || "").trim();
  if (!verifiedEmail || !userId) {
    throw exposeError("invalid_owner_credentials", 401);
  }
  return {
    email: verifiedEmail,
    user_id: userId,
    organization_id: body?.organization_id || null,
  };
}

export async function resolveOwnerAccount({ email, userId }) {
  const normalized = normalizeEmail(email);
  const byEmail = await sql(
    `select * from pilot_accounts where lower(owner_email)=$1 order by created_at asc limit 1`,
    [normalized],
  ).catch(() => []);
  if (byEmail[0]) return byEmail[0];

  const isfSub = `isf:${userId}`;
  const byIsf = await sql(`select * from pilot_accounts where owner_sub=$1`, [isfSub]);
  if (byIsf[0]) return byIsf[0];

  // Fail closed. Never infer a tenant from lead count, age, or "only account".
  return null;
}

export async function createOwnerSession({ ownerSub, email }) {
  const token = crypto.randomBytes(32).toString("hex");
  const tokenHash = await hashToken(token);
  const expires = new Date(Date.now() + SESSION_TTL_MS).toISOString();
  await sql(`delete from pilot_owner_sessions where expires_at < now()`);
  await sql(
    `insert into pilot_owner_sessions (token_hash, owner_sub, email, expires_at)
     values ($1,$2,$3,$4)`,
    [tokenHash, ownerSub, normalizeEmail(email), expires],
  );
  return { token, expires_at: expires };
}

export async function ownerIdentityFromRequest(request) {
  const token = readCookie(request, OWNER_SESSION_COOKIE);
  if (!token) return null;
  const tokenHash = await hashToken(token);
  const rows = await sql(
    `select owner_sub, email, expires_at from pilot_owner_sessions
     where token_hash=$1 and expires_at > now()`,
    [tokenHash],
  );
  if (!rows[0]) return null;
  return {
    kind: "person",
    sub: rows[0].owner_sub,
    email: rows[0].email,
    emailVerified: true,
    name: "Growth owner",
    verified: true,
    auth_source: "health_isf_owner_session",
  };
}

export async function destroyOwnerSession(request) {
  const token = readCookie(request, OWNER_SESSION_COOKIE);
  if (!token) return;
  const tokenHash = await hashToken(token);
  await sql(`delete from pilot_owner_sessions where token_hash=$1`, [tokenHash]);
}

export async function loginOwner({ email, password, clientKey = "anon", fetchImpl = fetch } = {}) {
  await rateLimitLogin(String(clientKey || "anon").slice(0, 120));
  if (!emailOnOwnerAllowlist(email)) {
    throw exposeError("owner_email_not_allowlisted", 403);
  }
  const verified = await verifyHealthIsfOwnerLogin({ email, password, fetchImpl });
  if (!emailOnOwnerAllowlist(verified.email)) {
    throw exposeError("owner_email_not_allowlisted", 403);
  }
  const account = await resolveOwnerAccount({ email: verified.email, userId: verified.user_id });
  if (!account) {
    throw exposeError("owner_tenant_mapping_required", 403);
  }
  const session = await createOwnerSession({ ownerSub: account.owner_sub, email: verified.email });
  return {
    ok: true,
    email: verified.email,
    organization_id: account.org_id,
    expires_at: session.expires_at,
    token: session.token,
    auth_source: "health_isf_password",
    cursor_identity_required: false,
  };
}
