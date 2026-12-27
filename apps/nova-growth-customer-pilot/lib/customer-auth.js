import crypto from "node:crypto";
import net from "node:net";
import { sql, withTransaction } from "./db.js";
import { exposeError } from "./errors.js";
import { liveBillingAuthorized } from "./stripe.js";
import { enrollmentAuthorizedForNewTenant } from "./pilot-store.js";
import { getIdentity } from "../cursor/identity.js";

export const SESSION_COOKIE = "nova_growth_session";
const SESSION_TTL_MS = 12 * 60 * 60 * 1000;
const SCRYPT_N = 16384;
const SCRYPT_R = 8;
const SCRYPT_P = 1;
const SCRYPT_KEYLEN = 32;
const MIN_PASSWORD_LEN = 12;
const MAX_PASSWORD_LEN = 128;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const loginBuckets = new Map();

function id(prefix) {
  return `${prefix}_${crypto.randomUUID().replace(/-/g, "").slice(0, 12)}`;
}

function normalizeEmail(value) {
  return String(value || "")
    .trim()
    .toLowerCase();
}

function ownerAllowlist() {
  return (
    process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST ||
    process.env.NOVA_GROWTH_ALLOWED_OWNER_EMAILS ||
    ""
  )
    .split(/[,;\s]+/)
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);
}

export function emailIsOwnerAllowlisted(email) {
  const normalized = normalizeEmail(email);
  return Boolean(normalized) && ownerAllowlist().includes(normalized);
}

function assertEmail(email) {
  const normalized = normalizeEmail(email);
  if (!normalized || normalized.length > 254 || !EMAIL_RE.test(normalized)) {
    throw exposeError("invalid_email", 400);
  }
  return normalized;
}

function assertPassword(password) {
  const value = String(password || "");
  if (value.length < MIN_PASSWORD_LEN) throw exposeError("password_too_short", 400);
  if (value.length > MAX_PASSWORD_LEN) throw exposeError("password_too_long", 400);
  return value;
}

function hashPassword(password) {
  const salt = crypto.randomBytes(16);
  const hash = crypto.scryptSync(password, salt, SCRYPT_KEYLEN, {
    N: SCRYPT_N,
    r: SCRYPT_R,
    p: SCRYPT_P,
  });
  return `scrypt$${SCRYPT_N}$${SCRYPT_R}$${SCRYPT_P}$${salt.toString("base64url")}$${hash.toString("base64url")}`;
}

function verifyPassword(password, stored) {
  const parts = String(stored || "").split("$");
  if (parts.length !== 6 || parts[0] !== "scrypt") return false;
  const n = Number(parts[1]);
  const r = Number(parts[2]);
  const p = Number(parts[3]);
  const salt = Buffer.from(parts[4], "base64url");
  const expected = Buffer.from(parts[5], "base64url");
  if (!Number.isFinite(n) || !Number.isFinite(r) || !Number.isFinite(p) || expected.length !== SCRYPT_KEYLEN) {
    return false;
  }
  const actual = crypto.scryptSync(password, salt, expected.length, { N: n, r, p });
  return actual.length === expected.length && crypto.timingSafeEqual(actual, expected);
}

function hashToken(token) {
  return crypto.createHash("sha256").update(token).digest("hex");
}

function cookieSecure() {
  // Published HTTPS hosts run as production. Local HTTP verification must be
  // able to keep the session cookie without the Secure flag.
  return process.env.NODE_ENV === "production" && process.env.NOVA_GROWTH_COOKIE_SECURE !== "0";
}

export function sessionCookieHeader(token, { clear = false } = {}) {
  const parts = [
    `${SESSION_COOKIE}=${clear ? "" : token}`,
    "Path=/",
    "HttpOnly",
    "SameSite=Lax",
    clear ? "Max-Age=0" : `Max-Age=${Math.floor(SESSION_TTL_MS / 1000)}`,
  ];
  if (cookieSecure()) parts.push("Secure");
  return parts.join("; ");
}

function readCookie(request, name) {
  const header = request?.headers?.get?.("cookie") || "";
  for (const part of header.split(";")) {
    const trimmed = part.trim();
    if (!trimmed) continue;
    const eq = trimmed.indexOf("=");
    if (eq <= 0) continue;
    if (trimmed.slice(0, eq) === name) return trimmed.slice(eq + 1);
  }
  return "";
}

function validIp(value) {
  return net.isIP(String(value || "").trim()) !== 0;
}

/**
 * Trust the address a single proxy hop appends. The left-most X-Forwarded-For
 * value is client-controlled and is never used as the rate-limit key.
 * A malformed forwarded header, or X-Real-IP that disagrees with that hop, fails closed.
 */
export function authClientKey(request) {
  const forwarded = String(request.headers.get("x-forwarded-for") || "").trim();
  const real = String(request.headers.get("x-real-ip") || "").trim();
  if (forwarded) {
    const hops = forwarded
      .split(",")
      .map((part) => part.trim())
      .filter(Boolean);
    if (!hops.length || hops.some((hop) => !validIp(hop))) {
      throw exposeError("untrusted_forwarded_header", 400);
    }
    const observed = hops[hops.length - 1];
    if (real && (!validIp(real) || real !== observed)) {
      throw exposeError("untrusted_forwarded_header", 400);
    }
    return observed.slice(0, 128);
  }
  if (real) {
    if (!validIp(real)) throw exposeError("untrusted_forwarded_header", 400);
    return real.slice(0, 128);
  }
  return "direct";
}

export function resetAuthRateLimitForTests() {
  loginBuckets.clear();
}

export function enforceAuthRateLimit(request) {
  const key = authClientKey(request);
  const now = Date.now();
  let bucket = loginBuckets.get(key);
  if (!bucket || bucket.resetAt <= now) {
    bucket = { count: 0, resetAt: now + 15 * 60_000 };
    loginBuckets.set(key, bucket);
  }
  bucket.count += 1;
  if (bucket.count > 20) {
    throw exposeError("rate_limited", 429);
  }
}

function orgIdFor(sub) {
  return `pilot-org-${crypto.createHash("sha256").update(sub).digest("hex").slice(0, 16)}`;
}

async function provisionPilotAccount({ ownerSub, email, role, businessName }, query = sql) {
  const org = orgIdFor(ownerSub);
  const rows = await query(
    `insert into pilot_accounts (owner_sub, org_id, business_name, owner_email, account_role)
     values ($1,$2,$3,$4,$5)
     on conflict (owner_sub) do update set
       owner_email = coalesce(pilot_accounts.owner_email, excluded.owner_email),
       account_role = excluded.account_role
     returning *`,
    [ownerSub, org, businessName, email, role],
  );
  if (role !== "customer") {
    for (const kind of ["prospecting", "reply"]) {
      await query(
        `insert into pilot_schedules (org_id, window_kind, enabled, next_due_at)
         values ($1,$2,true,now())
         on conflict do nothing`,
        [org, kind],
      );
    }
  }
  return rows[0];
}

async function resolveOwnerTenant(email, query = sql) {
  const byEmail = await query(
    `select * from pilot_accounts
     where lower(coalesce(owner_email, '')) = $1
       and coalesce(account_role, 'owner') = 'owner'
     limit 1`,
    [email],
  );
  if (byEmail[0]) return byEmail[0];

  const ranked = await query(
    `select a.*,
            (select count(*)::int from pilot_leads l
              where l.org_id=a.org_id and coalesce(l.is_synthetic,false)=false) as genuine
     from pilot_accounts a
     where coalesce(a.account_role, 'owner') = 'owner'
     order by genuine desc, a.created_at asc
     limit 1`,
  );
  if (ranked[0]) {
    await query(
      `update pilot_accounts
       set owner_email = $2
       where org_id = $1 and (owner_email is null or owner_email = '')`,
      [ranked[0].org_id, email],
    );
    return { ...ranked[0], owner_email: email };
  }
  return null;
}

function identityFromLogin(row) {
  return {
    verified: true,
    simulated: false,
    kind: "person",
    sub: row.owner_sub,
    email: row.email,
    emailVerified: true,
    name: row.email,
    growth_role: row.role,
    growth_account_id: row.id,
    organization_id: row.org_id,
    auth_source: "growth_session",
    appVisibility: "public",
  };
}

async function createSession(accountId, query = sql) {
  const token = crypto.randomBytes(32).toString("base64url");
  const sessionId = id("ses");
  const expires = new Date(Date.now() + SESSION_TTL_MS).toISOString();
  const accounts = await query(
    `select credential_version from growth_login_accounts where id=$1 limit 1`,
    [accountId],
  );
  const version = Number(accounts[0]?.credential_version || 1);
  await query(
    `insert into growth_sessions (id, account_id, token_hash, expires_at, credential_version)
     values ($1,$2,$3,$4,$5)`,
    [sessionId, accountId, hashToken(token), expires, version],
  );
  return { token, expires_at: expires, session_id: sessionId };
}

export async function identityFromGrowthSession(request) {
  const token = readCookie(request, SESSION_COOKIE);
  if (!token) return null;
  const rows = await sql(
    `select s.id as session_id, s.expires_at, s.credential_version as session_credential_version, a.*
     from growth_sessions s
     join growth_login_accounts a on a.id = s.account_id
     where s.token_hash = $1
     limit 1`,
    [hashToken(token)],
  );
  const row = rows[0];
  if (!row) return null;
  if (new Date(row.expires_at).getTime() <= Date.now()) {
    await sql(`delete from growth_sessions where id=$1`, [row.session_id]);
    return null;
  }
  if (Number(row.session_credential_version || 1) !== Number(row.credential_version || 1)) {
    await sql(`delete from growth_sessions where id=$1`, [row.session_id]);
    return null;
  }
  if (row.role === "owner" && ownerAllowlist().length && !emailIsOwnerAllowlisted(row.email)) {
    await sql(`delete from growth_sessions where id=$1`, [row.session_id]);
    return null;
  }
  if (row.role === "owner" && ownerAllowlist().length === 0) {
    await sql(`delete from growth_sessions where id=$1`, [row.session_id]);
    return null;
  }
  return identityFromLogin(row);
}

export async function bindVerifiedOwnerIdentity(grok, sessionIdentity = null) {
  if (!grok?.verified || grok.simulated || grok.kind === "key") return null;
  if (grok.emailVerified !== true || !emailIsOwnerAllowlisted(grok.email)) return null;
  const email = normalizeEmail(grok.email);
  const loginRows = await sql(
    `select id, email, org_id, owner_sub from growth_login_accounts
     where lower(email)=$1 and role='owner' limit 1`,
    [email],
  );
  const emailAccounts = await sql(
    `select org_id, owner_sub, owner_email from pilot_accounts
     where lower(coalesce(owner_email, ''))=$1
       and coalesce(account_role, 'owner')='owner'`,
    [email],
  );
  if (emailAccounts.length > 1) throw exposeError("owner_tenant_mismatch", 403);
  const mappedOrg = loginRows[0]?.org_id || emailAccounts[0]?.org_id || null;
  const mappedSub = loginRows[0]?.owner_sub || emailAccounts[0]?.owner_sub || null;
  if (loginRows[0] && emailAccounts[0] && loginRows[0].org_id !== emailAccounts[0].org_id) {
    throw exposeError("owner_tenant_mismatch", 403);
  }
  if (grok.sub) {
    const bySub = await sql(
      `select org_id, owner_email, account_role from pilot_accounts where owner_sub=$1 limit 1`,
      [grok.sub],
    );
    const subRole = String(bySub[0]?.account_role || "owner");
    if (bySub[0] && mappedOrg && bySub[0].org_id !== mappedOrg && subRole === "owner") {
      throw exposeError("owner_tenant_mismatch", 403);
    }
  }
  if (sessionIdentity) {
    const sessionEmail = normalizeEmail(sessionIdentity.email);
    if (
      sessionIdentity.growth_role !== "owner" ||
      sessionEmail !== email ||
      (mappedOrg && sessionIdentity.organization_id !== mappedOrg)
    ) {
      throw exposeError("owner_tenant_mismatch", 403);
    }
  }
  let organizationId = mappedOrg;
  if (!organizationId && grok.sub) {
    const bySub = await sql(
      `select org_id, account_role from pilot_accounts where owner_sub=$1 limit 1`,
      [grok.sub],
    );
    if (bySub[0] && String(bySub[0].account_role || "owner") === "owner") {
      organizationId = bySub[0].org_id;
    }
  }
  return {
    ...grok,
    sub: mappedSub || grok.sub,
    email,
    emailVerified: true,
    growth_role: "owner",
    organization_id: organizationId,
    auth_source: "grok",
    grok_sub: grok.sub || null,
  };
}

export async function publicSession(request) {
  const grok = await getIdentity(request);
  const sessionIdentity = await identityFromGrowthSession(request);
  if (
    grok?.verified &&
    !grok.simulated &&
    grok.emailVerified === true &&
    emailIsOwnerAllowlisted(grok.email)
  ) {
    const bound = await bindVerifiedOwnerIdentity(grok, sessionIdentity);
    return {
      authenticated: true,
      role: "owner",
      email: bound?.email || grok.email || null,
      organization_id: bound?.organization_id || null,
      stripe_live_authorized: liveBillingAuthorized(),
      auth_source: "grok",
    };
  }
  const identity = sessionIdentity;
  if (!identity) {
    return {
      authenticated: false,
      role: null,
      email: null,
      organization_id: null,
      stripe_live_authorized: liveBillingAuthorized(),
    };
  }
  return {
    authenticated: true,
    role: identity.growth_role,
    email: identity.email,
    organization_id: identity.organization_id,
    stripe_live_authorized: liveBillingAuthorized(),
  };
}

export async function registerGrowthAccount({ email, password, businessName, roleHint }) {
  const normalized = assertEmail(email);
  const secret = assertPassword(password);
  const existing = await sql(
    `select id from growth_login_accounts where lower(email)=$1 limit 1`,
    [normalized],
  );
  if (existing[0]) throw exposeError("account_exists", 409);

  if (roleHint === "owner") {
    throw exposeError("owner_enrollment_not_authorized", 403);
  }
  if (emailIsOwnerAllowlisted(normalized)) {
    throw exposeError("owner_email_reserved", 403);
  }

  const ownerSub = `growth-customer-${crypto.createHash("sha256").update(normalized).digest("hex").slice(0, 24)}`;
  const tenant = await provisionPilotAccount({
    ownerSub,
    email: normalized,
    role: "customer",
    businessName: String(businessName || "Growth customer").slice(0, 160),
  });

  const accountId = id("gla");
  await sql(
    `insert into growth_login_accounts (id, email, password_hash, role, org_id, owner_sub)
     values ($1,$2,$3,$4,$5,$6)`,
    [accountId, normalized, hashPassword(secret), "customer", tenant.org_id, tenant.owner_sub],
  );
  const session = await createSession(accountId);
  return {
    authenticated: true,
    role: "customer",
    email: normalized,
    organization_id: tenant.org_id,
    session,
    stripe_live_authorized: liveBillingAuthorized(),
  };
}

export async function setupOwnerGrowthAccount({ email, password, grokIdentity }) {
  const normalized = assertEmail(email);
  const secret = assertPassword(password);
  if (!grokIdentity?.verified || grokIdentity.simulated) {
    throw exposeError("owner_identity_required", 403);
  }
  if (grokIdentity.emailVerified !== true) {
    throw exposeError("owner_email_unverified", 403);
  }
  const grokEmail = normalizeEmail(grokIdentity.email);
  if (!grokEmail || grokEmail !== normalized || !emailIsOwnerAllowlisted(normalized)) {
    throw exposeError("owner_enrollment_not_authorized", 403);
  }
  try {
    return await withTransaction(async (query) => {
      const existingOwners = await query(
        `select id, email, org_id from growth_login_accounts where role='owner' for update`,
      );
      let replacementOrg = null;
      for (const existingOwner of existingOwners) {
        if (normalizeEmail(existingOwner.email) === normalized) continue;
        if (emailIsOwnerAllowlisted(existingOwner.email)) {
          throw exposeError("owner_account_exists", 409);
        }
        if (replacementOrg && replacementOrg !== existingOwner.org_id) {
          throw exposeError("owner_tenant_mismatch", 403);
        }
        replacementOrg = existingOwner.org_id;
      }

      let tenant = null;
      if (replacementOrg) {
        const rows = await query(`select * from pilot_accounts where org_id=$1 limit 1`, [replacementOrg]);
        if (!rows[0]) throw exposeError("owner_tenant_mismatch", 403);
        tenant = rows[0];
      } else {
        tenant = await resolveOwnerTenant(normalized, query);
      }
      if (!tenant) {
        if (!enrollmentAuthorizedForNewTenant({ email: normalized })) {
          throw exposeError("enrollment_not_authorized", 403);
        }
        const ownerSub =
          grokIdentity.sub ||
          `growth-owner-${crypto.createHash("sha256").update(normalized).digest("hex").slice(0, 24)}`;
        tenant = await provisionPilotAccount(
          {
            ownerSub,
            email: normalized,
            role: "owner",
            businessName: "AMICOR Growth Owner",
          },
          query,
        );
      } else {
        await query(
          `update pilot_accounts
           set owner_email=$2, account_role='owner'
           where org_id=$1`,
          [tenant.org_id, normalized],
        );
      }

      if (grokIdentity.sub) {
        await retireEmptyOwnerTenant(query, {
          ownerSub: grokIdentity.sub,
          keepOrgId: tenant.org_id,
          email: normalized,
        });
      }

      for (const existingOwner of existingOwners) {
        if (normalizeEmail(existingOwner.email) === normalized) continue;
        await query(`delete from growth_sessions where account_id=$1`, [existingOwner.id]);
        await query(`delete from growth_login_accounts where id=$1 and role='owner'`, [existingOwner.id]);
      }
      const existingLogin = await query(
        `select * from growth_login_accounts where lower(email)=$1 limit 1`,
        [normalized],
      );
      let accountId;
      if (existingLogin[0]) {
        accountId = existingLogin[0].id;
        await query(
          `update growth_login_accounts
           set role='owner', org_id=$2, owner_sub=$3, password_hash=$4,
               credential_version = coalesce(credential_version, 1) + 1
           where id=$1`,
          [accountId, tenant.org_id, tenant.owner_sub, hashPassword(secret)],
        );
        await query(`delete from growth_sessions where account_id=$1`, [accountId]);
      } else {
        accountId = id("gla");
        await query(
          `insert into growth_login_accounts (id, email, password_hash, role, org_id, owner_sub)
           values ($1,$2,$3,'owner',$4,$5)`,
          [accountId, normalized, hashPassword(secret), tenant.org_id, tenant.owner_sub],
        );
      }
      const session = await createSession(accountId, query);
      return {
        authenticated: true,
        role: "owner",
        email: normalized,
        organization_id: tenant.org_id,
        session,
        stripe_live_authorized: liveBillingAuthorized(),
      };
    });
  } catch (error) {
    if (error?.code === "23505" || /uq_growth_login_accounts_one_owner|duplicate key/i.test(String(error?.message || ""))) {
      throw exposeError("owner_account_exists", 409);
    }
    throw error;
  }
}

async function retireEmptyOwnerTenant(query, { ownerSub, keepOrgId, email }) {
  const rows = await query(
    `select org_id, owner_email, account_role from pilot_accounts where owner_sub=$1 limit 1`,
    [ownerSub],
  );
  const stray = rows[0];
  if (!stray || stray.org_id === keepOrgId) return;
  const strayEmail = normalizeEmail(stray.owner_email);
  if (strayEmail && strayEmail !== email) {
    throw exposeError("owner_tenant_mismatch", 403);
  }
  const [usage] = await query(
    `select
       (select count(*)::int from pilot_leads where org_id=$1 and coalesce(is_synthetic,false)=false) as genuine,
       (select count(*)::int from pilot_checkouts where org_id=$1) as checkouts`,
    [stray.org_id],
  );
  if (Number(usage?.genuine || 0) > 0 || Number(usage?.checkouts || 0) > 0) {
    throw exposeError("owner_tenant_mismatch", 403);
  }
  await query(
    `update pilot_accounts
     set owner_email=null, account_role='retired'
     where org_id=$1`,
    [stray.org_id],
  );
  await query(`update pilot_schedules set enabled=false where org_id=$1`, [stray.org_id]);
}

export async function loginGrowthAccount({ email, password }) {
  const normalized = assertEmail(email);
  const secret = String(password || "");
  const rows = await sql(
    `select * from growth_login_accounts where lower(email)=$1 limit 1`,
    [normalized],
  );
  const row = rows[0];
  const dummy = hashPassword("invalid-password-placeholder");
  const ok = row ? verifyPassword(secret, row.password_hash) : verifyPassword(secret, dummy);
  if (!row || !ok) throw exposeError("invalid_credentials", 401);
  const freshRows = await sql(
    `select * from growth_login_accounts where id=$1 limit 1`,
    [row.id],
  );
  const fresh = freshRows[0];
  if (
    !fresh ||
    !verifyPassword(secret, fresh.password_hash) ||
    Number(fresh.credential_version || 1) !== Number(row.credential_version || 1)
  ) {
    throw exposeError("invalid_credentials", 401);
  }
  if (fresh.role === "owner" && (!ownerAllowlist().length || !emailIsOwnerAllowlisted(normalized))) {
    throw exposeError("owner_enrollment_not_authorized", 403);
  }
  await sql(`delete from growth_sessions where account_id=$1`, [fresh.id]);
  const session = await createSession(fresh.id);
  const afterRows = await sql(
    `select role, email, org_id, credential_version, password_hash
     from growth_login_accounts where id=$1 limit 1`,
    [fresh.id],
  );
  const after = afterRows[0];
  if (
    !after ||
    !verifyPassword(secret, after.password_hash) ||
    Number(after.credential_version || 1) !== Number(fresh.credential_version || 1)
  ) {
    await sql(`delete from growth_sessions where id=$1`, [session.session_id]);
    throw exposeError("invalid_credentials", 401);
  }
  return {
    authenticated: true,
    role: after.role,
    email: after.email,
    organization_id: after.org_id,
    session,
    stripe_live_authorized: liveBillingAuthorized(),
  };
}

export async function logoutGrowthAccount(request) {
  const token = readCookie(request, SESSION_COOKIE);
  if (token) {
    await sql(`delete from growth_sessions where token_hash=$1`, [hashToken(token)]);
  }
  return { authenticated: false };
}

export async function customerWorkspace(identity) {
  if (identity?.growth_role !== "customer" && identity?.growth_role !== "owner") {
    throw exposeError("unauthorized", 401);
  }
  const org = identity.organization_id;
  if (!org) throw exposeError("unauthorized", 401);
  const checkouts = await sql(
    `select id, offer_id, session_id, status, payment_status, amount_total, stripe_mode, created_at
     from pilot_checkouts where org_id=$1 order by created_at desc limit 50`,
    [org],
  );
  const paid = checkouts.filter((row) => row.payment_status === "paid");
  return {
    role: identity.growth_role,
    email: identity.email,
    organization_id: org,
    stripe_live_authorized: liveBillingAuthorized(),
    offers: [
      {
        offer_id: "growth_website_audit_49",
        label: "Website Audit",
        amount_cents: 4900,
        billing: "one_time",
      },
      {
        offer_id: "growth_monthly_marketing_99",
        label: "Monthly Marketing",
        amount_cents: 9900,
        billing: "month",
      },
    ],
    checkouts,
    fulfillment: paid.map((row) => ({
      offer_id: row.offer_id,
      session_id: row.session_id,
      status: row.status,
      payment_status: row.payment_status,
      amount_total: row.amount_total,
      stripe_mode: row.stripe_mode,
    })),
    automatic_outreach_authorized: false,
    customer_charged: false,
  };
}
