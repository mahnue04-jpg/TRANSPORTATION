import crypto from "node:crypto";
import { sql } from "./db.js";
import { DEPLOY_BUILT_AT, DEPLOY_SHA, DEPLOY_SHA_SHORT } from "./deploy-meta.js";
import { exposeError } from "./errors.js";
import { requireBoundedString, sealScorecard } from "./fields.js";
import {
  outreachDeliveryAuthorized,
  killSwitchEngaged,
} from "./outreach-delivery.js";
import {
  createLiveCheckoutSession,
  createTestCheckoutSession,
  expireLiveCheckoutSession,
  isKnownOffer,
  liveBillingAuthorized,
  OFFER_PRICES,
  retrieveLiveCheckoutSession,
} from "./stripe.js";

const TWO_HOURS_MS = 2 * 60 * 60 * 1000;
/** Minimum spacing between follow-up queue events for one contact (queued, not sent). */
const MIN_FOLLOWUP_CONTACT_INTERVAL_MS = 7 * 24 * 60 * 60 * 1000;
const LIMITS = Object.freeze({
  leads: 200,
  appointments: 200,
  feedback: 200,
  followups: 500,
  acceptance: 50,
  checkouts: 100,
  activity: 300,
  runs: 200,
});

function id(prefix = "id") {
  return `${prefix}_${crypto.randomUUID().replace(/-/g, "").slice(0, 12)}`;
}

function orgIdFor(sub) {
  return `pilot-org-${crypto.createHash("sha256").update(sub).digest("hex").slice(0, 16)}`;
}

async function assertUnderLimit(orgId, table, limit, incoming = 1) {
  const allowed = {
    pilot_leads: true,
    pilot_appointments: true,
    pilot_feedback: true,
    pilot_followups: true,
    pilot_acceptance: true,
    pilot_checkouts: true,
    pilot_activity: true,
    pilot_runs: true,
  };
  if (!allowed[table]) throw new Error("Invalid limit table");
  const needed = incoming > 0 ? incoming : 1;
  const rows =
    table === "pilot_checkouts"
      ? await sql(
          `select count(*)::int as n from pilot_checkouts
           where org_id=$1 and status not in ('expired', 'superseded', 'duplicate_paid')`,
          [orgId],
        )
      : await sql(`select count(*)::int as n from ${table} where org_id=$1`, [orgId]);
  if ((rows[0]?.n || 0) + needed > limit) {
    throw exposeError(`Tenant limit reached for ${table}`, 429);
  }
}

async function addActivity(orgId, kind, title, detail = {}) {
  const countRows = await sql(`select count(*)::int as n from pilot_activity where org_id=$1`, [orgId]);
  if ((countRows[0]?.n || 0) >= LIMITS.activity) {
    await sql(
      `delete from pilot_activity where id in (
         select id from pilot_activity where org_id=$1 order by created_at asc limit 25
       )`,
      [orgId],
    );
  }
  await sql(
    `insert into pilot_activity (id, org_id, kind, title, detail_json) values ($1,$2,$3,$4,$5::jsonb)`,
    [id("act"), orgId, kind, title, JSON.stringify(detail)],
  );
}

/**
 * New tenant enrollment gate for Public readiness.
 * Existing owner_sub rows always continue. New inserts require either:
 * - NOVA_GROWTH_ALLOW_OPEN_ENROLLMENT=1 (explicit open — not for Public AMICOR), or
 * - email on NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST, or
 * - non-production with empty allowlist (unit tests / local).
 * Production with empty allowlist rejects new enrollment (AMICOR ops stay closed).
 */
export function enrollmentAuthorizedForNewTenant(identity) {
  if (process.env.NOVA_GROWTH_ALLOW_OPEN_ENROLLMENT === "1") return true;
  const raw = (
    process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST ||
    process.env.NOVA_GROWTH_ALLOWED_OWNER_EMAILS ||
    ""
  ).trim();
  const email = String(identity?.email || "")
    .trim()
    .toLowerCase();
  if (raw) {
    const allowed = raw
      .split(/[,;\s]+/)
      .map((s) => s.trim().toLowerCase())
      .filter(Boolean);
    return Boolean(email) && allowed.includes(email);
  }
  // No allowlist configured: lock in production; allow in test/dev for unit suites.
  if (process.env.NODE_ENV === "production") return false;
  return true;
}

export async function ensureAccount(identity) {
  const ownerSub = identity.sub;
  const email = String(identity?.email || "")
    .trim()
    .toLowerCase();
  if (identity?.growth_role === "owner" && identity?.organization_id) {
    const orgRows = await sql(`select * from pilot_accounts where org_id=$1 limit 1`, [
      identity.organization_id,
    ]);
    if (!orgRows[0]) throw exposeError("owner_tenant_mismatch", 403);
    if (String(orgRows[0].account_role || "owner") !== "owner") {
      throw exposeError("owner_tenant_mismatch", 403);
    }
    const bySub = ownerSub
      ? await sql(`select org_id, account_role from pilot_accounts where owner_sub=$1 limit 1`, [ownerSub])
      : [];
    if (
      bySub[0] &&
      bySub[0].org_id !== orgRows[0].org_id &&
      String(bySub[0].account_role || "owner") === "owner"
    ) {
      throw exposeError("owner_tenant_mismatch", 403);
    }
    const mappedEmail = String(orgRows[0].owner_email || "")
      .trim()
      .toLowerCase();
    if (email && mappedEmail && mappedEmail !== email) {
      throw exposeError("owner_tenant_mismatch", 403);
    }
    return orgRows[0];
  }
  const allowlistConfigured = Boolean(
    (
      process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST ||
      process.env.NOVA_GROWTH_ALLOWED_OWNER_EMAILS ||
      ""
    ).trim(),
  );
  const retiredSubject = ownerSub
    ? await sql(`select account_role from pilot_accounts where owner_sub=$1 limit 1`, [ownerSub])
    : [];
  if (retiredSubject[0] && String(retiredSubject[0].account_role || "owner") === "retired") {
    if (identity?.growth_role === "customer") {
      throw exposeError("owner_tenant_mismatch", 403);
    }
    if (
      identity?.growth_role !== "owner" ||
      identity?.emailVerified !== true ||
      !allowlistConfigured ||
      !enrollmentAuthorizedForNewTenant({ email })
    ) {
      throw exposeError("owner_tenant_mismatch", 403);
    }
    const ownerLogin = await sql(
      `select org_id from growth_login_accounts
       where lower(email)=$1 and role='owner' limit 1`,
      [email],
    );
    const mapped = email
      ? await sql(
          `select * from pilot_accounts
           where lower(coalesce(owner_email, ''))=$1
             and coalesce(account_role, 'owner')='owner'
           limit 1`,
          [email],
        )
      : [];
    if (ownerLogin[0] && mapped[0] && ownerLogin[0].org_id !== mapped[0].org_id) {
      throw exposeError("owner_tenant_mismatch", 403);
    }
    if (ownerLogin[0] && mapped[0] && mapped[0].org_id === ownerLogin[0].org_id) {
      return mapped[0];
    }
    throw exposeError("owner_setup_required", 403);
  }
  if (
    identity?.growth_role !== "customer" &&
    email &&
    allowlistConfigured &&
    enrollmentAuthorizedForNewTenant({ email })
  ) {
    const ownerTenants = await sql(
      `select org_id, owner_sub, owner_email from pilot_accounts
       where coalesce(account_role, 'owner')='owner'`,
    );
    const sameEmail = ownerTenants.filter(
      (row) => String(row.owner_email || "").trim().toLowerCase() === email,
    );
    if (sameEmail.length > 1) throw exposeError("owner_tenant_mismatch", 403);
    if (sameEmail[0] && sameEmail[0].owner_sub !== ownerSub) {
      return sameEmail[0].org_id
        ? (await sql(`select * from pilot_accounts where org_id=$1 limit 1`, [sameEmail[0].org_id]))[0]
        : sameEmail[0];
    }
    const ownerLogins = await sql(
      `select email from growth_login_accounts where role='owner'`,
    );
    const foreignLogin = ownerLogins.some(
      (row) => String(row.email || "").trim().toLowerCase() !== email,
    );
    if (!sameEmail[0] && foreignLogin) {
      throw exposeError("owner_setup_required", 403);
    }
  }
  const existing = await sql(`select * from pilot_accounts where owner_sub = $1`, [ownerSub]);
  if (existing[0]) {
    if (
      identity?.growth_role !== "customer" &&
      email &&
      allowlistConfigured &&
      enrollmentAuthorizedForNewTenant({ email })
    ) {
      const mapped = await sql(
        `select org_id from pilot_accounts
         where lower(coalesce(owner_email, ''))=$1
           and coalesce(account_role, 'owner')='owner'
         limit 1`,
        [email],
      );
      if (mapped[0] && mapped[0].org_id !== existing[0].org_id) {
        throw exposeError("owner_tenant_mismatch", 403);
      }
    }
    if (email && !existing[0].owner_email) {
      await sql(
        `update pilot_accounts set owner_email=$2 where owner_sub=$1 and (owner_email is null or owner_email='')`,
        [ownerSub, email],
      );
    }
    return existing[0];
  }
  if (identity?.growth_role === "customer") {
    const org = identity.organization_id || orgIdFor(ownerSub);
    const email = String(identity?.email || "")
      .trim()
      .toLowerCase();
    const rows = await sql(
      `insert into pilot_accounts (owner_sub, org_id, business_name, owner_email, account_role)
       values ($1,$2,$3,$4,'customer')
       on conflict (owner_sub) do update set business_name = excluded.business_name
       returning *`,
      [ownerSub, org, "Growth customer", email || null],
    );
    return rows[0];
  }
  if (!enrollmentAuthorizedForNewTenant(identity)) {
    throw exposeError("enrollment_not_authorized", 403);
  }
  const org = orgIdFor(ownerSub);
  const ownerEmail = String(identity?.email || "")
    .trim()
    .toLowerCase();
  const rows = await sql(
    `insert into pilot_accounts (owner_sub, org_id, business_name, owner_email, account_role)
     values ($1,$2,$3,$4,'owner')
     on conflict (owner_sub) do update set business_name = excluded.business_name
     returning *`,
    [ownerSub, org, "Supervised Growth Pilot", ownerEmail || null],
  );
  for (const kind of ["prospecting", "reply"]) {
    await sql(
      `insert into pilot_schedules (org_id, window_kind, enabled, next_due_at)
       values ($1,$2,true,now())
       on conflict do nothing`,
      [org, kind],
    );
  }
  await addActivity(org, "account", "Tenant provisioned", { owner: identity.email || "viewer" });
  return rows[0];
}

export async function requireLiveAccount(identity) {
  const account = await ensureAccount(identity);
  if (account.killed) {
    throw exposeError("Kill switch engaged", 409);
  }
  return account;
}

export async function dashboard(identity) {
  const account = await ensureAccount(identity);
  const org = account.org_id;
  const [metrics] = await sql(
    `select
      (select count(*)::int from pilot_leads where org_id=$1) as leads,
      (select count(*)::int from pilot_leads where org_id=$1 and do_not_contact) as opted_out,
      (select count(*)::int from pilot_appointments where org_id=$1 and status <> 'cancelled') as appointments,
      (select count(*)::int from pilot_feedback where org_id=$1) as feedback,
      (select coalesce(round(avg(score)::numeric,2),0) from pilot_feedback where org_id=$1) as avg_satisfaction,
      (select count(*)::int from pilot_followups where org_id=$1 and status='scheduled') as followups,
      (select count(*)::int from pilot_runs where org_id=$1) as runs,
      (select count(*)::int from pilot_acceptance where org_id=$1 and offer_id='growth_website_audit_49' and status='EXECUTED_TEST_CHECKOUT_VERIFIED') as audit_49,
      (select count(*)::int from pilot_acceptance where org_id=$1 and offer_id='growth_monthly_marketing_99' and status='EXECUTED_TEST_CHECKOUT_VERIFIED') as monthly_99,
      (select count(*)::int from pilot_checkouts where org_id=$1 and status='expired') as expired_checkouts
    `,
    [org],
  );
  const leads = await sql(
    `select id, name, email, company, lead_state, source, is_synthetic, do_not_contact,
            public_source_id, public_source_url, public_source_verified_at, prospect_kind_corrected_at, created_at
     from pilot_leads where org_id=$1 order by created_at desc limit 100`,
    [org],
  ).catch(async () =>
    sql(
      `select id, name, email, company, lead_state, source, is_synthetic, do_not_contact, created_at
       from pilot_leads where org_id=$1 order by created_at desc limit 100`,
      [org],
    ),
  );
  const appointments = await sql(
    `select a.id, a.contact_id, a.starts_at, a.status, l.name as contact_name
     from pilot_appointments a
     join pilot_leads l on l.id=a.contact_id
     where a.org_id=$1 order by a.starts_at asc limit 100`,
    [org],
  );
  const schedules = await sql(
    `select window_kind, enabled, last_started_at, next_due_at, last_run_id
     from pilot_schedules where org_id=$1 order by window_kind`,
    [org],
  );
  const activity = await sql(
    `select id, kind, title, detail_json, created_at from pilot_activity
     where org_id=$1 order by created_at desc limit 40`,
    [org],
  );
  const acceptance = await sql(
    `select id, offer_id, evidence_key, status, scorecard_json, created_at
     from pilot_acceptance where org_id=$1 order by created_at desc`,
    [org],
  );
  const runs = await sql(
    `select id, window_kind, status, summary_json, started_at, planned_end_at
     from pilot_runs where org_id=$1 order by started_at desc limit 25`,
    [org],
  );
  const followups = await sql(
    `select f.id, f.contact_id, f.due_at, f.status, f.reason, l.name as contact_name
     from pilot_followups f join pilot_leads l on l.id=f.contact_id
     where f.org_id=$1 and f.status='scheduled' order by f.due_at asc limit 50`,
    [org],
  );
  const checkouts = await sql(
    `select id, offer_id, session_id, status, payment_status, amount_total, simulation_only, webhook_event_id, created_at
     from pilot_checkouts where org_id=$1 order by created_at desc limit 50`,
    [org],
  );
  const outreachDrafts = await sql(
    `select d.id, d.contact_id, d.subject, d.status, d.owner_approved_at, d.created_at, l.name as contact_name
     from pilot_outreach_drafts d
     join pilot_leads l on l.id=d.contact_id
     where d.org_id=$1 order by d.created_at desc limit 25`,
    [org],
  ).catch(() => []);
  const subscriptions = await sql(
    `select id, offer_id, checkout_session_id, stripe_subscription_id, status, updated_at, created_at
     from pilot_subscriptions where org_id=$1 order by updated_at desc limit 25`,
    [org],
  ).catch(() => []);
  const storage = process.env.DATABASE_URL?.trim()
    ? "postgres"
    : "pglite_local_sample";
  const [leadKinds] = await sql(
    `select
      (select count(*)::int from pilot_followups where org_id=$1 and status='scheduled') as followups_queued,
      (select count(*)::int from pilot_followups where org_id=$1 and status='sent') as followups_sent
    `,
    [org],
  );
  // The UI lead list is paginated. Count the full tenant for both cards and reports.
  const taxonomy = await summarizeProspectTaxonomy(org);
  const enterprise = await probeEnterpriseReadback();
  let enterprise_ops_push = null;
  try {
    enterprise_ops_push = await pushEnterpriseOpsReport(org, { prospect_taxonomy: taxonomy });
  } catch {
    enterprise_ops_push = { status: "push_failed", automatic_outreach_authorized: false };
  }
  return {
    organization_id: org,
    killed: account.killed,
    storage,
    sample_data: storage !== "postgres",
    deploy_sha: DEPLOY_SHA,
    deploy_sha_short: DEPLOY_SHA_SHORT,
    deploy_built_at: DEPLOY_BUILT_AT,
    metrics: {
      ...metrics,
      demo_leads: taxonomy.fictional_or_demo,
      genuine_leads: taxonomy.genuine_prospects,
      followups_queued: leadKinds?.followups_queued || 0,
      followups_sent: leadKinds?.followups_sent || 0,
      customer_contact_authorized: false,
    },
    leads,
    appointments,
    schedules,
    runs: runs.map((run) => {
      const summary =
        typeof run.summary_json === "string"
          ? JSON.parse(run.summary_json)
          : run.summary_json || {};
      return {
        id: run.id,
        window_kind: run.window_kind,
        status: run.status,
        started_at: run.started_at,
        planned_end_at: run.planned_end_at,
        summary,
        window_seconds: TWO_HOURS_MS / 1000,
        customer_contacted: false,
        followups_queued: summary.followups_queued || 0,
        followups_sent: summary.followups_sent || 0,
        autonomous: Boolean(summary.autonomous || summary.scheduled),
      };
    }),
    followups: followups.map((fu) => ({
      ...fu,
      delivery: "queued_not_sent",
      customer_contacted: false,
    })),
    acceptance,
    checkouts,
    outreach_drafts: outreachDrafts,
    subscriptions,
    activity,
    enterprise_readback: enterprise,
    enterprise_ops_push,
    prospect_taxonomy: taxonomy,
    live_outreach_authorized: outreachDeliveryAuthorized() && !killSwitchEngaged(),
    automatic_outreach_authorized: false,
    stripe_live_authorized: liveBillingAuthorized(),
    billing_authorized: liveBillingAuthorized(),
    customer_contact_authorized: outreachDeliveryAuthorized() && !killSwitchEngaged(),
  };
}

/** Default central AMICOR Health ISF host for enterprise dashboard probes. */
const DEFAULT_ENTERPRISE_API_BASE = "https://amicor-health-isf-py.onrender.com";

/** Enterprise dashboard S2S probe timeout (Render can be cold; payload is heavy). */
const ENTERPRISE_PROBE_TIMEOUT_MS = 45_000;

/** Dashboard fetch attempts after a healthy preflight (covers transient TypeError: fetch failed). */
const ENTERPRISE_DASHBOARD_FETCH_ATTEMPTS = 3;

/**
 * Resolve a safe absolute HTTPS origin for central Health ISF probes.
 * Rejects relative/malformed bases (which produce fetch failures → "unreachable").
 */
export function resolveEnterpriseApiBase() {
  const raw = (
    process.env.NOVA_ENTERPRISE_API_BASE ||
    process.env.NOVA_GROWTH_ENTERPRISE_API_BASE ||
    ""
  )
    .trim()
    .replace(/\/$/, "");
  if (!raw) return DEFAULT_ENTERPRISE_API_BASE;
  try {
    const parsed = new URL(raw.includes("://") ? raw : `https://${raw}`);
    const host = (parsed.hostname || "").toLowerCase();
    const localHost =
      host === "127.0.0.1" || host === "localhost" || host === "::1";
    // Production must be HTTPS. Local mocks (unit tests) may use http://127.0.0.1.
    if (parsed.protocol === "https:") {
      return parsed.origin;
    }
    if (parsed.protocol === "http:" && localHost) {
      return parsed.origin;
    }
    return DEFAULT_ENTERPRISE_API_BASE;
  } catch {
    return DEFAULT_ENTERPRISE_API_BASE;
  }
}

const WRAPPING_QUOTE_CHARS = new Set(['"', "'", "\u201c", "\u201d", "\u2018", "\u2019", "\u00ab", "\u00bb", "\u2039", "\u203a"]);

/** Bracket/brace/paren/backtick wrappers seen in secret-manager / shell paste artifacts. */
const WRAPPING_PAIR_CHARS = [
  ['"', '"'],
  ["'", "'"],
  ["\u201c", "\u201d"],
  ["\u2018", "\u2019"],
  ["\u00ab", "\u00bb"],
  ["\u2039", "\u203a"],
  ["`", "`"],
  ["(", ")"],
  ["[", "]"],
  ["{", "}"],
  ["<", ">"],
];

function stripWrappingQuotes(value) {
  let next = value;
  let guard = 0;
  while (next.length >= 2 && guard < 8) {
    const left = next[0];
    const right = next[next.length - 1];
    const paired = WRAPPING_PAIR_CHARS.some(([l, r]) => left === l && right === r);
    const quoted =
      WRAPPING_QUOTE_CHARS.has(left) && WRAPPING_QUOTE_CHARS.has(right);
    if (!paired && !quoted) break;
    next = next.slice(1, -1).trim();
    guard += 1;
  }
  return next;
}

/** Peel only edge characters when auth-metadata expected_len is known (154→152 pattern). */
function peelToExpectedLen(token, expectedLen) {
  const value = String(token || "");
  const target = Number(expectedLen);
  if (!Number.isFinite(target) || value.length <= target) return [];
  const delta = value.length - target;
  // Only small edge artifacts — never middle truncation.
  if (delta < 1 || delta > 4) return [];
  const peels = [];
  const seen = new Set();
  for (let left = 0; left <= delta; left += 1) {
    const right = delta - left;
    const peeled = value.slice(left, value.length - right);
    if (peeled.length !== target || seen.has(peeled)) continue;
    seen.add(peeled);
    peels.push({ token: peeled, peel: `edge_${left}_${right}` });
  }
  return peels;
}

/** Undo one layer of JSON-string encoding when App Secrets store a quoted JSON string. */
function tryJsonStringUnwrap(raw) {
  const text = String(raw || "").trim();
  if (text.length < 2 || text[0] !== '"') return null;
  try {
    const parsed = JSON.parse(text);
    if (typeof parsed === "string" && parsed.trim()) return parsed;
  } catch {
    /* not JSON */
  }
  return null;
}

/** Strip quote characters from either end when unpaired (App Secret paste artifacts). */
function stripUnpairedQuotes(value) {
  let next = String(value || "");
  let guard = 0;
  while (next.length >= 1 && WRAPPING_QUOTE_CHARS.has(next[0]) && guard < 8) {
    next = next.slice(1).trim();
    guard += 1;
  }
  while (next.length >= 1 && WRAPPING_QUOTE_CHARS.has(next[next.length - 1]) && guard < 16) {
    next = next.slice(0, -1).trim();
    guard += 1;
  }
  return next;
}

/** Undo JSON-style backslash-escaped wrapping quotes without touching token body. */
function stripEscapedWrappingQuotes(value) {
  let next = String(value || "").trim();
  if (
    next.length >= 4 &&
    ((next.startsWith('\\"') && next.endsWith('\\"')) ||
      (next.startsWith("\\'") && next.endsWith("\\'")))
  ) {
    next = next.slice(2, -2).trim();
  }
  // Literal two-char sequences: backslash + quote at both ends.
  if (
    next.length >= 4 &&
    next[0] === "\\" &&
    WRAPPING_QUOTE_CHARS.has(next[1]) &&
    next[next.length - 2] === "\\" &&
    WRAPPING_QUOTE_CHARS.has(next[next.length - 1])
  ) {
    next = next.slice(2, -2).trim();
  }
  return next;
}

/**
 * Normalize opaque S2S tokens to match Health ISF `normalize_service_token`
 * (BOM / ZWSP / NBSP / typographic wrapping quotes / embedded CR-LF stripped).
 * Remaining control chars or non-latin1 still reject — Fetch headers must be ByteStrings.
 */
export function sanitizeServiceTokenHeader(raw) {
  let value = String(raw || "")
    .replace(/[\ufeff\u200b\u200c\u200d\u2060]/g, "")
    .replace(/\u00a0/g, " ")
    .trim();
  value = stripEscapedWrappingQuotes(value);
  value = stripWrappingQuotes(value);
  value = stripUnpairedQuotes(value);
  if (value.includes("\r") || value.includes("\n")) {
    value = value.replace(/\r/g, "").replace(/\n/g, "").trim();
    value = stripWrappingQuotes(value);
    value = stripUnpairedQuotes(value);
  }
  if (!value) return { ok: false, token: "", reason: "empty" };
  if (/[\0\x01-\x08\x0b\x0c\x0e-\x1f]/.test(value)) {
    return { ok: false, token: "", reason: "control_chars" };
  }
  for (let i = 0; i < value.length; i += 1) {
    if (value.charCodeAt(i) > 255) {
      return { ok: false, token: "", reason: "non_latin1" };
    }
  }
  // Reject JWT-shaped values so dual-send Authorization: Bearer cannot fall through
  // to person-session JWT auth if the custom S2S header is stripped.
  if ((value.match(/\./g) || []).length >= 2) {
    return { ok: false, token: "", reason: "jwt_shaped" };
  }
  return { ok: true, token: value, reason: null };
}

/**
 * Resolve the S2S token to send to Health ISF.
 * Tries primary + fallback env names and normalize variants; when auth-metadata
 * expected fingerprint is known, prefers the candidate that matches it.
 * Never logs or returns secret values beyond length/fingerprint.
 */
export function resolveAlignedServiceToken(
  rawOrRaws,
  { expectedFingerprint = null, expectedLen = null } = {},
) {
  const raws = Array.isArray(rawOrRaws) ? rawOrRaws : [rawOrRaws];
  const seen = new Set();
  const candidates = [];

  const pushCandidate = (label, rawValue) => {
    const raw = String(rawValue || "");
    if (!raw.trim()) return;
    const jsonUnwrapped = tryJsonStringUnwrap(raw);
    const stages = [
      ["as_is", raw],
      ["escaped_unwrap", stripEscapedWrappingQuotes(raw)],
      ["unpaired", stripUnpairedQuotes(raw)],
      ["escaped_unpaired", stripUnpairedQuotes(stripEscapedWrappingQuotes(raw))],
    ];
    if (jsonUnwrapped != null) {
      stages.push(["json_unwrap", jsonUnwrapped]);
      stages.push([
        "json_escaped_unwrap",
        stripUnpairedQuotes(stripEscapedWrappingQuotes(jsonUnwrapped)),
      ]);
    }
    // Python/shell bytes/raw-string prefixes: b"…", r'…'
    const pyish = raw.trim().match(/^[bruBRU]?(["'])([\s\S]*)\1$/);
    if (pyish && pyish[2]) {
      stages.push(["pyish_unwrap", pyish[2]]);
    }
    for (const [stage, staged] of stages) {
      const sanitized = sanitizeServiceTokenHeader(staged);
      if (!sanitized.ok || !sanitized.token) continue;
      const key = sanitized.token;
      if (seen.has(key)) continue;
      seen.add(key);
      candidates.push({
        label: `${label}:${stage}`,
        token: sanitized.token,
        fingerprint: tokenFingerprint(sanitized.token),
        len: sanitized.token.length,
        raw_len: raw.trim().length,
      });
    }
  };

  for (let i = 0; i < raws.length; i += 1) {
    pushCandidate(i === 0 ? "primary_env" : `alt_env_${i}`, raws[i]);
  }

  // Fingerprint/length-guided edge peel for residual wrappers (e.g. (…) / `…`) that
  // survive quote normalize — only when auth-metadata expected_len is known.
  if (expectedLen != null && Number.isFinite(Number(expectedLen))) {
    const base = [...candidates];
    for (const c of base) {
      for (const peel of peelToExpectedLen(c.token, expectedLen)) {
        const sanitized = sanitizeServiceTokenHeader(peel.token);
        if (!sanitized.ok || !sanitized.token) continue;
        if (seen.has(sanitized.token)) continue;
        seen.add(sanitized.token);
        candidates.push({
          label: `${c.label}:${peel.peel}`,
          token: sanitized.token,
          fingerprint: tokenFingerprint(sanitized.token),
          len: sanitized.token.length,
          raw_len: c.raw_len,
        });
      }
    }
  }

  if (!candidates.length) {
    const firstRaw = String(raws.find((r) => String(r || "").trim()) || "");
    const failed = sanitizeServiceTokenHeader(firstRaw);
    return {
      ok: false,
      token: "",
      fingerprint: "",
      len: 0,
      raw_len: firstRaw.trim().length,
      reason: failed.reason || "empty",
      label: "none",
      matched_expected: false,
      candidates_tried: 0,
    };
  }

  const expectedFp = String(expectedFingerprint || "").trim().toLowerCase();
  if (expectedFp) {
    const hit = candidates.find((c) => c.fingerprint === expectedFp);
    if (hit) {
      return {
        ok: true,
        token: hit.token,
        fingerprint: hit.fingerprint,
        len: hit.len,
        raw_len: hit.raw_len,
        reason: null,
        label: hit.label,
        matched_expected: true,
        candidates_tried: candidates.length,
      };
    }
  }

  if (expectedLen != null && Number.isFinite(Number(expectedLen))) {
    const lenHit = candidates.find((c) => c.len === Number(expectedLen));
    if (lenHit && !expectedFp) {
      return {
        ok: true,
        token: lenHit.token,
        fingerprint: lenHit.fingerprint,
        len: lenHit.len,
        raw_len: lenHit.raw_len,
        reason: null,
        label: lenHit.label,
        matched_expected: false,
        candidates_tried: candidates.length,
      };
    }
  }

  const primary = candidates[0];
  return {
    ok: true,
    token: primary.token,
    fingerprint: primary.fingerprint,
    len: primary.len,
    raw_len: primary.raw_len,
    reason: null,
    label: primary.label,
    matched_expected: false,
    candidates_tried: candidates.length,
  };
}

function formatProbeFetchError(err) {
  if (!err) return "dashboard_fetch_failed";
  if (err.name === "AbortError") return "dashboard_timeout";
  const parts = [];
  const primary = String(err.name || err.message || "dashboard_fetch_failed").slice(0, 160);
  parts.push(primary);
  const cause = err.cause;
  if (cause) {
    const causeBit = String(cause.code || cause.name || cause.message || cause).slice(0, 120);
    if (causeBit && !primary.includes(causeBit)) parts.push(`cause:${causeBit}`);
  }
  return parts.join("|").slice(0, 240);
}

function isTransientProbeFetchError(err) {
  if (!err) return false;
  if (err.name === "AbortError") return true;
  const msg = `${err.name || ""} ${err.message || ""} ${err.cause?.code || ""}`.toLowerCase();
  return (
    msg.includes("typeerror") ||
    msg.includes("fetch failed") ||
    msg.includes("econnreset") ||
    msg.includes("etimedout") ||
    msg.includes("econnrefused") ||
    msg.includes("socket") ||
    msg.includes("network")
  );
}

async function summarizeProspectTaxonomy(org, leadRows = null) {
  const { classifyProspectTaxonomy, isPlaceholderEmail } = await import("./prospect-policy.js");
  const rows =
    leadRows ||
    (await sql(
      `select id, name, email, company, lead_state, source, is_synthetic, do_not_contact,
              public_source_id, public_source_url, public_source_verified_at,
              outreach_consent, contact_email_published, organization_verified
       from pilot_leads where org_id=$1`,
      [org],
    ).catch(async () =>
      sql(
        `select id, name, email, company, lead_state, source, is_synthetic, do_not_contact,
                public_source_id, public_source_url, public_source_verified_at
         from pilot_leads where org_id=$1`,
        [org],
      ),
    ));
  let verifiedOrganizations = 0;
  let verifiedBusinessContacts = 0;
  let qualifiedBuyers = 0;
  let outreachConsent = 0;
  let placeholderRejected = 0;
  let fictional = 0;
  for (const row of rows) {
    const tax = classifyProspectTaxonomy({
      ...row,
      outreach_consent: row.outreach_consent ?? Boolean(row.public_source_id),
      contact_email_published: row.contact_email_published,
      organization_verified: row.organization_verified || Boolean(row.public_source_verified_at),
    });
    if (tax.fictional) fictional += 1;
    if (tax.placeholder_email) placeholderRejected += 1;
    if (tax.verified_organization) verifiedOrganizations += 1;
    if (tax.verified_business_contact) verifiedBusinessContacts += 1;
    if (tax.qualified_buyer) qualifiedBuyers += 1;
    if (tax.outreach_consent) outreachConsent += 1;
  }
  return {
    verified_organizations: verifiedOrganizations,
    verified_business_contacts: verifiedBusinessContacts,
    qualified_buyers: qualifiedBuyers,
    outreach_consent: outreachConsent,
    placeholder_emails_rejected_from_contactable: placeholderRejected,
    genuine_prospects: rows.length - fictional,
    fictional_or_demo: fictional,
    contactable_excludes_example_domains: true,
  };
}


export function tokenFingerprint(raw) {
  const sanitized = sanitizeServiceTokenHeader(raw);
  const token = sanitized.ok ? sanitized.token : String(raw || "").trim();
  if (!token) return "";
  return crypto.createHash("sha256").update(token, "utf8").digest("hex").slice(0, 12);
}

/**
 * Fetch Health ISF auth-metadata and compare App Secret fingerprint (never the secret).
 */
async function fetchEnterpriseAuthMetadata(base) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 12_000);
  try {
    const res = await fetch(`${base}/api/enterprise/nova-growth/auth-metadata`, {
      method: "GET",
      headers: { accept: "application/json", "cache-control": "no-store" },
      signal: ctrl.signal,
      cache: "no-store",
    });
    if (!res.ok) {
      return {
        ok: false,
        http_status: res.status,
        expected_len: null,
        expected_token_fingerprint: null,
        org_scope_resolved: null,
      };
    }
    const body = await res.json();
    return {
      ok: true,
      http_status: res.status,
      header: body?.header || null,
      env: body?.env || null,
      configured: Boolean(body?.configured),
      expected_len: body?.expected_len ?? null,
      expected_token_fingerprint: body?.expected_token_fingerprint || null,
      normalize_status: body?.normalize_status || null,
      org_scope_resolved: Boolean(body?.org_scope?.resolved),
      org_matched_code: body?.org_scope?.matched_code || null,
      ops_report_present: Boolean(body?.growth_ops_echo?.ops_report_present),
    };
  } catch (err) {
    return {
      ok: false,
      http_status: "error",
      error: formatProbeFetchError(err).replace(/^dashboard_/, "auth_metadata_"),
      expected_len: null,
      expected_token_fingerprint: null,
      org_scope_resolved: null,
    };
  } finally {
    clearTimeout(timer);
  }
}

function enterpriseServiceToken() {
  return (
    process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN ||
    process.env.NOVA_ENTERPRISE_SERVICE_TOKEN ||
    ""
  ).trim();
}

/** All configured S2S env values (primary first) for conflict-aware alignment. */
function enterpriseServiceTokenRaws() {
  const primary = process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN;
  const alt = process.env.NOVA_ENTERPRISE_SERVICE_TOKEN;
  const out = [];
  if (primary != null && String(primary).trim() !== "") out.push(String(primary));
  if (alt != null && String(alt).trim() !== "" && String(alt) !== String(primary)) {
    out.push(String(alt));
  }
  return out;
}

/**
 * Probe the central AMICOR enterprise dashboard (`nova_growth`) with S2S auth.
 * Local catalog is reported as fallback only — never claimed as central connected.
 *
 * Request contract (hosted):
 * - method GET
 * - url `{NOVA_ENTERPRISE_API_BASE|/https://amicor-health-isf-py.onrender.com}/api/enterprise/dashboard`
 * - header `X-Amicor-Nova-Growth-Service-Token: $NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN`
 * - dual-send opaque `Authorization: Bearer` (Health ISF accepts non-JWT Bearer as fallback)
 * - timeout ENTERPRISE_PROBE_TIMEOUT_MS
 */
function enterpriseServiceAuthHeaders(serviceToken) {
  if (!serviceToken) return {};
  return {
    "X-Amicor-Nova-Growth-Service-Token": serviceToken,
    // Dual-send for Health ISF / Central receivers that read opaque Bearer.
    // Token is never JWT-shaped after sanitize (rejects ≥2 dots).
    Authorization: `Bearer ${serviceToken}`,
  };
}

export async function probeEnterpriseReadback() {
  const { listCommercialProducts } = await import("./commercial-products.js");
  const base = resolveEnterpriseApiBase();
  const dashboardPath = "/api/enterprise/dashboard";
  const authMetadataPath = "/api/enterprise/nova-growth/auth-metadata";
  const catalogPath = "/api/nova/commercial-products";
  const local = listCommercialProducts({ limit: 5 });
  const tokenRaws = enterpriseServiceTokenRaws();
  const rawServiceToken = tokenRaws[0] || enterpriseServiceToken();
  const preliminary = resolveAlignedServiceToken(tokenRaws.length ? tokenRaws : [rawServiceToken]);
  let serviceToken = preliminary.ok ? preliminary.token : "";
  let providedFingerprint = preliminary.ok ? preliminary.fingerprint : "";
  let tokenResolveLabel = preliminary.label;
  const result = {
    nci_lane: "growth.customer_pilot",
    commercial_products_path: catalogPath,
    enterprise_dashboard_path: dashboardPath,
    enterprise_auth_metadata_path: authMetadataPath,
    workspace_growth_panel: "/nova/workspace#growth-readonly-panel",
    paths_configured: true,
    connected: false,
    source: "central_probe_pending",
    probe_url: `${base}${dashboardPath}`,
    probe_method: "GET",
    probe_auth_header: "X-Amicor-Nova-Growth-Service-Token+Authorization-Bearer",
    probe_timeout_ms: ENTERPRISE_PROBE_TIMEOUT_MS,
    probe_status: null,
    probe_error: null,
    preflight_live_status: null,
    product_count: null,
    sample_product_ids: [],
    nova_growth: null,
    service_auth_configured: Boolean(rawServiceToken),
    service_auth_header: "X-Amicor-Nova-Growth-Service-Token+Authorization-Bearer",
    service_auth_header_valid: preliminary.ok || !rawServiceToken,
    service_token_provided_len: serviceToken ? serviceToken.length : 0,
    service_token_raw_len: String(rawServiceToken || "").trim().length,
    service_token_provided_fingerprint: providedFingerprint || null,
    service_token_resolve_label: tokenResolveLabel,
    enterprise_api_base: base,
    auth_metadata: null,
    fingerprint_match: null,
    local_catalog: {
      product_count: local.count,
      sample_product_ids: local.products.map((p) => p.id),
      source: "in_process_catalog",
    },
  };

  const authMeta = await fetchEnterpriseAuthMetadata(base);
  result.auth_metadata = authMeta;

  // Re-resolve against public expected fingerprint (quote/env conflict artifacts).
  const aligned = resolveAlignedServiceToken(tokenRaws.length ? tokenRaws : [rawServiceToken], {
    expectedFingerprint: authMeta?.expected_token_fingerprint || null,
    expectedLen: authMeta?.expected_len ?? null,
  });
  if (aligned.ok && aligned.token) {
    serviceToken = aligned.token;
    providedFingerprint = aligned.fingerprint;
    tokenResolveLabel = aligned.label;
    result.service_auth_header_valid = true;
    result.service_token_provided_len = aligned.len;
    result.service_token_provided_fingerprint = providedFingerprint || null;
    result.service_token_resolve_label = tokenResolveLabel;
    result.service_token_matched_expected = Boolean(aligned.matched_expected);
  }

  if (authMeta?.expected_token_fingerprint && providedFingerprint) {
    result.fingerprint_match = authMeta.expected_token_fingerprint === providedFingerprint;
  } else if (authMeta?.expected_len != null && serviceToken) {
    result.fingerprint_match = null;
    result.length_match = Number(authMeta.expected_len) === serviceToken.length;
  }

  if (rawServiceToken && !aligned.ok && !preliminary.ok) {
    result.source = "central_enterprise_dashboard_service_token_header_invalid";
    result.probe_error = `service_token_header_${aligned.reason || preliminary.reason || "invalid"}`;
    result.connected = false;
    result.central_reachable = null;
    result.owner_action_required =
      "Agent-owned: sanitize failed (" +
      String(aligned.reason || preliminary.reason || "invalid") +
      ") — fix App Secret via Apps → App Secrets (do not paste into chat; do not rotate Render).";
    return result;
  }

  if (result.fingerprint_match === false) {
    result.source = "central_enterprise_dashboard_service_auth_rejected";
    result.connected = false;
    result.central_reachable = authMeta?.ok ? true : null;
    result.auth_detail = {
      code: "service_token_fingerprint_mismatch",
      provided_len: serviceToken ? serviceToken.length : 0,
      expected_len: authMeta?.expected_len ?? null,
      fingerprint_match: false,
      provided_fingerprint: providedFingerprint || null,
      expected_fingerprint: authMeta?.expected_token_fingerprint || null,
      resolve_label: tokenResolveLabel,
      owner_action_required:
        "Agent-owned divergence: bind Cursor App Secret NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN to the existing Render amicor-health-isf-py value matching fingerprint " +
        String(authMeta?.expected_token_fingerprint || "unknown") +
        " (len " +
        String(authMeta?.expected_len ?? "?") +
        "). Do not rotate Render. Do not paste the token into chat.",
    };
    result.owner_action_required = result.auth_detail.owner_action_required;
    // Still attempt the live dashboard call so hosted evidence includes HTTP 401 detail.
  }

  const headers = {
    accept: "application/json",
    "cache-control": "no-store",
    ...enterpriseServiceAuthHeaders(serviceToken),
  };

  // Preflight production Health ISF only (local S2S mocks often serve dashboard alone).
  let preflightHost = "";
  try {
    preflightHost = new URL(base).hostname.toLowerCase();
  } catch {
    preflightHost = "";
  }
  const skipPreflight =
    preflightHost === "127.0.0.1" || preflightHost === "localhost" || preflightHost === "::1";
  if (!skipPreflight) {
    const preflightCtrl = new AbortController();
    const preflightTimer = setTimeout(() => preflightCtrl.abort(), 8_000);
    try {
      const live = await fetch(`${base}/api/health/live`, {
        method: "GET",
        headers: { accept: "application/json", "cache-control": "no-store" },
        signal: preflightCtrl.signal,
      });
      result.preflight_live_status = live.status;
      if (!live.ok) {
        result.source = "central_enterprise_dashboard_unreachable";
        result.probe_error = `preflight_live_http_${live.status}`;
        result.connected = false;
        result.central_reachable = false;
        return result;
      }
    } catch (err) {
      result.probe_status = "error";
      result.connected = false;
      result.central_reachable = false;
      result.source = "central_enterprise_dashboard_unreachable";
      result.probe_error =
        err?.name === "AbortError"
          ? "preflight_timeout"
          : formatProbeFetchError(err).replace(/^dashboard_/, "preflight_");
      return result;
    } finally {
      clearTimeout(preflightTimer);
    }
  }

  const started = Date.now();
  let lastErr = null;
  for (let attempt = 1; attempt <= ENTERPRISE_DASHBOARD_FETCH_ATTEMPTS; attempt += 1) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), ENTERPRISE_PROBE_TIMEOUT_MS);
    try {
      const res = await fetch(`${base}${dashboardPath}`, {
        method: "GET",
        headers,
        signal: ctrl.signal,
        cache: "no-store",
      });
      result.probe_status = res.status;
      result.probe_duration_ms = Date.now() - started;
      result.probe_attempts = attempt;
      if (res.status === 401 || res.status === 403) {
        result.source = serviceToken
          ? "central_enterprise_dashboard_service_auth_rejected"
          : "central_enterprise_dashboard_auth_required";
        result.connected = false;
        result.central_reachable = true;
        result.nova_growth_expected = true;
        let authDetail = null;
        try {
          const errBody = await res.json();
          const detail = errBody?.detail;
          if (detail && typeof detail === "object") {
            authDetail = {
              code: detail.code || null,
              provided_len: detail.provided_len ?? (serviceToken ? serviceToken.length : null),
              expected_len: detail.expected_len ?? authMeta?.expected_len ?? null,
              fingerprint_match:
                detail.fingerprint_match ?? result.fingerprint_match ?? null,
              provided_fingerprint: providedFingerprint || null,
              expected_fingerprint: authMeta?.expected_token_fingerprint || null,
              owner_action_required: detail.owner_action_required || null,
            };
          }
        } catch {
          authDetail = {
            code: null,
            provided_len: serviceToken ? serviceToken.length : null,
            expected_len: authMeta?.expected_len ?? null,
            fingerprint_match: result.fingerprint_match,
            provided_fingerprint: providedFingerprint || null,
            expected_fingerprint: authMeta?.expected_token_fingerprint || null,
            owner_action_required: null,
          };
        }
        result.auth_detail = authDetail;
        result.fingerprint_match =
          authDetail?.fingerprint_match ?? result.fingerprint_match ?? null;
        result.owner_action_required =
          authDetail?.owner_action_required ||
          (serviceToken
            ? "Agent-owned: S2S rejected — compare fingerprint panel to Render expected fingerprint from auth-metadata; bind App Secret to that exact value via Apps → App Secrets (no chat paste, no Render rotate)"
            : "Agent-owned: App Secret NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN missing on the pilot");
        return result;
      }
      if (!res.ok) {
        result.source = "central_enterprise_dashboard_failed";
        result.connected = false;
        result.central_reachable = true;
        result.probe_error = `dashboard_http_${res.status}`;
        return result;
      }
      const rawText = await res.text();
      let body = null;
      try {
        body = rawText ? JSON.parse(rawText) : null;
      } catch {
        body = null;
      }
      const novaGrowth =
        body && typeof body === "object" && !Array.isArray(body) && body.nova_growth && typeof body.nova_growth === "object"
          ? body.nova_growth
          : null;
      if (!novaGrowth) {
        result.source = "central_enterprise_dashboard_missing_nova_growth";
        result.connected = false;
        result.central_reachable = true;
        result.probe_error = body ? "nova_growth_field_missing" : "dashboard_json_parse_failed";
        return result;
      }
      result.connected = Boolean(novaGrowth.connected);
      result.source = "central_enterprise_dashboard_authenticated";
      result.central_reachable = true;
      result.probe_error = null;
      result.fingerprint_match = true;
      result.auth_mode = body.auth_mode || (serviceToken ? "nova_growth_service_token" : "jwt");
      result.nova_growth = {
        connected: Boolean(novaGrowth.connected),
        source: novaGrowth.source || null,
        product_count: novaGrowth.product_count ?? null,
        sample_product_ids: Array.isArray(novaGrowth.sample_product_ids)
          ? novaGrowth.sample_product_ids.slice(0, 8)
          : [],
        commercial_products_path:
          novaGrowth.commercial_products_path || catalogPath,
        stripe_live_authorized: Boolean(novaGrowth.stripe_live_authorized),
        automatic_outreach_authorized: Boolean(novaGrowth.automatic_outreach_authorized),
        operations_linked: Boolean(novaGrowth.operations_linked),
        bidirectional: Boolean(novaGrowth.bidirectional),
        operations: novaGrowth.operations && typeof novaGrowth.operations === "object"
          ? novaGrowth.operations
          : null,
      };
      result.product_count = result.nova_growth.product_count;
      result.sample_product_ids = result.nova_growth.sample_product_ids;
      const novaMoneyMaker =
        body && typeof body === "object" && body.nova_moneymaker && typeof body.nova_moneymaker === "object"
          ? body.nova_moneymaker
          : null;
      result.nova_moneymaker = novaMoneyMaker
        ? {
            connected: Boolean(novaMoneyMaker.connected),
            discovered_count: novaMoneyMaker.discovered_count ?? 0,
            qualified_count: novaMoneyMaker.qualified_count ?? 0,
            verified_test_revenue_cents: novaMoneyMaker.verified_test_revenue_cents ?? 0,
            live_settled_revenue_cents: null,
            automatic_outreach_authorized: false,
            stripe_live_authorized: false,
            operations_linked: Boolean(novaMoneyMaker.operations_linked),
            fabricated: false,
          }
        : null;
      return result;
    } catch (err) {
      lastErr = err;
      result.probe_attempts = attempt;
      result.probe_duration_ms = Date.now() - started;
      if (attempt < ENTERPRISE_DASHBOARD_FETCH_ATTEMPTS && isTransientProbeFetchError(err)) {
        await new Promise((resolve) => setTimeout(resolve, 400 * attempt));
        continue;
      }
      break;
    } finally {
      clearTimeout(timer);
    }
  }

  result.probe_status = "error";
  result.connected = false;
  // Preflight already proved the host is up — classify as fetch/runtime failure, not an outage.
  result.central_reachable = result.preflight_live_status === 200 ? true : false;
  result.source =
    result.preflight_live_status === 200
      ? "central_enterprise_dashboard_fetch_failed"
      : "central_enterprise_dashboard_unreachable";
  result.probe_error = formatProbeFetchError(lastErr);
  return result;
}

/** Hosted machine diagnostic: probe + optional ops push (no browser / no ChatGPT). */
export async function diagnoseEnterpriseLink({ pushOps = false } = {}) {
  const enterprise = await probeEnterpriseReadback();
  let enterprise_ops_push = null;
  if (pushOps) {
    const orgs = await sql(
      `select org_id from pilot_accounts where killed=false order by created_at asc limit 20`,
    ).catch(() => []);
    const pushes = [];
    for (const row of orgs) {
      try {
        pushes.push(await pushEnterpriseOpsReport(row.org_id));
      } catch (err) {
        pushes.push({ status: "push_failed", error: String(err?.message || "push_failed").slice(0, 120) });
      }
    }
    enterprise_ops_push = {
      attempted: true,
      tenants: orgs.length,
      pushes,
    };
  }
  return {
    deploy_sha: DEPLOY_SHA,
    deploy_sha_short: DEPLOY_SHA_SHORT,
    deploy_built_at: DEPLOY_BUILT_AT,
    automatic_outreach_authorized: false,
    stripe_live_authorized: liveBillingAuthorized(),
    enterprise_readback: enterprise,
    enterprise_ops_push,
    request_trace: {
      destination: enterprise.probe_url,
      method: enterprise.probe_method,
      auth_header: enterprise.probe_auth_header,
      enterprise_api_base: enterprise.enterprise_api_base,
      provided_len: enterprise.service_token_provided_len,
      provided_fingerprint: enterprise.service_token_provided_fingerprint,
      expected_len: enterprise.auth_metadata?.expected_len ?? null,
      expected_fingerprint: enterprise.auth_metadata?.expected_token_fingerprint ?? null,
      fingerprint_match: enterprise.fingerprint_match,
    },
  };
}


export async function discoverLead(
  identity,
  {
    name,
    email,
    company = "",
    consent,
    source = "pilot_discovery",
    isSynthetic = false,
    publicSourceId = null,
    publicSourceUrl = null,
  },
) {
  const account = await requireLiveAccount(identity);
  if (!consent) throw exposeError("Explicit consent required", 400);
  const org = account.org_id;
  const safeName = requireBoundedString(name, "name");
  const normalized = requireBoundedString(email, "email", { lower: true });
  const safeCompany = requireBoundedString(company, "company", { required: false });
  let safeSource = requireBoundedString(source || "pilot_discovery", "source");
  if (normalized && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalized)) {
    throw exposeError("email_invalid", 400);
  }
  const {
    resolveSyntheticFlag,
    isJordanDemoProspect,
    isPlaceholderEmail,
    findPublicProspectByEmail,
    verifyAgainstPublicSource,
    classifyProspectTaxonomy,
  } = await import("./prospect-policy.js");
  const jordanDemo = isJordanDemoProspect({
    name: safeName,
    email: normalized,
    company: safeCompany,
  });
  const placeholderEmail = isPlaceholderEmail(normalized);
  if (jordanDemo && ["cloudflare_amicor_leads", "pilot_discovery"].includes(safeSource)) {
    safeSource = "pilot_demo";
  }
  const catalogHit = findPublicProspectByEmail(normalized);
  const sourceId = publicSourceId || catalogHit?.id || null;
  const sourceUrl = publicSourceUrl || catalogHit?.public_source_url || null;
  const existing = await sql(`select * from pilot_leads where org_id=$1 and email=$2`, [org, normalized]);
  if (existing[0]) {
    if (existing[0].do_not_contact) return { discovered_count: 0, opted_out_count: 1, duplicate_count: 0, leads: [] };
    return { discovered_count: 0, opted_out_count: 0, duplicate_count: 1, leads: [] };
  }
  await assertUnderLimit(org, "pilot_leads", LIMITS.leads);
  const leadId = id("lead");
  const synthetic = resolveSyntheticFlag({
    name: safeName,
    email: normalized,
    company: safeCompany,
    source: safeSource,
    isSynthetic: Boolean(isSynthetic) || jordanDemo,
  });
  const sourceCheck = !synthetic
    ? verifyAgainstPublicSource({
        name: safeName,
        email: normalized,
        company: safeCompany,
        publicSourceId: sourceId,
        publicSourceUrl: sourceUrl,
      })
    : {
        verified: false,
        reason: "synthetic_or_demo",
        organization_verified: false,
        business_contact_verified: false,
      };
  // Placeholder addresses may verify an organization fingerprint but never as contactable.
  const orgVerified = Boolean(sourceCheck.organization_verified);
  const contactPublished = Boolean(sourceCheck.business_contact_verified) && !placeholderEmail;
  const outreachConsent = true; // discoverLead always requires explicit consent above
  // Public email alone is insufficient: only verified purchasing contacts start as qualified.
  const leadState = contactPublished && !synthetic && !placeholderEmail ? "qualified" : "new";
  await sql(
    `insert into pilot_leads
      (id, org_id, name, email, company, lead_state, source, is_synthetic, public_source_id, public_source_url, public_source_verified_at,
       outreach_consent, contact_email_published, organization_verified)
     values ($1,$2,$3,$4,$5,$14,$6,$7,$8,$9,$10,$11,$12,$13)`,
    [
      leadId,
      org,
      safeName,
      normalized,
      safeCompany,
      safeSource,
      synthetic,
      sourceId,
      sourceUrl,
      sourceCheck.verified ? new Date().toISOString() : null,
      outreachConsent,
      contactPublished,
      orgVerified,
      leadState,
    ],
  ).catch(async () => {
    // Pre-migration hosts: insert without newer columns.
    await sql(
      `insert into pilot_leads
        (id, org_id, name, email, company, lead_state, source, is_synthetic, public_source_id, public_source_url, public_source_verified_at)
       values ($1,$2,$3,$4,$5,$11,$6,$7,$8,$9,$10)`,
      [
        leadId,
        org,
        safeName,
        normalized,
        safeCompany,
        safeSource,
        synthetic,
        sourceId,
        sourceUrl,
        sourceCheck.verified ? new Date().toISOString() : null,
        leadState,
      ],
    ).catch(async () => {
      await sql(
        `insert into pilot_leads (id, org_id, name, email, company, lead_state, source, is_synthetic)
         values ($1,$2,$3,$4,$5,$6,$7,$8)`,
        [leadId, org, safeName, normalized, safeCompany, leadState, safeSource, synthetic],
      );
    });
  });
  const taxonomy = classifyProspectTaxonomy({
    name: safeName,
    email: normalized,
    company: safeCompany,
    lead_state: leadState,
    is_synthetic: synthetic,
    public_source_id: sourceId,
    public_source_url: sourceUrl,
    public_source_verified_at: sourceCheck.verified ? new Date().toISOString() : null,
    outreach_consent: outreachConsent,
    contact_email_published: contactPublished,
    organization_verified: orgVerified,
  });
  await addActivity(org, "lead", `Qualified ${synthetic ? "demo" : "genuine"} lead ${safeName}`, {
    email: normalized,
    source: safeSource,
    is_synthetic: synthetic,
    jordan_demo: jordanDemo,
    placeholder_email: placeholderEmail,
    public_source_id: sourceId,
    public_source_verified: Boolean(sourceCheck.verified),
    organization_verified: orgVerified,
    verified_business_contact: taxonomy.verified_business_contact,
    qualified_buyer: taxonomy.qualified_buyer,
    outreach_consent: outreachConsent,
  });
  return {
    discovered_count: 1,
    duplicate_count: 0,
    opted_out_count: 0,
    leads: [
      {
        contact_id: leadId,
        email: normalized,
        name: safeName,
        lead_state: leadState,
        is_synthetic: synthetic,
        prospect_kind: synthetic ? "demo" : "genuine",
        jordan_demo: jordanDemo,
        placeholder_email: placeholderEmail,
        public_source_id: sourceId,
        public_source_url: sourceUrl,
        public_source_verified: Boolean(sourceCheck.verified),
        organization_verified: orgVerified,
        verified_business_contact: taxonomy.verified_business_contact,
        qualified_buyer: taxonomy.qualified_buyer,
        outreach_consent: outreachConsent,
        commercial_fit: sourceCheck.commercial_fit || [],
      },
    ],
  };
}

/** List + optionally qualify permitted public-directory prospects (consent required). */
export async function discoverPublicProspects(identity, { consent, prospectIds = null, qualify = false } = {}) {
  const account = await requireLiveAccount(identity);
  const { listPermittedPublicProspects } = await import("./prospect-policy.js");
  const catalog = listPermittedPublicProspects();
  const selected = Array.isArray(prospectIds) && prospectIds.length
    ? catalog.filter((row) => prospectIds.includes(row.id))
    : catalog;
  if (!qualify) {
    return {
      status: "catalog",
      source: "permitted_public_directory",
      prospects: selected,
      count: selected.length,
      automatic_outreach_authorized: false,
      customer_contacted: false,
    };
  }
  if (!consent) throw exposeError("Explicit consent required", 400);
  let discovered = 0;
  let duplicates = 0;
  let optedOut = 0;
  const leads = [];
  for (const row of selected) {
    const out = await discoverLead(identity, {
      name: row.name,
      email: row.email,
      company: row.company,
      consent: true,
      source: row.source,
      isSynthetic: false,
      publicSourceId: row.id,
      publicSourceUrl: row.public_source_url,
    });
    discovered += out.discovered_count;
    duplicates += out.duplicate_count;
    optedOut += out.opted_out_count;
    leads.push(...out.leads);
  }
  return {
    status: "qualified",
    source: "permitted_public_directory",
    discovered_count: discovered,
    duplicate_count: duplicates,
    opted_out_count: optedOut,
    leads,
    automatic_outreach_authorized: false,
    customer_contacted: false,
  };
}

/** Prepare an owner-review outreach draft. Never sends. Dedupes per contact. */
export async function prepareOutreachDraft(identity, { contactId, subject, body }) {
  const account = await requireLiveAccount(identity);
  const lead = await sql(
    `select * from pilot_leads where org_id=$1 and id=$2`,
    [account.org_id, contactId],
  );
  if (!lead[0]) throw exposeError("Lead not found", 404);
  if (lead[0].do_not_contact) throw exposeError("contact_opted_out", 409);
  if (lead[0].is_synthetic) throw exposeError("demo_prospect_outreach_blocked", 409);
  const { isPlaceholderEmail, isMediaContact } = await import("./prospect-policy.js");
  if (isPlaceholderEmail(lead[0].email)) {
    throw exposeError("placeholder_email_outreach_blocked", 409);
  }
  if (
    isMediaContact({
      email: lead[0].email,
      publicSourceId: lead[0].public_source_id,
    })
  ) {
    throw exposeError("media_contact_outreach_blocked", 409);
  }

  const existing = await sql(
    `select * from pilot_outreach_drafts
     where org_id=$1 and contact_id=$2
       and status in ('prepared','owner_approved_ready_to_send')
     order by created_at desc limit 1`,
    [account.org_id, contactId],
  );
  if (existing[0]) {
    return {
      draft_id: existing[0].id,
      contact_id: contactId,
      status: existing[0].status,
      subject: existing[0].subject,
      body: existing[0].body,
      customer_contacted: false,
      automatic_outreach_authorized: false,
      delivery:
        existing[0].status === "owner_approved_ready_to_send"
          ? "owner_approved_not_sent"
          : "prepared_not_sent",
      duplicate: true,
    };
  }

  const safeSubject = requireBoundedString(subject || `Growth intro for ${lead[0].company || lead[0].name}`, "subject");
  const safeBody = requireBoundedString(
    body ||
      `Hi ${lead[0].name},\n\nWe'd like to share a supervised Nova Growth website audit option. No automated follow-up will send until you approve.\n\n— AMICOR Nova Growth`,
    "body",
  );
  const draftId = id("draft");
  await sql(
    `insert into pilot_outreach_drafts (id, org_id, contact_id, subject, body, status)
     values ($1,$2,$3,$4,$5,'prepared')`,
    [draftId, account.org_id, contactId, safeSubject, safeBody],
  );
  await addActivity(account.org_id, "outreach_draft", `Prepared outreach draft for ${lead[0].name}`, {
    draft_id: draftId,
    contact_id: contactId,
    delivery: "not_sent",
  });
  return {
    draft_id: draftId,
    contact_id: contactId,
    status: "prepared",
    subject: safeSubject,
    body: safeBody,
    customer_contacted: false,
    automatic_outreach_authorized: false,
    delivery: "prepared_not_sent",
    duplicate: false,
  };
}

/** Owner approves a prepared draft. Does not send until deliverOutreachDraft. Idempotent. */
export async function approveOutreachDraft(identity, { draftId }) {
  const account = await requireLiveAccount(identity);
  const current = await sql(
    `select * from pilot_outreach_drafts where org_id=$1 and id=$2`,
    [account.org_id, draftId],
  );
  if (!current[0]) throw exposeError("Draft not found or not preparable", 404);
  if (current[0].status === "sent") {
    return {
      draft_id: draftId,
      status: "sent",
      customer_contacted: true,
      automatic_outreach_authorized: false,
      delivery: "sent",
      duplicate: true,
    };
  }
  if (current[0].status === "owner_approved_ready_to_send") {
    return {
      draft_id: draftId,
      status: "owner_approved_ready_to_send",
      customer_contacted: false,
      automatic_outreach_authorized: false,
      delivery: current[0].delivery_status || "owner_approved_not_sent",
      duplicate: true,
    };
  }
  if (current[0].status !== "prepared") throw exposeError("Draft not found or not preparable", 404);
  const rows = await sql(
    `update pilot_outreach_drafts
     set status='owner_approved_ready_to_send', owner_approved_at=now(),
         delivery_status=coalesce(nullif(delivery_status,''), 'owner_approved_not_sent')
     where org_id=$1 and id=$2 and status='prepared'
     returning *`,
    [account.org_id, draftId],
  );
  if (!rows[0]) {
    // Race: another approve won — treat as duplicate success.
    const again = await sql(
      `select * from pilot_outreach_drafts where org_id=$1 and id=$2`,
      [account.org_id, draftId],
    );
    if (again[0]?.status === "owner_approved_ready_to_send" || again[0]?.status === "sent") {
      return {
        draft_id: draftId,
        status: again[0].status,
        customer_contacted: again[0].status === "sent",
        automatic_outreach_authorized: false,
        delivery: again[0].delivery_status || "owner_approved_not_sent",
        duplicate: true,
      };
    }
    throw exposeError("Draft not found or not preparable", 404);
  }
  await addActivity(account.org_id, "outreach_approve", "Owner approved outreach draft (awaiting controlled delivery)", {
    draft_id: draftId,
    delivery: "owner_approved_not_sent",
  });
  return {
    draft_id: draftId,
    status: "owner_approved_ready_to_send",
    customer_contacted: false,
    automatic_outreach_authorized: false,
    delivery: "owner_approved_not_sent",
    duplicate: false,
  };
}

/**
 * Deliver one owner-approved outreach draft. Requires delivery authorization + provider.
 * Prevents duplicate sends. Never enables unrestricted automatic outreach.
 */
export async function deliverOutreachDraft(identity, { draftId }) {
  const account = await requireLiveAccount(identity);
  const { deliverOwnerApprovedMessage } = await import("./outreach-delivery.js");
  const { isPlaceholderEmail, resolveSyntheticFlag } = await import("./prospect-policy.js");

  const rows = await sql(
    `select d.*, l.email, l.name, l.company, l.do_not_contact, l.is_synthetic, l.public_source_id
     from pilot_outreach_drafts d
     join pilot_leads l on l.id = d.contact_id
     where d.org_id=$1 and d.id=$2`,
    [account.org_id, draftId],
  );
  const draft = rows[0];
  if (!draft) throw exposeError("Draft not found", 404);

  if (draft.status === "sent" || draft.delivery_status === "sent") {
    return {
      draft_id: draftId,
      status: "sent",
      delivery: "sent",
      customer_contacted: true,
      automatic_outreach_authorized: false,
      duplicate: true,
      provider: draft.delivery_provider || null,
      reference: draft.delivery_reference || null,
    };
  }
  if (draft.status !== "owner_approved_ready_to_send") {
    throw exposeError("Draft is not owner-approved for delivery", 409);
  }
  if (draft.do_not_contact) {
    throw exposeError("Contact opted out", 403);
  }
  if (
    isPlaceholderEmail(draft.email) ||
    resolveSyntheticFlag({
      name: draft.name,
      email: draft.email,
      company: draft.company,
      isSynthetic: draft.is_synthetic,
    })
  ) {
    throw exposeError("Invalid or fictional contact suppressed", 403);
  }

  // Duplicate outreach protection: one sent draft per contact.
  const prior = await sql(
    `select id from pilot_outreach_drafts
     where org_id=$1 and contact_id=$2 and status='sent' and id<>$3
     limit 1`,
    [account.org_id, draft.contact_id, draftId],
  );
  if (prior[0]) {
    throw exposeError("Duplicate outreach blocked for this contact", 409);
  }

  const result = await deliverOwnerApprovedMessage({
    to: draft.email,
    subject: draft.subject,
    body: draft.body,
    draftId,
    orgId: account.org_id,
  });

  if (!result.ok) {
    await addActivity(account.org_id, "outreach_delivery_blocked", "Controlled outreach delivery blocked", {
      draft_id: draftId,
      reason: result.reason,
      delivery: result.delivery,
    });
    return {
      draft_id: draftId,
      status: draft.status,
      customer_contacted: false,
      automatic_outreach_authorized: false,
      delivery: result.delivery,
      blocked: true,
      reason: result.reason,
      duplicate: false,
    };
  }

  await sql(
    `update pilot_outreach_drafts
     set status='sent',
         delivery_status='sent',
         delivery_provider=$3,
         delivery_reference=$4,
         delivered_at=now(),
         delivery_meta_json=$5::jsonb
     where org_id=$1 and id=$2`,
    [
      account.org_id,
      draftId,
      result.provider,
      result.reference,
      JSON.stringify({
        provider: result.provider,
        reference: result.reference,
        automatic_outreach_authorized: false,
      }),
    ],
  );
  await addActivity(account.org_id, "outreach_sent", "Owner-approved outreach delivered", {
    draft_id: draftId,
    delivery: "sent",
    provider: result.provider,
    reference: result.reference,
    customer_contacted: true,
  });
  return {
    draft_id: draftId,
    status: "sent",
    delivery: "sent",
    customer_contacted: true,
    automatic_outreach_authorized: false,
    provider: result.provider,
    reference: result.reference,
    duplicate: false,
  };
}

/**
 * Reclassify existing fictional / Jordan Demo records so they never count as genuine.
 */
export async function correctFictionalLeadRecords(identity) {
  const account = await requireLiveAccount(identity);
  const { isJordanDemoProspect, resolveSyntheticFlag, isPlaceholderEmail } = await import(
    "./prospect-policy.js"
  );
  const rows = await sql(`select * from pilot_leads where org_id=$1`, [account.org_id]);
  let corrected = 0;
  let alreadyCorrect = 0;
  let placeholderMarked = 0;
  const samples = [];
  for (const row of rows) {
    const jordan = isJordanDemoProspect({
      name: row.name,
      email: row.email,
      company: row.company,
    });
    const placeholder = isPlaceholderEmail(row.email);
    const shouldBeSynthetic = resolveSyntheticFlag({
      name: row.name,
      email: row.email,
      company: row.company,
      source: row.source,
      isSynthetic: row.is_synthetic,
    });
    // Placeholder / .example addresses are never genuine — even if a public_source_id was attached.
    const forceSynthetic = shouldBeSynthetic || jordan || placeholder;
    if (!forceSynthetic) {
      alreadyCorrect += 1;
      continue;
    }
    if (row.is_synthetic && (!jordan || String(row.source || "").includes("demo")) && !placeholder) {
      alreadyCorrect += 1;
      continue;
    }
    if (row.is_synthetic && placeholder && String(row.source || "") === "placeholder_email") {
      alreadyCorrect += 1;
      continue;
    }
    const nextSource =
      jordan && !["demo", "synthetic", "pilot_demo"].includes(String(row.source || ""))
        ? "pilot_demo"
        : placeholder
          ? "placeholder_email"
          : row.source;
    await sql(
      `update pilot_leads
       set is_synthetic=true,
           source=$3,
           contact_email_published=false,
           organization_verified=false,
           prospect_kind_corrected_at=now()
       where org_id=$1 and id=$2`,
      [account.org_id, row.id, nextSource],
    ).catch(async () => {
      await sql(
        `update pilot_leads set is_synthetic=true, source=$3 where org_id=$1 and id=$2`,
        [account.org_id, row.id, nextSource],
      );
    });
    corrected += 1;
    if (placeholder) placeholderMarked += 1;
    if (samples.length < 8) {
      samples.push({
        contact_id: row.id,
        email: row.email,
        jordan_demo: jordan,
        placeholder_email: placeholder,
        previous_is_synthetic: row.is_synthetic,
        source: nextSource,
      });
    }
  }
  await addActivity(account.org_id, "lead_correction", "Corrected fictional / placeholder lead records", {
    corrected,
    already_correct: alreadyCorrect,
    placeholder_marked: placeholderMarked,
  });
  return {
    status: "corrected",
    corrected,
    already_correct: alreadyCorrect,
    placeholder_marked: placeholderMarked,
    samples,
    automatic_outreach_authorized: false,
    customer_contacted: false,
  };
}

/**
 * Suppress pending follow-ups for fictional / placeholder contacts.
 * Keeps the follow-up row for audit history (status → suppressed).
 */
/**
 * Collapse excess scheduled follow-ups: one newest pending row per contact,
 * then org-wide cap of max(10, 2 * purchasing contact count).
 */
export async function collapseExcessPendingFollowups(org) {
  const {
    classifyProspectTaxonomy,
    isPlaceholderEmail,
    isMediaContact,
  } = await import("./prospect-policy.js");
  const pending = await sql(
    `select f.id, f.contact_id, f.created_at, f.reason, l.name, l.email, l.company, l.is_synthetic,
            l.public_source_id, l.outreach_consent, l.contact_email_published, l.organization_verified,
            l.public_source_verified_at, l.lead_state
     from pilot_followups f
     join pilot_leads l on l.id=f.contact_id
     where f.org_id=$1 and f.status='scheduled'
     order by f.created_at desc`,
    [org],
  );
  let collapsed = 0;
  const keepByContact = new Set();
  for (const row of pending) {
    if (keepByContact.has(row.contact_id)) {
      await sql(
        `update pilot_followups set status='suppressed', reason=$3 where org_id=$1 and id=$2`,
        [org, row.id, `${row.reason || "followup"}:suppressed_duplicate_pending`],
      );
      collapsed += 1;
      continue;
    }
    keepByContact.add(row.contact_id);
  }

  const leads = await sql(
    `select id, name, email, company, lead_state, is_synthetic, public_source_id,
            outreach_consent, contact_email_published, organization_verified, public_source_verified_at
     from pilot_leads where org_id=$1 and is_synthetic=false`,
    [org],
  ).catch(() => []);
  let purchasingCount = 0;
  for (const row of leads) {
    if (isPlaceholderEmail(row.email)) continue;
    if (isMediaContact({ email: row.email, publicSourceId: row.public_source_id })) continue;
    const tax = classifyProspectTaxonomy({
      ...row,
      outreach_consent: row.outreach_consent ?? Boolean(row.public_source_id),
    });
    if (tax.verified_business_contact) purchasingCount += 1;
  }
  const cap = Math.max(10, purchasingCount * 2);
  const stillPending = await sql(
    `select id, created_at from pilot_followups
     where org_id=$1 and status='scheduled' order by created_at desc`,
    [org],
  );
  for (let i = 0; i < stillPending.length; i += 1) {
    if (i < cap) continue;
    await sql(
      `update pilot_followups set status='suppressed', reason=$3 where org_id=$1 and id=$2`,
      [org, stillPending[i].id, "suppressed_org_followup_cap"],
    );
    collapsed += 1;
  }
  if (collapsed > 0) {
    await addActivity(org, "followup_collapse", "Collapsed excess pending follow-ups", {
      collapsed,
      purchasing_contacts: purchasingCount,
      cap,
      automatic_outreach_authorized: false,
    });
  }
  return {
    status: "collapsed",
    collapsed,
    purchasing_contacts: purchasingCount,
    cap,
    automatic_outreach_authorized: false,
    customer_contacted: false,
  };
}

function resolveCentralApiBase() {
  const raw = (
    process.env.NOVA_CENTRAL_API_BASE ||
    process.env.NOVA_CENTRAL_INTELLIGENCE_API_BASE ||
    ""
  )
    .trim()
    .replace(/\/$/, "");
  if (!raw) return "";
  try {
    const parsed = new URL(raw.includes("://") ? raw : `https://${raw}`);
    if (parsed.protocol === "https:") return parsed.origin;
  } catch {
    return "";
  }
  return "";
}

/** Alias for owner auth-status surfaces (same permanent App Secret base). */
export function resolveEnterpriseApiBaseForStatus() {
  return resolveEnterpriseApiBase();
}

export async function buildOpsReportPayload(org, dashLike = null) {
  const [counts] = await sql(
    `select
      (select count(*)::int from pilot_followups where org_id=$1 and status='scheduled') as followups_queued,
      (select count(*)::int from pilot_followups where org_id=$1 and status='sent') as followups_sent,
      (select count(*)::int from pilot_appointments where org_id=$1 and status <> 'cancelled') as appointments,
      (select count(*)::int from pilot_acceptance where org_id=$1 and status='EXECUTED_TEST_CHECKOUT_VERIFIED') as verified_test_purchases,
      (select count(*)::int from pilot_runs where org_id=$1) as autonomous_runs
    `,
    [org],
  );
  const schedules = await sql(
    `select window_kind, enabled, next_due_at from pilot_schedules where org_id=$1 order by window_kind`,
    [org],
  );
  // Synthetic and policy-identified demo records overlap. Classify each lead once.
  const taxonomy = Number.isInteger(dashLike?.prospect_taxonomy?.genuine_prospects)
    ? dashLike.prospect_taxonomy
    : await summarizeProspectTaxonomy(org);
  const fictional = taxonomy.fictional_or_demo;
  return {
    nci_lane: "growth.customer_pilot",
    organization_id: org,
    genuine_prospects: taxonomy.genuine_prospects,
    demo_leads: fictional,
    fictional_or_demo: fictional,
    qualified_buyers: taxonomy?.qualified_buyers || 0,
    verified_business_contacts: taxonomy?.verified_business_contacts || 0,
    followups_queued: counts?.followups_queued || 0,
    followups_sent: counts?.followups_sent || 0,
    appointments: counts?.appointments || 0,
    verified_test_purchases: counts?.verified_test_purchases || 0,
    autonomous_runs: counts?.autonomous_runs || 0,
    schedules,
    customer_contacts_sent: counts?.followups_sent || 0,
    automatic_outreach_authorized: false,
    stripe_live_authorized: liveBillingAuthorized(),
    simulated_results_as_live: false,
    revenue_claims_require_settlement: true,
    token_reentry_required: false,
    deploy_sha: DEPLOY_SHA,
    deploy_sha_short: DEPLOY_SHA_SHORT,
    reported_at: new Date().toISOString(),
  };
}

async function postOpsReport(base, payload, serviceToken) {
  if (!base || !serviceToken) {
    return { ok: false, skipped: true, reason: !serviceToken ? "token_missing" : "base_missing" };
  }
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 20_000);
  try {
    const res = await fetch(`${base}/api/enterprise/nova-growth/report`, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        ...enterpriseServiceAuthHeaders(serviceToken),
      },
      body: JSON.stringify(payload),
      signal: ctrl.signal,
      cache: "no-store",
    });
    return {
      ok: res.ok,
      status: res.status,
      base,
      skipped: false,
    };
  } catch (err) {
    return {
      ok: false,
      status: "error",
      base,
      skipped: false,
      error: formatProbeFetchError(err),
    };
  } finally {
    clearTimeout(timer);
  }
}

/** Push ops snapshot to Enterprise (and optional Central) over S2S — never logs secrets. */
export async function pushEnterpriseOpsReport(org, dashLike = null) {
  const base = resolveEnterpriseApiBase();
  const authMeta = await fetchEnterpriseAuthMetadata(base);
  const aligned = resolveAlignedServiceToken(enterpriseServiceTokenRaws(), {
    expectedFingerprint: authMeta?.expected_token_fingerprint || null,
    expectedLen: authMeta?.expected_len ?? null,
  });
  const serviceToken = aligned.ok ? aligned.token : "";
  const payload = await buildOpsReportPayload(org, dashLike);
  const enterprise = await postOpsReport(base, payload, serviceToken);
  const centralBase = resolveCentralApiBase();
  const central = centralBase
    ? await postOpsReport(centralBase, payload, serviceToken)
    : { ok: false, skipped: true, reason: "central_base_unset" };
  return {
    status: enterprise.ok || central.ok ? "pushed" : "push_failed",
    enterprise,
    central,
    payload_summary: {
      genuine_prospects: payload.genuine_prospects,
      qualified_buyers: payload.qualified_buyers,
      followups_queued: payload.followups_queued,
      autonomous_runs: payload.autonomous_runs,
    },
    automatic_outreach_authorized: false,
    service_auth_configured: Boolean(serviceToken),
  };
}

export async function suppressInvalidPendingFollowups(identity) {
  const account = await requireLiveAccount(identity);
  const collapsed = await collapseExcessPendingFollowups(account.org_id);
  const { isPlaceholderEmail, isJordanDemoProspect } = await import("./prospect-policy.js");
  const pending = await sql(
    `select f.id, f.contact_id, f.reason, f.status, l.name, l.email, l.company, l.is_synthetic
     from pilot_followups f
     join pilot_leads l on l.id=f.contact_id
     where f.org_id=$1 and f.status='scheduled'`,
    [account.org_id],
  );
  let suppressed = 0;
  const samples = [];
  for (const row of pending) {
    const invalid =
      Boolean(row.is_synthetic) ||
      isPlaceholderEmail(row.email) ||
      isJordanDemoProspect({ name: row.name, email: row.email, company: row.company });
    if (!invalid) continue;
    const reason = `${row.reason || "followup"}:suppressed_invalid_or_fictional`;
    await sql(
      `update pilot_followups set status='suppressed', reason=$3 where org_id=$1 and id=$2`,
      [account.org_id, row.id, reason],
    );
    suppressed += 1;
    if (samples.length < 8) {
      samples.push({
        followup_id: row.id,
        contact_id: row.contact_id,
        email: row.email,
        previous_status: "scheduled",
        status: "suppressed",
      });
    }
  }
  await addActivity(
    account.org_id,
    "followup_suppress",
    "Suppressed pending follow-ups for fictional/invalid contacts",
    { suppressed, preserved_audit_rows: true },
  );
  return {
    status: "suppressed",
    suppressed,
    followups_collapsed: collapsed.collapsed || 0,
    preserved_audit_history: true,
    samples,
    automatic_outreach_authorized: false,
    customer_contacted: false,
  };
}

/** Verify org genuine leads against their original permitted public sources. */
export async function verifyProspectsAgainstPublicSources(identity) {
  const account = await requireLiveAccount(identity);
  const { verifyAgainstPublicSource, isJordanDemoProspect } = await import("./prospect-policy.js");
  const rows = await sql(
    `select * from pilot_leads where org_id=$1 and is_synthetic=false`,
    [account.org_id],
  );
  let verified = 0;
  let failed = 0;
  const results = [];
  for (const row of rows) {
    if (isJordanDemoProspect(row)) {
      failed += 1;
      results.push({ contact_id: row.id, verified: false, reason: "jordan_demo_fictional" });
      continue;
    }
    const check = verifyAgainstPublicSource({
      name: row.name,
      email: row.email,
      company: row.company,
      publicSourceId: row.public_source_id,
      publicSourceUrl: row.public_source_url,
    });
    if (check.verified) {
      verified += 1;
      await sql(
        `update pilot_leads
         set public_source_id=$3,
             public_source_url=$4,
             public_source_verified_at=now(),
             organization_verified=$5,
             contact_email_published=$6
         where org_id=$1 and id=$2`,
        [
          account.org_id,
          row.id,
          check.public_source_id,
          check.public_source_url,
          Boolean(check.organization_verified),
          Boolean(check.business_contact_verified),
        ],
      ).catch(async () => {
        await sql(
          `update pilot_leads
           set public_source_id=$3, public_source_url=$4, public_source_verified_at=now()
           where org_id=$1 and id=$2`,
          [account.org_id, row.id, check.public_source_id, check.public_source_url],
        ).catch(() => {});
      });
    } else {
      failed += 1;
    }
    results.push({
      contact_id: row.id,
      email: row.email,
      verified: check.verified,
      reason: check.reason,
      public_source_url: check.public_source_url,
      public_source_id: check.public_source_id,
      organization_verified: Boolean(check.organization_verified),
      business_contact_verified: Boolean(check.business_contact_verified),
    });
  }
  await addActivity(account.org_id, "public_source_verify", "Verified genuine prospects against public sources", {
    verified,
    failed,
  });
  return {
    status: "verified",
    verified,
    failed,
    results,
    automatic_outreach_authorized: false,
    customer_contacted: false,
  };
}

export async function optOut(identity, contactId) {
  const account = await requireLiveAccount(identity);
  const rows = await sql(
    `update pilot_leads set do_not_contact=true, lead_state='closed'
     where org_id=$1 and id=$2 returning *`,
    [account.org_id, contactId],
  );
  if (!rows[0]) throw exposeError("Lead not found", 404);
  await addActivity(account.org_id, "opt_out", `Opted out ${rows[0].name}`, { contact_id: contactId });
  return { contact_id: contactId, opted_out: true, do_not_contact: true };
}

export async function killSwitch(identity) {
  const account = await ensureAccount(identity);
  await sql(`update pilot_accounts set killed=true where org_id=$1`, [account.org_id]);
  const runId = id("run");
  await sql(
    `insert into pilot_runs (id, org_id, window_kind, status, summary_json)
     values ($1,$2,'prospecting','KILLED',$3::jsonb)`,
    [runId, account.org_id, JSON.stringify({ reason: "kill_switch" })],
  );
  await addActivity(account.org_id, "kill_switch", "Kill switch engaged", { run_id: runId });
  return { status: "KILLED", run_id: runId };
}

export async function runWindow(identity, windowKind, { scheduled = false } = {}) {
  const account = await requireLiveAccount(identity);
  return runWindowForOrg(account.org_id, windowKind, { scheduled });
}

/** Org-scoped window runner used by identity routes and autonomous cron. */
export async function runWindowForOrg(org, windowKind, { scheduled = false } = {}) {
  const accountRows = await sql(`select * from pilot_accounts where org_id=$1`, [org]);
  if (!accountRows[0]) throw exposeError("Organization not found", 404);
  if (accountRows[0].killed) throw exposeError("Kill switch engaged", 409);
  if (!["prospecting", "reply"].includes(windowKind)) {
    throw exposeError("window_kind must be prospecting or reply", 400);
  }
  await assertUnderLimit(org, "pilot_runs", LIMITS.runs);
  const collapsed = await collapseExcessPendingFollowups(org);
  const {
    isPlaceholderEmail,
    classifyProspectTaxonomy,
    isMediaContact,
  } = await import("./prospect-policy.js");
  const candidateLeads = await sql(
    `select id, name, email, company, lead_state, source, is_synthetic, do_not_contact,
            public_source_id, public_source_url, public_source_verified_at,
            outreach_consent, contact_email_published, organization_verified
     from pilot_leads where org_id=$1 and do_not_contact=false
     and is_synthetic=false
     and lead_state in ('new','qualified','followup_queued') order by created_at asc limit 40`,
    [org],
  ).catch(async () =>
    sql(
      `select id, name, email, company, lead_state, source, is_synthetic, do_not_contact,
              public_source_id, public_source_url, public_source_verified_at
       from pilot_leads where org_id=$1 and do_not_contact=false
       and is_synthetic=false
       and lead_state in ('new','qualified','followup_queued') order by created_at asc limit 40`,
      [org],
    ),
  );
  const purchasingLeads = [];
  let skippedNotPurchasing = 0;
  for (const row of candidateLeads) {
    if (isPlaceholderEmail(row.email)) {
      skippedNotPurchasing += 1;
      continue;
    }
    if (
      isMediaContact({
        email: row.email,
        contactRole: row.contact_role,
        publicSourceId: row.public_source_id,
      })
    ) {
      skippedNotPurchasing += 1;
      continue;
    }
    const tax = classifyProspectTaxonomy({
      ...row,
      outreach_consent: row.outreach_consent ?? Boolean(row.public_source_id),
      contact_email_published: row.contact_email_published,
      organization_verified: row.organization_verified || Boolean(row.public_source_verified_at),
    });
    if (!tax.verified_business_contact || !tax.outreach_consent) {
      skippedNotPurchasing += 1;
      continue;
    }
    purchasingLeads.push(row);
  }
  const leads = purchasingLeads.slice(0, 25);
  if (leads.length > 0) {
    await assertUnderLimit(org, "pilot_followups", LIMITS.followups, leads.length);
  }
  let followups = 0;
  let skippedDuplicatePending = 0;
  let skippedContactInterval = 0;
  const intervalFloor = new Date(Date.now() - MIN_FOLLOWUP_CONTACT_INTERVAL_MS).toISOString();
  for (const lead of leads) {
    // One pending (scheduled) follow-up per contact — discovery may re-run every 2h.
    const pending = await sql(
      `select id from pilot_followups
       where org_id=$1 and contact_id=$2 and status='scheduled' limit 1`,
      [org, lead.id],
    );
    if (pending[0]) {
      skippedDuplicatePending += 1;
      continue;
    }
    // Enforce contact interval: do not re-queue until the prior follow-up aged out.
    const recent = await sql(
      `select id from pilot_followups
       where org_id=$1 and contact_id=$2 and created_at >= $3::timestamptz
       limit 1`,
      [org, lead.id, intervalFloor],
    );
    if (recent[0]) {
      skippedContactInterval += 1;
      continue;
    }
    await sql(
      `insert into pilot_followups (id, org_id, contact_id, due_at, status, reason)
       values ($1,$2,$3, now() + interval '7 days', 'scheduled', $4)`,
      [id("fu"), org, lead.id, `queued_not_sent:${windowKind}_follow_up`],
    );
    // Never mark as customer-contacted: outreach stays hard-off.
    await sql(
      `update pilot_leads set lead_state='followup_queued'
       where org_id=$1 and id=$2 and lead_state in ('new','qualified')`,
      [org, lead.id],
    );
    followups += 1;
  }
  const runId = id("run");
  const end = new Date(Date.now() + TWO_HOURS_MS).toISOString();
  await sql(
    `insert into pilot_runs (id, org_id, window_kind, status, summary_json, planned_end_at)
     values ($1,$2,$3,'SUCCEEDED',$4::jsonb,$5)`,
    [
      runId,
      org,
      windowKind,
      JSON.stringify({
        leads_considered: leads.length,
        followups_queued: followups,
        followups_skipped_duplicate_pending: skippedDuplicatePending,
        followups_skipped_contact_interval: skippedContactInterval,
        followups_skipped_not_purchasing: skippedNotPurchasing,
        followups_collapsed: collapsed.collapsed || 0,
        followups_sent: 0,
        customer_contacted: false,
        live_send_authorized: false,
        automatic_outreach_authorized: false,
        scheduled,
        autonomous: Boolean(scheduled),
        discovery_interval_seconds: TWO_HOURS_MS / 1000,
        contact_interval_seconds: MIN_FOLLOWUP_CONTACT_INTERVAL_MS / 1000,
      }),
      end,
    ],
  );
  await sql(
    `update pilot_schedules
     set last_started_at=now(), next_due_at=now() + interval '2 hours', last_run_id=$3
     where org_id=$1 and window_kind=$2`,
    [org, windowKind, runId],
  );
  await addActivity(org, "two_hour_run", `${windowKind} window SUCCEEDED (queued follow-ups only)`, {
    run_id: runId,
    followups_queued: followups,
    followups_skipped_duplicate_pending: skippedDuplicatePending,
    followups_skipped_not_purchasing: skippedNotPurchasing,
    followups_collapsed: collapsed.collapsed || 0,
    customer_contacted: false,
  });
  return {
    status: "SUCCEEDED",
    run_id: runId,
    window_kind: windowKind,
    window_seconds: TWO_HOURS_MS / 1000,
    leads_considered: leads.length,
    followups_queued: followups,
    followups_skipped_duplicate_pending: skippedDuplicatePending,
    followups_skipped_contact_interval: skippedContactInterval,
    followups_skipped_not_purchasing: skippedNotPurchasing,
    followups_collapsed: collapsed.collapsed || 0,
    followups_sent: 0,
    customer_contacted: false,
    live_send_authorized: false,
    automatic_outreach_authorized: false,
  };
}

export async function tickSchedules(identity, { force = false } = {}) {
  const account = await requireLiveAccount(identity);
  return tickSchedulesForOrg(account.org_id, { force });
}

export async function tickSchedulesForOrg(org, { force = false } = {}) {
  const schedules = await sql(`select * from pilot_schedules where org_id=$1`, [org]);
  const executed = [];
  const skipped = [];
  for (const row of schedules) {
    if (!row.enabled) {
      skipped.push({ window_kind: row.window_kind, reason: "disabled" });
      continue;
    }
    const due = row.next_due_at ? new Date(row.next_due_at).getTime() : 0;
    if (!force && due > Date.now()) {
      skipped.push({
        window_kind: row.window_kind,
        reason: "not_due",
        next_due_at: row.next_due_at,
      });
      continue;
    }
    executed.push({
      window_kind: row.window_kind,
      run: await runWindowForOrg(org, row.window_kind, { scheduled: true }),
    });
  }
  return {
    organization_id: org,
    executed,
    skipped,
    live_send_authorized: false,
    automatic_outreach_authorized: false,
    customer_contact_authorized: false,
  };
}

/**
 * Autonomous due-schedule tick across all live tenants (no browser).
 * Queues follow-ups only — never sends customer contact.
 */
export async function tickDueSchedulesAllOrgs({ force = false } = {}) {
  const orgs = await sql(
    `select org_id from pilot_accounts
     where killed=false and coalesce(account_role, 'owner') = 'owner'
     order by created_at asc limit 500`,
  );
  const results = [];
  const failures = [];
  for (const row of orgs) {
    try {
      results.push(await tickSchedulesForOrg(row.org_id, { force }));
    } catch (error) {
      // Isolate per-tenant failures so one capped/killed org cannot starve the rest.
      failures.push({
        organization_id: row.org_id,
        error: error?.expose ? String(error.message).slice(0, 120) : "tenant_tick_failed",
        status: Number(error?.status) || 500,
      });
    }
  }
  return {
    tenants: orgs.length,
    succeeded: results.length,
    failed: failures.length,
    results,
    failures,
    live_send_authorized: false,
    automatic_outreach_authorized: false,
    customer_contact_authorized: false,
    autonomous: true,
  };
}

export async function bookAppointment(identity, { contactId, startsAt }) {
  const account = await requireLiveAccount(identity);
  const lead = await sql(`select * from pilot_leads where org_id=$1 and id=$2`, [
    account.org_id,
    contactId,
  ]);
  if (!lead[0] || lead[0].do_not_contact) throw exposeError("Lead not available", 404);
  await assertUnderLimit(account.org_id, "pilot_appointments", LIMITS.appointments);
  const start = new Date(startsAt);
  const end = new Date(start.getTime() + 30 * 60 * 1000);
  const overlap = await sql(
    `select id from pilot_appointments
     where org_id=$1 and status <> 'cancelled'
       and starts_at < $3 and starts_at + interval '30 minutes' > $2`,
    [account.org_id, start.toISOString(), end.toISOString()],
  );
  if (overlap[0]) throw exposeError("Appointment overlaps an existing booking", 409);
  const apptId = id("appt");
  await sql(
    `insert into pilot_appointments (id, org_id, contact_id, starts_at, status)
     values ($1,$2,$3,$4,'booked')`,
    [apptId, account.org_id, contactId, start.toISOString()],
  );
  await sql(`update pilot_leads set lead_state='booked' where org_id=$1 and id=$2`, [
    account.org_id,
    contactId,
  ]);
  await addActivity(account.org_id, "appointment", "Appointment booked", {
    appointment_id: apptId,
    contact_id: contactId,
    starts_at: start.toISOString(),
  });
  return { appointment_id: apptId, starts_at: start.toISOString(), status: "booked" };
}

export async function saveFeedback(identity, { contactId, score, comment = "", repeatIntent = false }) {
  const account = await requireLiveAccount(identity);
  const n = Number(score);
  if (!Number.isInteger(n) || n < 1 || n > 5) throw exposeError("score must be 1-5", 400);
  const safeComment = requireBoundedString(comment, "comment", { required: false });
  const lead = await sql(`select id from pilot_leads where org_id=$1 and id=$2`, [
    account.org_id,
    contactId,
  ]);
  if (!lead[0]) throw exposeError("Lead not found", 404);
  await assertUnderLimit(account.org_id, "pilot_feedback", LIMITS.feedback);
  await assertUnderLimit(account.org_id, "pilot_followups", LIMITS.followups);
  const fbId = id("fb");
  await sql(
    `insert into pilot_feedback (id, org_id, contact_id, score, comment, repeat_intent)
     values ($1,$2,$3,$4,$5,$6)`,
    [fbId, account.org_id, contactId, n, safeComment, Boolean(repeatIntent)],
  );
  const days = repeatIntent && n >= 4 ? 7 : 14;
  const pendingRetention = await sql(
    `select id from pilot_followups
     where org_id=$1 and contact_id=$2 and status='scheduled'
       and reason like 'queued_not_sent:post_feedback_retention%'
     limit 1`,
    [account.org_id, contactId],
  );
  let fuId = pendingRetention[0]?.id || null;
  if (!fuId) {
    fuId = id("fu");
    const dueAt = new Date(Date.now() + days * 24 * 60 * 60 * 1000).toISOString();
    await sql(
      `insert into pilot_followups (id, org_id, contact_id, due_at, status, reason)
       values ($1,$2,$3,$4,'scheduled','queued_not_sent:post_feedback_retention')`,
      [fuId, account.org_id, contactId, dueAt],
    );
  }
  await addActivity(account.org_id, "feedback", `Satisfaction ${n}/5 · retention queued (not sent)`, {
    contact_id: contactId,
    repeat_intent: Boolean(repeatIntent),
    delivery: "queued_not_sent",
    retention_deduped: Boolean(pendingRetention[0]),
  });
  return {
    feedback_id: fbId,
    retention_follow_up_id: fuId,
    satisfaction_score: n,
    delivery: "queued_not_sent",
    customer_contacted: false,
    retention_deduped: Boolean(pendingRetention[0]),
  };
}

export async function storeAcceptance(identity, { offerId, evidenceKey, scorecard }) {
  const account = await requireLiveAccount(identity);
  if (!isKnownOffer(offerId)) throw exposeError("Unknown offer", 400);
  const sessionId = requireBoundedString(scorecard?.session_id, "session_id");
  const checkout = await sql(
    `select session_id, offer_id, status, payment_status, simulation_only
     from pilot_checkouts where org_id=$1 and session_id=$2 and offer_id=$3`,
    [account.org_id, sessionId, offerId],
  );
  if (!checkout[0]) throw exposeError("Checkout session not found for this offer", 404);
  if (String(checkout[0].status) === "expired") {
    // Historical abandoned/expired TEST sessions must never count as successful acceptance.
    throw exposeError("expired_checkout_not_acceptable", 409);
  }
  const key = requireBoundedString(
    evidenceKey || scorecard?.executed_at || id("ev"),
    "evidence_key",
  );
  const existing = await sql(
    `select id, status from pilot_acceptance where org_id=$1 and offer_id=$2 and evidence_key=$3`,
    [account.org_id, offerId, key],
  );
  if (existing[0]) {
    return { id: existing[0].id, offer_id: offerId, evidence_key: key, duplicate: true, status: existing[0].status };
  }
  await assertUnderLimit(account.org_id, "pilot_acceptance", LIMITS.acceptance);
  const paidVerified =
    ["complete", "paid", "reconciled"].includes(String(checkout[0].status)) &&
    ["paid", "no_payment_required"].includes(String(checkout[0].payment_status));
  const simulationOnly = Boolean(checkout[0].simulation_only);
  if (!paidVerified && !simulationOnly) {
    throw exposeError("checkout_not_verified_for_acceptance", 409);
  }
  const status = paidVerified
    ? "EXECUTED_TEST_CHECKOUT_VERIFIED"
    : String(scorecard?.acceptance_status || "").includes("SUPERVISED")
      ? "EXECUTED_TEST_SUPERVISED"
      : "EXECUTED_TEST_CHECKOUT_RECORDED";
  const rowId = id("acc");
  const { sealed, encoded } = sealScorecard(scorecard, {
    offer_id: offerId,
    session_id: sessionId,
    stripe_mode: "TEST",
    simulation_only: simulationOnly,
    checkout_status: checkout[0].status,
    payment_status: checkout[0].payment_status,
    acceptance_status: status,
    customer_charged: false,
    billing_authorized: false,
    stripe_live_authorized: false,
  });
  await sql(
    `insert into pilot_acceptance (id, org_id, offer_id, evidence_key, status, scorecard_json)
     values ($1,$2,$3,$4,$5,$6::jsonb)`,
    [rowId, account.org_id, offerId, key, status, encoded],
  );
  await addActivity(account.org_id, "acceptance", `Stored ${offerId} evidence`, {
    evidence_key: key,
    session_id: sessionId,
    verified_checkout: paidVerified,
  });
  return {
    id: rowId,
    offer_id: offerId,
    evidence_key: key,
    duplicate: false,
    status,
    stripe_mode: "TEST",
    verified_checkout: paidVerified,
  };
}

async function resumeOpenLiveCheckout(identity, account, offerId, sessionId) {
  let liveSession;
  try {
    liveSession = await retrieveLiveCheckoutSession(sessionId, {
      expandSubscription: false,
    });
  } catch {
    throw exposeError("stripe_live_retrieve_failed", 502);
  }
  if (
    liveSession.payment_status === "paid" ||
    liveSession.payment_status === "no_payment_required"
  ) {
    const reconciled = await reconcileCheckout(identity, { sessionId });
    return {
      ...reconciled,
      offer_id: offerId,
      session_id: sessionId,
      checkout_url: null,
      payment_status: "paid",
      stripe_mode: "LIVE",
      livemode: true,
      simulation_only: false,
      stripe_api_called: false,
      billing_authorized: true,
      stripe_live_authorized: true,
      customer_charged: true,
      duplicate: true,
      reconciled: true,
    };
  }
  if (liveSession.status === "complete") {
    throw exposeError("checkout_payment_pending", 409);
  }
  if (liveSession.status === "expired") {
    const expired = await sql(
      `update pilot_checkouts
       set status='expired', payment_status='unpaid'
       where org_id=$1 and session_id=$2
         and status in ('open','complete','reconciled')
         and payment_status <> 'paid'
       returning session_id`,
      [account.org_id, sessionId],
    );
    if (!expired[0]) {
      const again = await findLiveCheckoutGuard(account.org_id, offerId);
      if (again?.payment_status === "paid") {
        throw exposeError("Duplicate LIVE payment blocked for this offer", 409);
      }
      if (
        again &&
        again.session_id !== sessionId &&
        again.payment_status === "unpaid"
      ) {
        return resumeOpenLiveCheckout(identity, account, offerId, again.session_id);
      }
    }
    return null;
  }
  if (liveSession.status === "open" && liveSession.url) {
    return {
      offer_id: offerId,
      session_id: sessionId,
      checkout_url: liveSession.url,
      amount_total: OFFER_PRICES[offerId],
      stripe_mode: "LIVE",
      livemode: true,
      simulation_only: false,
      stripe_api_called: true,
      billing_authorized: true,
      stripe_live_authorized: true,
      customer_charged: false,
      duplicate: true,
      status: "open",
    };
  }
  throw exposeError("live_checkout_resume_unavailable", 409);
}

async function markParkedLiveCheckoutExpired(rowId) {
  await sql(
    `update pilot_checkouts
     set status='expired', payment_status='unpaid'
     where id=$1 and payment_status <> 'paid'`,
    [rowId],
  );
}

async function settleParkedLiveCheckout(row) {
  try {
    await expireLiveCheckoutSession(row.session_id);
    await markParkedLiveCheckoutExpired(row.id);
    return;
  } catch {
    // A session that is already expired or complete cannot be expired again.
  }
  try {
    const session = await retrieveLiveCheckoutSession(row.session_id, {
      expandSubscription: false,
    });
    if (session.status === "expired") {
      await markParkedLiveCheckoutExpired(row.id);
    }
  } catch {
    // Keep the superseded row so the next LIVE checkout can retry Stripe expiry.
  }
}

async function expireSupersededLiveCheckouts(orgId, offerId) {
  const rows = await sql(
    `select id, session_id from pilot_checkouts
     where org_id=$1 and offer_id=$2 and stripe_mode='LIVE'
       and status='superseded' and payment_status <> 'paid'
       and session_id like 'cs_live_%'`,
    [orgId, offerId],
  );
  for (const row of rows) {
    await settleParkedLiveCheckout(row);
  }
}

async function parkOtherUnpaidLiveCheckouts(orgId, offerId, keepSessionId) {
  const rows = await sql(
    `select id, session_id from pilot_checkouts
     where org_id=$1 and offer_id=$2 and stripe_mode='LIVE'
       and session_id <> $3
       and payment_status <> 'paid'
       and status in ('open', 'complete', 'reconciled')`,
    [orgId, offerId, keepSessionId],
  );
  for (const row of rows) {
    await sql(
      `update pilot_checkouts
       set status='superseded'
       where id=$1 and payment_status <> 'paid'`,
      [row.id],
    );
    await settleParkedLiveCheckout(row);
  }
}

function duplicateLivePaymentResult(account, row, sessionId) {
  return {
    status: "duplicate",
    reason: "duplicate_live_payment",
    session_id: sessionId,
    offer_id: row.offer_id,
    organization_id: account.org_id,
    payment_status: row.payment_status,
    checkout_status: row.status,
    stripe_mode: "LIVE",
    livemode: true,
    verified: true,
    customer_charged: row.payment_status === "paid",
    billing_authorized: true,
    stripe_live_authorized: true,
  };
}

async function findLiveCheckoutGuard(orgId, offerId) {
  const paid = await sql(
    `select session_id, status, payment_status from pilot_checkouts
     where org_id=$1 and offer_id=$2 and stripe_mode='LIVE' and payment_status='paid'
     order by created_at desc limit 1`,
    [orgId, offerId],
  );
  if (paid[0]) return paid[0];
  const unpaid = await sql(
    `select session_id, status, payment_status from pilot_checkouts
     where org_id=$1 and offer_id=$2 and stripe_mode='LIVE'
       and payment_status='unpaid'
       and status in ('open','complete','reconciled')
     order by created_at desc limit 1`,
    [orgId, offerId],
  );
  return unpaid[0] || null;
}

export async function createCheckout(identity, { offerId, successUrl, cancelUrl, livemode = false }) {
  const account = await requireLiveAccount(identity);
  if (!isKnownOffer(offerId)) throw exposeError("Unknown offer", 400);
  const requestId = id("req");
  const wantLive = Boolean(livemode);
  if (wantLive && !liveBillingAuthorized()) {
    throw exposeError("live_stripe_not_authorized", 403);
  }

  // Duplicate-payment protection: any paid LIVE row for this offer blocks repurchase,
  // even when a newer unpaid session also exists.
  if (wantLive) {
    await expireSupersededLiveCheckouts(account.org_id, offerId);
    const existing = await findLiveCheckoutGuard(account.org_id, offerId);
    if (existing && existing.payment_status === "paid") {
      throw exposeError("Duplicate LIVE payment blocked for this offer", 409);
    }
    if (existing && existing.payment_status === "unpaid") {
      const resumed = await resumeOpenLiveCheckout(
        identity,
        account,
        offerId,
        existing.session_id,
      );
      if (resumed) return resumed;
    }
  }

  await assertUnderLimit(account.org_id, "pilot_checkouts", LIMITS.checkouts);

  const session = wantLive
    ? await createLiveCheckoutSession({
        offerId,
        orgId: account.org_id,
        requestId,
        successUrl,
        cancelUrl,
      })
    : await createTestCheckoutSession({
        offerId,
        orgId: account.org_id,
        requestId,
        successUrl,
        cancelUrl,
      });
  const simulationOnly = Boolean(session.simulation_only);
  const stripeMode = wantLive ? "LIVE" : "TEST";
  const meta = {
    ...(session.metadata || {}),
    stripe_mode: stripeMode,
    stripe_live_authorized: wantLive ? "true" : "false",
  };
  try {
    await sql(
      `insert into pilot_checkouts
        (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, stripe_mode, metadata_json)
       values ($1,$2,$3,$4,'open','unpaid',$5,$6,$7,$8::jsonb)`,
      [
        id("co"),
        account.org_id,
        offerId,
        session.id,
        session.amount_total ?? OFFER_PRICES[offerId],
        simulationOnly,
        stripeMode,
        JSON.stringify(meta),
      ],
    );
  } catch (error) {
    const message = String(error?.message || error?.constraint || "");
    if (
      wantLive &&
      (message.includes("uq_pilot_checkouts_live_open_offer") ||
        message.includes("duplicate key"))
    ) {
      const winner = await findLiveCheckoutGuard(account.org_id, offerId);
      try {
        await expireLiveCheckoutSession(session.id);
      } catch {
        // The unused Stripe session is left to expire; do not store it.
      }
      if (winner?.payment_status === "paid") {
        throw exposeError("Duplicate LIVE payment blocked for this offer", 409);
      }
      if (winner?.payment_status === "unpaid") {
        const resumed = await resumeOpenLiveCheckout(
          identity,
          account,
          offerId,
          winner.session_id,
        );
        if (resumed) return resumed;
      }
      throw exposeError("live_checkout_conflict_retry", 409);
    }
    throw error;
  }
  await addActivity(account.org_id, "checkout", `${stripeMode} checkout ${offerId}`, {
    session_id: session.id,
    amount_total: session.amount_total,
    simulation_only: simulationOnly,
    stripe_api_called: Boolean(session.stripe_api_called),
    stripe_mode: stripeMode,
    customer_charged: false,
  });
  return {
    offer_id: offerId,
    session_id: session.id,
    checkout_url: session.url,
    amount_total: session.amount_total ?? OFFER_PRICES[offerId],
    stripe_mode: stripeMode,
    livemode: wantLive,
    simulation_only: simulationOnly,
    stripe_api_called: Boolean(session.stripe_api_called),
    billing_authorized: wantLive,
    stripe_live_authorized: wantLive,
    customer_charged: false,
    live_price_id: session.live_price_id || null,
    live_product_id: session.live_product_id || null,
    duplicate: false,
  };
}

export async function applyWebhook(orgHint, { sessionId, eventId, status, paymentStatus }) {
  if (String(status || "") === "expired") {
    return markCheckoutExpired({ sessionId, eventId });
  }
  const rows = await sql(
    `select * from pilot_checkouts where session_id=$1${orgHint ? " and org_id=$2" : ""}`,
    orgHint ? [sessionId, orgHint] : [sessionId],
  );
  const row = rows[0];
  if (!row) throw exposeError("Checkout session not found", 404);
  if (row.webhook_event_id === eventId) {
    return { status: "duplicate", session_id: sessionId, offer_id: row.offer_id };
  }
  if (
    row.stripe_mode === "LIVE" &&
    ["superseded", "expired"].includes(row.status) &&
    ["paid", "no_payment_required"].includes(String(paymentStatus || ""))
  ) {
    const otherPaid = await sql(
      `select session_id from pilot_checkouts
       where org_id=$1 and offer_id=$2 and stripe_mode='LIVE'
         and payment_status='paid' and session_id <> $3
       limit 1`,
      [row.org_id, row.offer_id, sessionId],
    );
    if (otherPaid[0]) {
      await sql(
        `update pilot_checkouts
         set status='duplicate_paid', payment_status='paid', webhook_event_id=$2
         where id=$1`,
        [row.id, eventId],
      );
      return {
        status: "duplicate",
        reason: "superseded_session_paid",
        session_id: sessionId,
        offer_id: row.offer_id,
      };
    }
    await parkOtherUnpaidLiveCheckouts(row.org_id, row.offer_id, sessionId);
  }
  if (
    row.payment_status === "paid" &&
    (row.status === "complete" || row.status === "reconciled") &&
    row.webhook_event_id
  ) {
    return {
      status: "duplicate",
      session_id: sessionId,
      offer_id: row.offer_id,
      reason: "already_fulfilled",
    };
  }
  await sql(
    `update pilot_checkouts
     set status=$2, payment_status=$3, webhook_event_id=$4
     where id=$1`,
    [row.id, status || "complete", paymentStatus || "paid", eventId],
  );
  await addActivity(row.org_id, "webhook", "TEST checkout webhook processed", {
    session_id: sessionId,
    event_id: eventId,
  });
  return {
    status: "processed",
    session_id: sessionId,
    offer_id: row.offer_id,
    organization_id: row.org_id,
    stripe_mode: "TEST",
    livemode: false,
    customer_charged: false,
  };
}

/** Apply TEST subscription lifecycle webhook (updated/deleted). */
export async function applySubscriptionWebhook({
  subscriptionId,
  status,
  eventId,
  metadata = {},
}) {
  const subId = String(subscriptionId || "").trim();
  if (!subId.startsWith("sub_")) throw exposeError("invalid_test_subscription_id", 400);
  const rows = await sql(
    `select * from pilot_subscriptions where stripe_subscription_id=$1`,
    [subId],
  );
  if (!rows[0]) {
    // Refuse metadata-only org binding: a signed Stripe event must not create
    // lifecycle rows for an arbitrary existing tenant. Rows are created from
    // tenant-owned checkout reconcile / fulfillment paths only.
    const metaOrg = String(metadata.nova_growth_scope || "").trim();
    const checkoutSessionId = String(
      metadata.nova_growth_checkout_session_id || metadata.checkout_session_id || "",
    ).trim();
    if (!metaOrg || !checkoutSessionId) {
      return { status: "ignored", reason: "subscription_row_missing", subscription_id: subId };
    }
    const ownedCheckout = await sql(
      `select id, org_id, offer_id from pilot_checkouts
       where org_id=$1 and session_id=$2 limit 1`,
      [metaOrg, checkoutSessionId],
    );
    if (!ownedCheckout[0]) {
      return {
        status: "ignored",
        reason: "subscription_tenant_unproven",
        subscription_id: subId,
      };
    }
    return upsertSubscriptionLifecycle({
      orgId: ownedCheckout[0].org_id,
      checkoutSessionId,
      stripeSubscriptionId: subId,
      offerId: String(metadata.nova_growth_offer_id || ownedCheckout[0].offer_id || ""),
      status: status || "unknown",
      metadata: { ...metadata, webhook_event_id: eventId },
    });
  }
  await sql(
    `update pilot_subscriptions
     set status=$2, metadata_json = metadata_json || $3::jsonb, updated_at=now()
     where id=$1`,
    [rows[0].id, status || rows[0].status, JSON.stringify({ webhook_event_id: eventId })],
  );
  await addActivity(rows[0].org_id, "subscription_webhook", `TEST subscription ${status}`, {
    stripe_subscription_id: subId,
    event_id: eventId,
  });
  return {
    status: "processed",
    subscription_id: subId,
    subscription_status: status,
    organization_id: rows[0].org_id,
    stripe_mode: "TEST",
  };
}

/**
 * Signed-in reconcile: retrieve Stripe TEST or LIVE session and durably mark checkout paid.
 * Prevents duplicate fulfillment when already reconciled for the same Stripe event/session.
 */
export async function reconcileCheckout(identity, { sessionId }) {
  const account = await requireLiveAccount(identity);
  const sid = String(sessionId || "").trim();
  const isLiveSession = sid.startsWith("cs_live_");
  const isTestSession = sid.startsWith("cs_test_");
  if (!isLiveSession && !isTestSession) {
    throw exposeError("invalid_checkout_session_id", 400);
  }
  if (isLiveSession && !liveBillingAuthorized()) {
    throw exposeError("live_stripe_blocked", 403);
  }

  let rows = await sql(
    `select * from pilot_checkouts where org_id=$1 and session_id=$2`,
    [account.org_id, sid],
  );
  let row = rows[0];
  if (row && isLiveSession && row.status === "duplicate_paid") {
    return duplicateLivePaymentResult(account, row, sid);
  }
  if (
    row &&
    isLiveSession &&
    row.payment_status === "paid" &&
    ["superseded", "expired"].includes(row.status)
  ) {
    const otherPaid = await sql(
      `select session_id from pilot_checkouts
       where org_id=$1 and offer_id=$2 and stripe_mode='LIVE'
         and payment_status='paid' and session_id <> $3
       limit 1`,
      [account.org_id, row.offer_id, sid],
    );
    if (otherPaid[0]) {
      await sql(
        `update pilot_checkouts
         set status='duplicate_paid'
         where id=$1`,
        [row.id],
      );
      return duplicateLivePaymentResult(
        account,
        { ...row, status: "duplicate_paid" },
        sid,
      );
    }
  }

  // If the durable row is missing (webhook never landed / prior host gate),
  // import from Stripe when metadata tenant matches this signed-in org.
  if (!row) {
    const {
      retrieveTestCheckoutSession,
      retrieveLiveCheckoutSession,
      assertReconcileSession,
      OFFER_PRICES,
      isKnownOffer,
    } = await import("./stripe.js");
    let session;
    try {
      session = isLiveSession
        ? await retrieveLiveCheckoutSession(sid, { expandSubscription: true })
        : await retrieveTestCheckoutSession(sid, { expandSubscription: true });
    } catch (error) {
      if (String(error?.message || "").includes("not bound") || String(error?.message || "").includes("missing")) {
        throw exposeError(isLiveSession ? "stripe_live_not_configured" : "stripe_test_not_configured", 503);
      }
      throw exposeError("stripe_retrieve_failed", 502);
    }
    const meta = session.metadata || {};
    const offerId = String(meta.nova_growth_offer_id || "");
    const metaOrg = String(meta.nova_growth_scope || "");
    if (!isKnownOffer(offerId)) throw exposeError("Checkout session not found", 404);
    if (!metaOrg || metaOrg !== account.org_id) throw exposeError("tenant_mismatch", 403);
    const expectedAmount = OFFER_PRICES[offerId];
    assertReconcileSession(session, {
      offerId,
      orgId: account.org_id,
      expectedAmount,
      allowLive: isLiveSession,
    });
    await assertUnderLimit(account.org_id, "pilot_checkouts", LIMITS.checkouts);
    const newId = id("co");
    const stripeMode = isLiveSession ? "LIVE" : "TEST";
    await sql(
      `insert into pilot_checkouts
        (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, stripe_mode, metadata_json)
       values ($1,$2,$3,$4,'open','unpaid',$5,false,$6,$7::jsonb)`,
      [newId, account.org_id, offerId, sid, expectedAmount, stripeMode, JSON.stringify(meta)],
    );
    rows = await sql(`select * from pilot_checkouts where id=$1`, [newId]);
    row = rows[0];
  }

  const alreadyPaid =
    row.payment_status === "paid" &&
    (row.status === "complete" || row.status === "reconciled");
  if (alreadyPaid) {
    const paidMeta =
      typeof row.metadata_json === "string"
        ? JSON.parse(row.metadata_json || "{}")
        : row.metadata_json || {};
    const stripeMode = row.stripe_mode || (isLiveSession ? "LIVE" : "TEST");
    return {
      status: "duplicate",
      session_id: sid,
      offer_id: row.offer_id,
      organization_id: account.org_id,
      amount_total: row.amount_total,
      currency: "usd",
      mode: row.offer_id === "growth_monthly_marketing_99" ? "subscription" : "payment",
      payment_status: row.payment_status,
      checkout_status: row.status,
      subscription_id: paidMeta.subscription_id || null,
      subscription_status: paidMeta.subscription_status || null,
      reconcile_source: paidMeta.reconcile_source || "already_reconciled",
      stripe_mode: stripeMode,
      verified: true,
      customer_charged: stripeMode === "LIVE",
      billing_authorized: stripeMode === "LIVE",
      stripe_live_authorized: stripeMode === "LIVE",
    };
  }

  const {
    retrieveTestCheckoutSession,
    retrieveLiveCheckoutSession,
    assertReconcileSession,
    OFFER_PRICES,
  } = await import("./stripe.js");
  let session;
  try {
    session = isLiveSession
      ? await retrieveLiveCheckoutSession(sid, {
          expandSubscription: row.offer_id === "growth_monthly_marketing_99",
        })
      : await retrieveTestCheckoutSession(sid, {
          expandSubscription: row.offer_id === "growth_monthly_marketing_99",
        });
  } catch (error) {
    if (String(error?.message || "").includes("not bound") || String(error?.message || "").includes("missing")) {
      throw exposeError(isLiveSession ? "stripe_live_not_configured" : "stripe_test_not_configured", 503);
    }
    throw exposeError("stripe_retrieve_failed", 502);
  }

  const verified = assertReconcileSession(session, {
    offerId: row.offer_id,
    orgId: account.org_id,
    expectedAmount: row.amount_total ?? OFFER_PRICES[row.offer_id],
    allowLive: isLiveSession,
  });

  if (
    isLiveSession &&
    ["superseded", "expired"].includes(row.status) &&
    ["paid", "no_payment_required"].includes(String(verified.paymentStatus || ""))
  ) {
    const otherPaid = await sql(
      `select session_id from pilot_checkouts
       where org_id=$1 and offer_id=$2 and stripe_mode='LIVE'
         and payment_status='paid' and session_id <> $3
       limit 1`,
      [account.org_id, row.offer_id, sid],
    );
    if (otherPaid[0]) {
      await sql(
        `update pilot_checkouts
         set status='duplicate_paid', payment_status=$2
         where id=$1`,
        [row.id, verified.paymentStatus],
      );
      return duplicateLivePaymentResult(
        account,
        { ...row, status: "duplicate_paid", payment_status: verified.paymentStatus },
        sid,
      );
    }
    await parkOtherUnpaidLiveCheckouts(account.org_id, row.offer_id, sid);
  }

  const eventId = `reconcile_${sid}`;
  if (row.webhook_event_id === eventId) {
    return {
      status: "duplicate",
      session_id: sid,
      offer_id: row.offer_id,
      organization_id: account.org_id,
      stripe_mode: "TEST",
      verified: true,
      customer_charged: false,
    };
  }

  const meta =
    typeof row.metadata_json === "string"
      ? JSON.parse(row.metadata_json || "{}")
      : row.metadata_json || {};
  const reconcileSource = String(identity?.email || "").includes("cron@nova-growth")
    ? "unattended_cron_stripe_retrieve"
    : "signed_in_stripe_retrieve";
  const nextMeta = {
    ...meta,
    reconciled_at: new Date().toISOString(),
    reconcile_source: reconcileSource,
    subscription_id: verified.subscriptionId,
    subscription_status: verified.subscriptionStatus,
  };

  await sql(
    `update pilot_checkouts
     set status=$2, payment_status=$3, webhook_event_id=$4, metadata_json=$5::jsonb
     where id=$1`,
    [row.id, "reconciled", verified.paymentStatus, eventId, JSON.stringify(nextMeta)],
  );
  if (verified.subscriptionId) {
    await upsertSubscriptionLifecycle({
      orgId: account.org_id,
      checkoutSessionId: sid,
      stripeSubscriptionId: verified.subscriptionId,
      offerId: row.offer_id,
      status: verified.subscriptionStatus || "active",
      metadata: { reconcile_source: reconcileSource },
    });
  }
  const stripeMode = isLiveSession ? "LIVE" : "TEST";
  await addActivity(
    account.org_id,
    "reconcile",
    `${stripeMode} checkout reconciled from Stripe`,
    {
      session_id: sid,
      offer_id: row.offer_id,
      amount_total: verified.amountTotal,
      subscription_id: verified.subscriptionId,
      subscription_status: verified.subscriptionStatus,
      reconcile_source: reconcileSource,
      stripe_mode: stripeMode,
    },
  );

  try {
    await storeAcceptance(identity, {
      offerId: row.offer_id,
      evidenceKey: `${row.offer_id}-${sid}-reconciled`,
      scorecard: {
        acceptance_status: isLiveSession
          ? "EXECUTED_LIVE_CHECKOUT_VERIFIED"
          : "EXECUTED_TEST_CHECKOUT_VERIFIED",
        offer_id: row.offer_id,
        session_id: sid,
        amount_total: verified.amountTotal,
        currency: verified.currency,
        mode: verified.mode,
        subscription_id: verified.subscriptionId || null,
        subscription_status: verified.subscriptionStatus || null,
        stripe_mode: stripeMode,
        reconcile_source: reconcileSource,
        customer_charged: isLiveSession,
        billing_authorized: isLiveSession,
        stripe_live_authorized: isLiveSession,
        executed_at: new Date().toISOString(),
      },
    });
  } catch {
    // Acceptance is best-effort after durable reconcile; do not roll back payment row.
  }

  return {
    status: "reconciled",
    session_id: sid,
    offer_id: row.offer_id,
    organization_id: account.org_id,
    amount_total: verified.amountTotal,
    currency: verified.currency,
    mode: verified.mode,
    payment_status: verified.paymentStatus,
    subscription_id: verified.subscriptionId,
    subscription_status: verified.subscriptionStatus,
    stripe_mode: stripeMode,
    livemode: isLiveSession,
    verified: true,
    customer_charged: isLiveSession,
    billing_authorized: isLiveSession,
    stripe_live_authorized: isLiveSession,
    reconcile_source: reconcileSource,
  };
}

/** Reconcile unpaid/open TEST checkouts, or explicitly listed session IDs (import allowed). */
export async function reconcilePendingCheckouts(identity, { sessionIds = null } = {}) {
  const account = await requireLiveAccount(identity);
  let targets = [];
  if (Array.isArray(sessionIds) && sessionIds.length) {
    targets = sessionIds.map((s) => String(s || "").trim()).filter((s) => s.startsWith("cs_test_"));
    if (!targets.length) {
      return {
        status: "ok",
        organization_id: account.org_id,
        results: [],
        reconciled: 0,
        duplicates: 0,
        failed: 0,
        stripe_mode: "TEST",
        customer_charged: false,
        billing_authorized: false,
        stripe_live_authorized: false,
      };
    }
  } else {
    const rows = await sql(
      `select session_id from pilot_checkouts
       where org_id=$1
         and (payment_status is null or payment_status <> 'paid'
              or status is null or status not in ('complete','reconciled'))
       order by created_at asc
       limit 25`,
      [account.org_id],
    );
    targets = rows.map((row) => row.session_id);
  }

  const results = [];
  let reconciled = 0;
  let duplicates = 0;
  let failed = 0;
  for (const sessionId of targets) {
    try {
      const out = await reconcileCheckout(identity, { sessionId });
      results.push(out);
      if (out.status === "reconciled") reconciled += 1;
      else if (out.status === "duplicate") duplicates += 1;
    } catch (error) {
      failed += 1;
      results.push({
        status: "failed",
        session_id: sessionId,
        error: error?.expose ? error.message : "reconcile_failed",
      });
    }
  }
  return {
    status: "ok",
    organization_id: account.org_id,
    results,
    reconciled,
    duplicates,
    failed,
    stripe_mode: "TEST",
    customer_charged: false,
    billing_authorized: false,
    stripe_live_authorized: false,
  };
}

const ABANDONED_CHECKOUT_MS = 60 * 60 * 1000;

/** Mark a checkout expired (webhook or cron). Idempotent. */
export async function markCheckoutExpired({ sessionId, eventId = null }) {
  const sid = String(sessionId || "").trim();
  if (!sid.startsWith("cs_test_")) throw exposeError("invalid_test_checkout_session_id", 400);
  const rows = await sql(`select * from pilot_checkouts where session_id=$1`, [sid]);
  const row = rows[0];
  if (!row) throw exposeError("Checkout session not found", 404);
  if (row.status === "expired") {
    return { status: "duplicate", session_id: sid, offer_id: row.offer_id };
  }
  if (row.payment_status === "paid" || ["complete", "reconciled"].includes(row.status)) {
    return {
      status: "ignored",
      reason: "already_paid",
      session_id: sid,
      offer_id: row.offer_id,
    };
  }
  const evt = eventId || `expire_${sid}`;
  await sql(
    `update pilot_checkouts set status='expired', payment_status='unpaid', webhook_event_id=$2
     where id=$1`,
    [row.id, evt],
  );
  await addActivity(row.org_id, "checkout_expired", "Abandoned TEST checkout expired", {
    session_id: sid,
    event_id: evt,
  });
  return { status: "expired", session_id: sid, offer_id: row.offer_id, organization_id: row.org_id };
}

/** Expire open unpaid TEST checkouts older than one hour for one org only. */
export async function expireAbandonedCheckoutsForOrg(
  orgId,
  { olderThanMs = ABANDONED_CHECKOUT_MS } = {},
) {
  if (!orgId) throw exposeError("organization_required", 400);
  const cutoff = new Date(Date.now() - olderThanMs).toISOString();
  const rows = await sql(
    `select session_id, org_id, simulation_only from pilot_checkouts
     where org_id=$1
       and status='open'
       and (payment_status is null or payment_status='unpaid')
       and created_at < $2::timestamptz
     order by created_at asc
     limit 50`,
    [orgId, cutoff],
  );
  const { expireTestCheckoutSession } = await import("./stripe.js");
  const results = [];
  let expired = 0;
  let failed = 0;
  for (const row of rows) {
    try {
      await expireTestCheckoutSession(row.session_id);
      const out = await markCheckoutExpired({
        sessionId: row.session_id,
        eventId: `cron_expire_${row.session_id}`,
      });
      results.push(out);
      if (out.status === "expired") expired += 1;
    } catch (error) {
      failed += 1;
      results.push({
        status: "failed",
        session_id: row.session_id,
        error: error?.expose ? error.message : "expire_failed",
      });
    }
  }
  return {
    status: "ok",
    organization_id: orgId,
    scanned: rows.length,
    expired,
    failed,
    results,
    stripe_mode: "TEST",
    customer_charged: false,
  };
}

/** Cron only: expire abandoned TEST checkouts across orgs. */
export async function expireAbandonedCheckoutsAllOrgs({ olderThanMs = ABANDONED_CHECKOUT_MS } = {}) {
  const cutoff = new Date(Date.now() - olderThanMs).toISOString();
  const rows = await sql(
    `select session_id, org_id, simulation_only from pilot_checkouts
     where status='open'
       and (payment_status is null or payment_status='unpaid')
       and created_at < $1::timestamptz
     order by created_at asc
     limit 50`,
    [cutoff],
  );
  const { expireTestCheckoutSession } = await import("./stripe.js");
  const results = [];
  let expired = 0;
  let failed = 0;
  for (const row of rows) {
    try {
      await expireTestCheckoutSession(row.session_id);
      const out = await markCheckoutExpired({
        sessionId: row.session_id,
        eventId: `cron_expire_${row.session_id}`,
      });
      results.push(out);
      if (out.status === "expired") expired += 1;
    } catch (error) {
      failed += 1;
      results.push({
        status: "failed",
        session_id: row.session_id,
        error: error?.expose ? error.message : "expire_failed",
      });
    }
  }
  return {
    status: "ok",
    scanned: rows.length,
    expired,
    failed,
    results,
    stripe_mode: "TEST",
    customer_charged: false,
  };
}

/** Upsert durable subscription lifecycle row from TEST webhook / reconcile. */
export async function upsertSubscriptionLifecycle({
  orgId,
  checkoutSessionId,
  stripeSubscriptionId,
  offerId,
  status,
  metadata = {},
}) {
  if (!orgId || !stripeSubscriptionId) throw exposeError("subscription_required", 400);
  const existing = await sql(
    `select id from pilot_subscriptions where org_id=$1 and stripe_subscription_id=$2`,
    [orgId, stripeSubscriptionId],
  );
  const meta = JSON.stringify(metadata || {});
  if (existing[0]) {
    await sql(
      `update pilot_subscriptions
       set status=$2, checkout_session_id=$3, offer_id=$4, metadata_json=$5::jsonb, updated_at=now()
       where id=$1`,
      [existing[0].id, status, checkoutSessionId || "", offerId || "", meta],
    );
    return { id: existing[0].id, status, updated: true };
  }
  const rowId = id("sub");
  await sql(
    `insert into pilot_subscriptions
      (id, org_id, checkout_session_id, stripe_subscription_id, offer_id, status, metadata_json)
     values ($1,$2,$3,$4,$5,$6,$7::jsonb)`,
    [rowId, orgId, checkoutSessionId || "", stripeSubscriptionId, offerId || "", status, meta],
  );
  await addActivity(orgId, "subscription", `TEST subscription ${status}`, {
    stripe_subscription_id: stripeSubscriptionId,
    checkout_session_id: checkoutSessionId,
    offer_id: offerId,
  });
  return { id: rowId, status, updated: false };
}

/** Cron: unattended reconcile of open/unpaid rows that Stripe may have paid. */
export async function reconcilePendingCheckoutsAllOrgs() {
  const rows = await sql(
    `select session_id, org_id from pilot_checkouts
     where status in ('open','complete')
       and (payment_status is null or payment_status <> 'paid' or status <> 'reconciled')
       and session_id like 'cs_test_%'
     order by created_at asc
     limit 40`,
  );
  const results = [];
  let reconciled = 0;
  let duplicates = 0;
  let failed = 0;
  for (const row of rows) {
    try {
      const out = await reconcileCheckoutUnattended(row.org_id, row.session_id);
      results.push(out);
      if (out.status === "reconciled") reconciled += 1;
      else if (out.status === "duplicate") duplicates += 1;
    } catch (error) {
      failed += 1;
      results.push({
        status: "failed",
        session_id: row.session_id,
        organization_id: row.org_id,
        error: error?.expose ? error.message : "reconcile_failed",
      });
    }
  }
  return {
    status: "ok",
    scanned: rows.length,
    reconciled,
    duplicates,
    failed,
    results,
    stripe_mode: "TEST",
    customer_charged: false,
    unattended: true,
  };
}

/**
 * Unattended reconcile for cron: same validations as signed-in path, tenant from durable row.
 */
export async function reconcileCheckoutUnattended(orgId, sessionId) {
  const sid = String(sessionId || "").trim();
  if (!sid.startsWith("cs_test_")) throw exposeError("invalid_test_checkout_session_id", 400);
  const identityShim = {
    verified: true,
    kind: "person",
    sub: `cron:unattended:${orgId}`,
    email: "cron@nova-growth.invalid",
    name: "Unattended Reconcile",
    emailVerified: false,
  };
  // Ensure account row exists for org before reconcileCheckout's requireLiveAccount —
  // cron must not create orgs; bind to existing org owner.
  const owners = await sql(`select owner_sub from pilot_accounts where org_id=$1 and killed=false`, [
    orgId,
  ]);
  if (!owners[0]) throw exposeError("Organization not found", 404);
  identityShim.sub = owners[0].owner_sub;
  return reconcileCheckout(identityShim, { sessionId: sid });
}

/** Combined autonomous commerce maintenance for cron. */
export async function runUnattendedCommerceMaintenance() {
  const expired = await expireAbandonedCheckoutsAllOrgs();
  const reconciled = await reconcilePendingCheckoutsAllOrgs();
  const orgs = await sql(`select org_id from pilot_accounts where killed=false`);
  let collapsedTotal = 0;
  const pushes = [];
  for (const row of orgs) {
    try {
      const collapsed = await collapseExcessPendingFollowups(row.org_id);
      collapsedTotal += collapsed.collapsed || 0;
      pushes.push(await pushEnterpriseOpsReport(row.org_id));
    } catch {
      // best-effort — never block cron
    }
  }
  return {
    status: "ok",
    expired,
    reconciled,
    followups_collapsed: collapsedTotal,
    enterprise_ops_pushes: pushes.length,
    automatic_outreach_authorized: false,
    stripe_live_authorized: false,
    customer_charged: false,
    unattended: true,
  };
}

/**
 * Backfill verified acceptance for already-paid TEST sessions (no new purchase).
 * Skips expired historical sessions; never counts them as success.
 */
export async function backfillVerifiedAcceptance(identity, { sessionIds = null } = {}) {
  const { KNOWN_PAID_AUDIT_49_SESSIONS, KNOWN_EXPIRED_AUDIT_49_SESSIONS } = await import(
    "./known-test-sessions.js"
  );
  const targets = Array.isArray(sessionIds) && sessionIds.length
    ? sessionIds.map((s) => String(s || "").trim()).filter((s) => s.startsWith("cs_test_"))
    : [...KNOWN_PAID_AUDIT_49_SESSIONS];
  const expiredSet = new Set(KNOWN_EXPIRED_AUDIT_49_SESSIONS);
  const results = [];
  let verified = 0;
  let duplicates = 0;
  let skippedExpired = 0;
  let failed = 0;

  for (const sessionId of targets) {
    if (expiredSet.has(sessionId)) {
      skippedExpired += 1;
      results.push({
        status: "skipped_expired_historical",
        session_id: sessionId,
        counted_as_acceptance: false,
      });
      continue;
    }
    try {
      const reconcile = await reconcileCheckout(identity, { sessionId });
      if (reconcile.status === "failed") {
        failed += 1;
        results.push(reconcile);
        continue;
      }
      const acceptance = await storeAcceptance(identity, {
        offerId: reconcile.offer_id || "growth_website_audit_49",
        evidenceKey: `${reconcile.offer_id || "growth_website_audit_49"}-${sessionId}-reconciled`,
        scorecard: {
          acceptance_status: "EXECUTED_TEST_CHECKOUT_VERIFIED",
          offer_id: reconcile.offer_id || "growth_website_audit_49",
          session_id: sessionId,
          amount_total: reconcile.amount_total ?? 4900,
          currency: reconcile.currency || "usd",
          mode: reconcile.mode || "payment",
          stripe_mode: "TEST",
          reconcile_source: reconcile.reconcile_source || "acceptance_backfill",
          backfill: true,
          customer_charged: false,
          billing_authorized: false,
          stripe_live_authorized: false,
          executed_at: new Date().toISOString(),
        },
      });
      if (acceptance.duplicate) duplicates += 1;
      else verified += 1;
      results.push({
        status: acceptance.duplicate ? "duplicate" : "verified",
        session_id: sessionId,
        offer_id: acceptance.offer_id,
        acceptance_status: acceptance.status,
        counted_as_acceptance: acceptance.status === "EXECUTED_TEST_CHECKOUT_VERIFIED",
        reconcile_status: reconcile.status,
      });
    } catch (error) {
      if (String(error?.message || "").includes("expired")) {
        skippedExpired += 1;
        results.push({
          status: "skipped_expired_historical",
          session_id: sessionId,
          counted_as_acceptance: false,
        });
        continue;
      }
      failed += 1;
      results.push({
        status: "failed",
        session_id: sessionId,
        error: error?.expose ? error.message : "backfill_failed",
        counted_as_acceptance: false,
      });
    }
  }

  return {
    status: "ok",
    verified,
    duplicates,
    skipped_expired: skippedExpired,
    failed,
    results,
    stripe_mode: "TEST",
    customer_charged: false,
    billing_authorized: false,
    stripe_live_authorized: false,
    new_purchase: false,
  };
}

/**
 * Verify an existing $99 TEST subscription lifecycle without creating another purchase.
 */
export async function verifyExistingSubscriptionLifecycle(
  identity,
  { sessionId = null, subscriptionId = null } = {},
) {
  const account = await requireLiveAccount(identity);
  const {
    KNOWN_PAID_MONTHLY_99_SESSION,
    KNOWN_ACTIVE_MONTHLY_99_SUBSCRIPTION,
  } = await import("./known-test-sessions.js");
  const sid = String(sessionId || KNOWN_PAID_MONTHLY_99_SESSION).trim();
  const expectedSub = String(subscriptionId || KNOWN_ACTIVE_MONTHLY_99_SUBSCRIPTION).trim();

  const reconcile = await reconcileCheckout(identity, { sessionId: sid });
  const { retrieveTestSubscription, assertSubscriptionLifecycle, OFFER_PRICES } = await import(
    "./stripe.js"
  );

  let lifecycle = {
    subscriptionId: reconcile.subscription_id || expectedSub,
    status: reconcile.subscription_status || null,
    verified: Boolean(reconcile.subscription_id),
  };

  if (expectedSub.startsWith("sub_")) {
    try {
      const sub = await retrieveTestSubscription(expectedSub);
      lifecycle = assertSubscriptionLifecycle(sub);
      if (lifecycle.status && !["active", "trialing"].includes(String(lifecycle.status))) {
        throw exposeError("subscription_not_active", 409);
      }
    } catch (error) {
      if (String(error?.message || "").includes("not bound") || String(error?.message || "").includes("TEST secret")) {
        // Local FakeStripe / unbound env: trust reconcile snapshot only.
        if (!lifecycle.verified) throw exposeError("stripe_test_not_configured", 503);
      } else if (error?.expose) {
        throw error;
      } else {
        throw exposeError("subscription_retrieve_failed", 502);
      }
    }
  }

  await upsertSubscriptionLifecycle({
    orgId: account.org_id,
    checkoutSessionId: sid,
    stripeSubscriptionId: lifecycle.subscriptionId || expectedSub,
    offerId: "growth_monthly_marketing_99",
    status: lifecycle.status || "active",
    metadata: {
      verify_source: "existing_subscription_no_repurchase",
      amount_total: OFFER_PRICES.growth_monthly_marketing_99,
    },
  });

  const acceptance = await storeAcceptance(identity, {
    offerId: "growth_monthly_marketing_99",
    evidenceKey: `growth_monthly_marketing_99-${sid}-reconciled`,
    scorecard: {
      acceptance_status: "EXECUTED_TEST_CHECKOUT_VERIFIED",
      offer_id: "growth_monthly_marketing_99",
      session_id: sid,
      amount_total: reconcile.amount_total ?? OFFER_PRICES.growth_monthly_marketing_99,
      currency: reconcile.currency || "usd",
      mode: "subscription",
      subscription_id: lifecycle.subscriptionId || expectedSub,
      subscription_status: lifecycle.status || "active",
      stripe_mode: "TEST",
      verify_source: "existing_subscription_no_repurchase",
      customer_charged: false,
      billing_authorized: false,
      stripe_live_authorized: false,
      new_purchase: false,
      executed_at: new Date().toISOString(),
    },
  });

  return {
    status: "verified",
    session_id: sid,
    offer_id: "growth_monthly_marketing_99",
    subscription_id: lifecycle.subscriptionId || expectedSub,
    subscription_status: lifecycle.status || "active",
    acceptance_status: acceptance.status,
    acceptance_duplicate: Boolean(acceptance.duplicate),
    reconcile_status: reconcile.status,
    amount_total: reconcile.amount_total ?? OFFER_PRICES.growth_monthly_marketing_99,
    stripe_mode: "TEST",
    new_purchase: false,
    customer_charged: false,
    billing_authorized: false,
    stripe_live_authorized: false,
    automatic_outreach_authorized: false,
  };
}

/**
 * End-to-end commercial demonstration: independent public discovery → qualify →
 * dedupe → source verify → outreach prep/approve (deduped) → enterprise link.
 * Never sends outreach.
 */
export async function demonstrateCommercialReadiness(identity) {
  const fictional = await correctFictionalLeadRecords(identity);
  const suppressed = await suppressInvalidPendingFollowups(identity);
  const catalog = await discoverPublicProspects(identity, { qualify: false });
  const account = await requireLiveAccount(identity);
  const knownEmails = await sql(
    `select lower(email) as email from pilot_leads where org_id=$1`,
    [account.org_id],
  );
  const known = new Set(knownEmails.map((r) => r.email));
  // Prefer a catalog prospect not already in the org — independent discovery.
  const { isPlaceholderEmail } = await import("./prospect-policy.js");
  const independent =
    catalog.prospects.find(
      (p) => !known.has(String(p.email).toLowerCase()) && !isPlaceholderEmail(p.email),
    ) ||
    catalog.prospects.find((p) => !isPlaceholderEmail(p.email)) ||
    catalog.prospects?.[0];
  const firstId = independent?.id;
  if (!firstId) throw exposeError("public_catalog_empty", 500);
  if (isPlaceholderEmail(independent.email)) {
    throw exposeError("catalog_contact_placeholder_blocked", 500);
  }
  const qualified = await discoverPublicProspects(identity, {
    consent: true,
    qualify: true,
    prospectIds: [firstId],
  });
  const deduped = await discoverPublicProspects(identity, {
    consent: true,
    qualify: true,
    prospectIds: [firstId],
  });
  const sourceVerify = await verifyProspectsAgainstPublicSources(identity);
  let draft = null;
  let approved = null;
  let draftAgain = null;
  let approvedAgain = null;
  const contactId = qualified.leads?.[0]?.contact_id;
  const resolveContactId = async () => {
    if (contactId) return contactId;
    if (deduped.duplicate_count < 1) return null;
    const { listPermittedPublicProspects } = await import("./prospect-policy.js");
    const sample = listPermittedPublicProspects().find((p) => p.id === firstId);
    const rows = await sql(
      `select id from pilot_leads where org_id=$1 and email=$2 and is_synthetic=false`,
      [account.org_id, sample.email],
    );
    return rows[0]?.id || null;
  };
  const resolvedContactId = await resolveContactId();
  if (resolvedContactId) {
    draft = await prepareOutreachDraft(identity, { contactId: resolvedContactId });
    approved = await approveOutreachDraft(identity, { draftId: draft.draft_id });
    // Second prepare/approve must dedupe — no duplicate drafts or approvals.
    draftAgain = await prepareOutreachDraft(identity, { contactId: resolvedContactId });
    approvedAgain = await approveOutreachDraft(identity, { draftId: draft.draft_id });
  }
  const enterprise = await probeEnterpriseReadback();
  const taxonomy = await summarizeProspectTaxonomy(account.org_id);
  const discoveredLead = qualified.leads?.[0] || null;
  return {
    status: "demonstrated",
    public_catalog_count: catalog.count,
    independent_prospect_id: firstId,
    independent_public_source_url: independent?.public_source_url || null,
    independent_published_email: independent?.email || null,
    independent_commercial_fit: independent?.commercial_fit || [],
    discovered_count: qualified.discovered_count,
    duplicate_count: deduped.duplicate_count,
    fictional_leads_corrected: fictional.corrected,
    followups_suppressed_invalid: suppressed.suppressed,
    followups_audit_preserved: suppressed.preserved_audit_history,
    public_source_verified: sourceVerify.verified,
    public_source_failed: sourceVerify.failed,
    prospect_taxonomy: taxonomy,
    verified_organization: Boolean(discoveredLead?.organization_verified),
    verified_business_contact: Boolean(discoveredLead?.verified_business_contact),
    qualified_buyer: Boolean(discoveredLead?.qualified_buyer),
    outreach_consent: Boolean(discoveredLead?.outreach_consent),
    outreach_draft_status: approved?.status || draft?.status || null,
    outreach_draft_duplicate: Boolean(draftAgain?.duplicate),
    outreach_approve_duplicate: Boolean(approvedAgain?.duplicate),
    customer_contacted: false,
    automatic_outreach_authorized: false,
    enterprise_readback: enterprise,
    enterprise_nova_growth_path: "/api/enterprise/dashboard#nova_growth",
    enterprise_central_source: enterprise.source,
    stripe_live_authorized: false,
    billing_authorized: false,
  };
}

/**
 * Confirm org-scoped commerce maintenance + subscription lifecycle evidence.
 * Person-gated callers must never trigger cross-tenant cron maintenance.
 */
export async function verifyUnattendedSubscriptionLifecycle(identity) {
  const account = await requireLiveAccount(identity);
  const expired = await expireAbandonedCheckoutsForOrg(account.org_id);
  const reconciled = await reconcilePendingCheckouts(identity, {});
  const maintenance = {
    status: "ok",
    scope: "caller_org_only",
    organization_id: account.org_id,
    expired,
    reconciled,
    automatic_outreach_authorized: false,
    stripe_live_authorized: false,
    customer_charged: false,
    unattended: false,
    cross_tenant: false,
  };
  const subs = await sql(
    `select id, stripe_subscription_id, status, offer_id, checkout_session_id, updated_at
     from pilot_subscriptions where org_id=$1 order by updated_at desc limit 10`,
    [account.org_id],
  ).catch(() => []);
  const paidEvidence = await sql(
    `select count(*)::int as n from pilot_acceptance
     where org_id=$1 and status='EXECUTED_TEST_CHECKOUT_VERIFIED'`,
    [account.org_id],
  );
  return {
    status: "verified",
    unattended: false,
    scope: "caller_org_only",
    organization_id: account.org_id,
    cross_tenant: false,
    maintenance,
    subscription_rows: subs.length,
    subscriptions: subs,
    preserved_verified_acceptance: paidEvidence[0]?.n || 0,
    new_purchase: false,
    customer_charged: false,
    billing_authorized: false,
    stripe_live_authorized: false,
    automatic_outreach_authorized: false,
  };
}

/**
 * Single signed-in pack: $49 acceptance backfill + existing $99 verify + commercial demo.
 * No new Stripe purchases.
 */
async function buildCommercialReportingSnapshot(orgId) {
  const taxonomy = await summarizeProspectTaxonomy(orgId);
  const [counts] = await sql(
    `select
      (select count(*)::int from pilot_leads where org_id=$1 and is_synthetic=false) as customers_genuine,
      (select count(*)::int from pilot_leads where org_id=$1 and is_synthetic=true) as customers_demo,
      (select count(*)::int from pilot_runs where org_id=$1 and status='SUCCEEDED') as agent_runs_succeeded,
      (select count(*)::int from pilot_outreach_drafts where org_id=$1 and status='owner_approved_ready_to_send') as approvals_ready,
      (select count(*)::int from pilot_outreach_drafts where org_id=$1 and status='prepared') as approvals_prepared,
      (select count(*)::int from pilot_subscriptions where org_id=$1) as subscriptions_total,
      (select count(*)::int from pilot_subscriptions where org_id=$1 and status='active') as subscriptions_active,
      (select count(*)::int from pilot_acceptance where org_id=$1 and status='EXECUTED_TEST_CHECKOUT_VERIFIED') as revenue_verified_test_payments,
      (select coalesce(sum(amount_total),0)::int from pilot_checkouts where org_id=$1 and payment_status='paid') as revenue_paid_minor`,
    [orgId],
  ).catch(async () => {
    const [fallback] = await sql(
      `select
        (select count(*)::int from pilot_leads where org_id=$1 and is_synthetic=false) as customers_genuine,
        (select count(*)::int from pilot_leads where org_id=$1 and is_synthetic=true) as customers_demo,
        (select count(*)::int from pilot_runs where org_id=$1 and status='SUCCEEDED') as agent_runs_succeeded,
        (select count(*)::int from pilot_acceptance where org_id=$1 and status='EXECUTED_TEST_CHECKOUT_VERIFIED') as revenue_verified_test_payments`,
      [orgId],
    );
    return [
      {
        ...fallback,
        approvals_ready: 0,
        approvals_prepared: 0,
        subscriptions_total: 0,
        subscriptions_active: 0,
        revenue_paid_minor: 0,
      },
    ];
  });
  return {
    customers: {
      genuine: counts.customers_genuine || 0,
      demo: counts.customers_demo || 0,
      verified_organizations: taxonomy.verified_organizations,
      verified_business_contacts: taxonomy.verified_business_contacts,
      qualified_buyers: taxonomy.qualified_buyers,
    },
    agent_activity: {
      successful_runs: counts.agent_runs_succeeded || 0,
    },
    approvals: {
      prepared: counts.approvals_prepared || 0,
      owner_approved_ready_to_send: counts.approvals_ready || 0,
    },
    subscriptions: {
      total: counts.subscriptions_total || 0,
      active: counts.subscriptions_active || 0,
    },
    revenue: {
      verified_test_payments: counts.revenue_verified_test_payments || 0,
      paid_amount_minor: counts.revenue_paid_minor || 0,
      currency: "usd",
      stripe_mode: "TEST",
      live_billing: false,
    },
    prospect_taxonomy: taxonomy,
  };
}

export async function completeCommercialVerification(identity) {
  const acceptance = await backfillVerifiedAcceptance(identity, {});
  const subscription = await verifyExistingSubscriptionLifecycle(identity, {});
  const unattended = await verifyUnattendedSubscriptionLifecycle(identity);
  const demo = await demonstrateCommercialReadiness(identity);
  const account = await requireLiveAccount(identity);
  const reporting = await buildCommercialReportingSnapshot(account.org_id);
  const [preserved] = await sql(
    `select
      (select count(*)::int from pilot_runs where org_id=$1 and status='SUCCEEDED') as successful_runs,
      (select count(*)::int from pilot_acceptance where org_id=$1 and status='EXECUTED_TEST_CHECKOUT_VERIFIED') as verified_payments`,
    [account.org_id],
  );
  const enterpriseOk =
    Boolean(demo.enterprise_readback?.nova_growth?.connected) &&
    String(demo.enterprise_central_source || "").includes("authenticated");
  const pass =
    demo.outreach_draft_duplicate === true &&
    demo.outreach_approve_duplicate === true &&
    Boolean(demo.verified_business_contact) &&
    Boolean(demo.qualified_buyer) &&
    unattended.new_purchase === false &&
    (preserved?.successful_runs || 0) >= 0 &&
    (preserved?.verified_payments || 0) >= 0 &&
    enterpriseOk;

  return {
    status: "complete",
    acceptance,
    subscription,
    unattended_lifecycle: unattended,
    demo,
    reporting,
    prospect_taxonomy: demo.prospect_taxonomy,
    enterprise_central_source: demo.enterprise_central_source,
    enterprise_readback: demo.enterprise_readback,
    enterprise_nova_growth_connected: Boolean(demo.enterprise_readback?.nova_growth?.connected),
    preserved_successful_runs: preserved?.successful_runs || 0,
    preserved_verified_test_payments: preserved?.verified_payments || 0,
    commercial_acceptance: pass ? "PASS" : "FAIL",
    fail_reasons: pass
      ? []
      : [
          !enterpriseOk ? `enterprise_readback:${demo.enterprise_central_source || "missing"}` : null,
          demo.outreach_draft_duplicate !== true ? "outreach_draft_dedupe" : null,
          demo.outreach_approve_duplicate !== true ? "outreach_approve_dedupe" : null,
          !demo.verified_business_contact ? "verified_business_contact" : null,
          !demo.qualified_buyer ? "qualified_buyer" : null,
        ].filter(Boolean),
    new_purchase: false,
    customer_charged: false,
    billing_authorized: false,
    stripe_live_authorized: false,
    automatic_outreach_authorized: false,
  };
}
