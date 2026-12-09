import crypto from "node:crypto";
import { sql } from "./db.js";
import { DEPLOY_BUILT_AT, DEPLOY_SHA, DEPLOY_SHA_SHORT } from "./deploy-meta.js";
import { exposeError } from "./errors.js";
import { requireBoundedString, sealScorecard } from "./fields.js";
import { createTestCheckoutSession, isKnownOffer } from "./stripe.js";

const TWO_HOURS_MS = 2 * 60 * 60 * 1000;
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
  const rows = await sql(`select count(*)::int as n from ${table} where org_id=$1`, [orgId]);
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

export async function ensureAccount(identity) {
  const ownerSub = identity.sub;
  const existing = await sql(`select * from pilot_accounts where owner_sub = $1`, [ownerSub]);
  if (existing[0]) return existing[0];
  const org = orgIdFor(ownerSub);
  const rows = await sql(
    `insert into pilot_accounts (owner_sub, org_id, business_name)
     values ($1,$2,$3)
     on conflict (owner_sub) do update set business_name = excluded.business_name
     returning *`,
    [ownerSub, org, "Supervised Growth Pilot"],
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
      (select count(*)::int from pilot_acceptance where org_id=$1 and offer_id='growth_website_audit_49') as audit_49,
      (select count(*)::int from pilot_acceptance where org_id=$1 and offer_id='growth_monthly_marketing_99') as monthly_99
    `,
    [org],
  );
  const leads = await sql(
    `select id, name, email, company, lead_state, source, is_synthetic, do_not_contact, created_at
     from pilot_leads where org_id=$1 order by created_at desc limit 100`,
    [org],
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
  const storage = process.env.DATABASE_URL?.trim()
    ? "postgres"
    : "pglite_local_sample";
  const [leadKinds] = await sql(
    `select
      (select count(*)::int from pilot_leads where org_id=$1 and is_synthetic=true) as demo_leads,
      (select count(*)::int from pilot_leads where org_id=$1 and is_synthetic=false) as genuine_leads,
      (select count(*)::int from pilot_followups where org_id=$1 and status='scheduled') as followups_queued,
      (select count(*)::int from pilot_followups where org_id=$1 and status='sent') as followups_sent
    `,
    [org],
  );
  const enterprise = await probeEnterpriseReadback();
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
      demo_leads: leadKinds?.demo_leads || 0,
      genuine_leads: leadKinds?.genuine_leads || 0,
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
    activity,
    enterprise_readback: enterprise,
    live_outreach_authorized: false,
    automatic_outreach_authorized: false,
    stripe_live_authorized: false,
    billing_authorized: false,
    customer_contact_authorized: false,
  };
}

async function probeEnterpriseReadback() {
  const { listCommercialProducts } = await import("./commercial-products.js");
  const base = (
    process.env.NOVA_ENTERPRISE_API_BASE ||
    process.env.NOVA_GROWTH_ENTERPRISE_API_BASE ||
    ""
  ).trim().replace(/\/$/, "");
  const path = "/api/nova/commercial-products";
  const local = listCommercialProducts({ limit: 5 });
  const result = {
    nci_lane: "growth.customer_pilot",
    commercial_products_path: path,
    workspace_growth_panel: "/nova/workspace#growth-readonly-panel",
    paths_configured: true,
    connected: true,
    source: "in_process_catalog",
    probe_url: base ? `${base}${path}` : path,
    probe_status: 200,
    product_count: local.count,
    sample_product_ids: local.products.map((p) => p.id),
  };
  if (!base) return result;

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 4000);
  try {
    const res = await fetch(`${base}${path}?limit=5`, {
      method: "GET",
      headers: { accept: "application/json" },
      signal: ctrl.signal,
    });
    result.probe_status = res.status;
    if (!res.ok) {
      result.connected = false;
      result.source = "remote_probe_failed";
      result.product_count = null;
      result.sample_product_ids = [];
      result.local_fallback = {
        product_count: local.count,
        sample_product_ids: local.products.map((p) => p.id),
      };
      return result;
    }
    const body = await res.json().catch(() => null);
    const products = Array.isArray(body?.products)
      ? body.products
      : Array.isArray(body)
        ? body
        : [];
    result.connected = true;
    result.source = "remote_probe";
    result.product_count = products.length;
    result.sample_product_ids = products
      .slice(0, 3)
      .map((p) => p.id || p.product_id || p.slug)
      .filter(Boolean);
  } catch {
    result.probe_status = "error";
    result.connected = false;
    result.source = "remote_probe_failed_local_catalog";
    result.product_count = local.count;
    result.sample_product_ids = local.products.map((p) => p.id);
  } finally {
    clearTimeout(timer);
  }
  return result;
}

export async function discoverLead(identity, { name, email, company = "", consent, source = "pilot_discovery", isSynthetic = false }) {
  const account = await requireLiveAccount(identity);
  if (!consent) throw exposeError("Explicit consent required", 400);
  const org = account.org_id;
  const safeName = requireBoundedString(name, "name");
  const normalized = requireBoundedString(email, "email", { lower: true });
  const safeCompany = requireBoundedString(company, "company", { required: false });
  const safeSource = requireBoundedString(source || "pilot_discovery", "source");
  if (normalized && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalized)) {
    throw exposeError("email_invalid", 400);
  }
  const existing = await sql(`select * from pilot_leads where org_id=$1 and email=$2`, [org, normalized]);
  if (existing[0]) {
    if (existing[0].do_not_contact) return { discovered_count: 0, opted_out_count: 1, duplicate_count: 0, leads: [] };
    return { discovered_count: 0, opted_out_count: 0, duplicate_count: 1, leads: [] };
  }
  await assertUnderLimit(org, "pilot_leads", LIMITS.leads);
  const leadId = id("lead");
  // Only explicit demo/synthetic sources (or isSynthetic flag) are fictional.
  const defaultSynthetic = ["demo", "synthetic", "pilot_demo"].includes(safeSource);
  const synthetic = Boolean(isSynthetic) || defaultSynthetic;
  await sql(
    `insert into pilot_leads (id, org_id, name, email, company, lead_state, source, is_synthetic)
     values ($1,$2,$3,$4,$5,'qualified',$6,$7)`,
    [leadId, org, safeName, normalized, safeCompany, safeSource, synthetic],
  );
  await addActivity(org, "lead", `Qualified ${synthetic ? "demo" : "genuine"} lead ${safeName}`, {
    email: normalized,
    source: safeSource,
    is_synthetic: synthetic,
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
        lead_state: "qualified",
        is_synthetic: synthetic,
        prospect_kind: synthetic ? "demo" : "genuine",
      },
    ],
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
  const leads = await sql(
    `select id from pilot_leads where org_id=$1 and do_not_contact=false
     and lead_state in ('new','qualified','followup_queued') order by created_at asc limit 25`,
    [org],
  );
  if (leads.length > 0) {
    await assertUnderLimit(org, "pilot_followups", LIMITS.followups, leads.length);
  }
  let followups = 0;
  for (const lead of leads) {
    await sql(
      `insert into pilot_followups (id, org_id, contact_id, due_at, status, reason)
       values ($1,$2,$3, now() + interval '24 hours', 'scheduled', $4)`,
      [id("fu"), org, lead.id, `queued_not_sent:${windowKind}_follow_up`],
    );
    // Never mark as customer-contacted: outreach stays hard-off.
    await sql(
      `update pilot_leads set lead_state='followup_queued'
       where id=$1 and lead_state in ('new','qualified')`,
      [lead.id],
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
        followups_sent: 0,
        customer_contacted: false,
        live_send_authorized: false,
        automatic_outreach_authorized: false,
        scheduled,
        autonomous: Boolean(scheduled),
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
    customer_contacted: false,
  });
  return {
    status: "SUCCEEDED",
    run_id: runId,
    window_kind: windowKind,
    window_seconds: TWO_HOURS_MS / 1000,
    leads_considered: leads.length,
    followups_queued: followups,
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
    `select org_id from pilot_accounts where killed=false order by created_at asc limit 500`,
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
  await sql(`update pilot_leads set lead_state='booked' where id=$1`, [contactId]);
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
  const fuId = id("fu");
  const dueAt = new Date(Date.now() + days * 24 * 60 * 60 * 1000).toISOString();
  await sql(
    `insert into pilot_followups (id, org_id, contact_id, due_at, status, reason)
     values ($1,$2,$3,$4,'scheduled','queued_not_sent:post_feedback_retention')`,
    [fuId, account.org_id, contactId, dueAt],
  );
  await addActivity(account.org_id, "feedback", `Satisfaction ${n}/5 · retention queued (not sent)`, {
    contact_id: contactId,
    repeat_intent: Boolean(repeatIntent),
    delivery: "queued_not_sent",
  });
  return {
    feedback_id: fbId,
    retention_follow_up_id: fuId,
    satisfaction_score: n,
    delivery: "queued_not_sent",
    customer_contacted: false,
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
  const verifiedCheckout = ["complete", "paid"].includes(String(checkout[0].status))
    || ["paid", "no_payment_required"].includes(String(checkout[0].payment_status));
  const status = verifiedCheckout
    ? "EXECUTED_TEST_CHECKOUT_VERIFIED"
    : "EXECUTED_TEST_CHECKOUT_RECORDED";
  const rowId = id("acc");
  const { sealed, encoded } = sealScorecard(scorecard, {
    offer_id: offerId,
    session_id: sessionId,
    stripe_mode: "TEST",
    simulation_only: Boolean(checkout[0].simulation_only),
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
    verified_checkout: verifiedCheckout,
  });
  return {
    id: rowId,
    offer_id: offerId,
    evidence_key: key,
    duplicate: false,
    status,
    stripe_mode: "TEST",
    verified_checkout: verifiedCheckout,
  };
}

export async function createCheckout(identity, { offerId, successUrl, cancelUrl }) {
  const account = await requireLiveAccount(identity);
  if (!isKnownOffer(offerId)) throw exposeError("Unknown offer", 400);
  await assertUnderLimit(account.org_id, "pilot_checkouts", LIMITS.checkouts);
  const requestId = id("req");
  const session = await createTestCheckoutSession({
    offerId,
    orgId: account.org_id,
    requestId,
    successUrl,
    cancelUrl,
  });
  const simulationOnly = Boolean(session.simulation_only);
  await sql(
    `insert into pilot_checkouts
      (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, metadata_json)
     values ($1,$2,$3,$4,'open','unpaid',$5,$6,$7::jsonb)`,
    [
      id("co"),
      account.org_id,
      offerId,
      session.id,
      session.amount_total,
      simulationOnly,
      JSON.stringify(session.metadata || {}),
    ],
  );
  await addActivity(account.org_id, "checkout", `TEST checkout ${offerId}`, {
    session_id: session.id,
    amount_total: session.amount_total,
    simulation_only: simulationOnly,
    stripe_api_called: Boolean(session.stripe_api_called),
  });
  return {
    offer_id: offerId,
    session_id: session.id,
    checkout_url: session.url,
    amount_total: session.amount_total,
    stripe_mode: "TEST",
    livemode: false,
    simulation_only: simulationOnly,
    stripe_api_called: Boolean(session.stripe_api_called),
    billing_authorized: false,
    stripe_live_authorized: false,
    customer_charged: false,
  };
}

export async function applyWebhook(orgHint, { sessionId, eventId, status, paymentStatus }) {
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

/**
 * Signed-in reconcile: retrieve Stripe TEST session and durably mark checkout paid.
 * Prevents duplicate fulfillment when already reconciled for the same Stripe event/session.
 */
export async function reconcileCheckout(identity, { sessionId }) {
  const account = await requireLiveAccount(identity);
  const sid = String(sessionId || "").trim();
  if (!sid.startsWith("cs_test_")) throw exposeError("invalid_test_checkout_session_id", 400);

  let rows = await sql(
    `select * from pilot_checkouts where org_id=$1 and session_id=$2`,
    [account.org_id, sid],
  );
  let row = rows[0];

  // If the durable row is missing (webhook never landed / prior host gate),
  // import from Stripe TEST when metadata tenant matches this signed-in org.
  if (!row) {
    const { retrieveTestCheckoutSession, assertReconcileSession, OFFER_PRICES, isKnownOffer } =
      await import("./stripe.js");
    let session;
    try {
      session = await retrieveTestCheckoutSession(sid, { expandSubscription: true });
    } catch (error) {
      if (String(error?.message || "").includes("not bound")) {
        throw exposeError("stripe_test_not_configured", 503);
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
    });
    await assertUnderLimit(account.org_id, "pilot_checkouts", LIMITS.checkouts);
    const newId = id("co");
    await sql(
      `insert into pilot_checkouts
        (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, metadata_json)
       values ($1,$2,$3,$4,'open','unpaid',$5,false,$6::jsonb)`,
      [newId, account.org_id, offerId, sid, expectedAmount, JSON.stringify(meta)],
    );
    rows = await sql(`select * from pilot_checkouts where id=$1`, [newId]);
    row = rows[0];
  }

  const alreadyPaid =
    row.payment_status === "paid" &&
    (row.status === "complete" || row.status === "reconciled");
  if (alreadyPaid) {
    return {
      status: "duplicate",
      session_id: sid,
      offer_id: row.offer_id,
      organization_id: account.org_id,
      payment_status: row.payment_status,
      checkout_status: row.status,
      stripe_mode: "TEST",
      verified: true,
      customer_charged: false,
      billing_authorized: false,
      stripe_live_authorized: false,
    };
  }

  const { retrieveTestCheckoutSession, assertReconcileSession, OFFER_PRICES } = await import(
    "./stripe.js"
  );
  let session;
  try {
    session = await retrieveTestCheckoutSession(sid, {
      expandSubscription: row.offer_id === "growth_monthly_marketing_99",
    });
  } catch (error) {
    if (String(error?.message || "").includes("not bound")) {
      throw exposeError("stripe_test_not_configured", 503);
    }
    throw exposeError("stripe_retrieve_failed", 502);
  }

  const verified = assertReconcileSession(session, {
    offerId: row.offer_id,
    orgId: account.org_id,
    expectedAmount: row.amount_total ?? OFFER_PRICES[row.offer_id],
  });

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
  const nextMeta = {
    ...meta,
    reconciled_at: new Date().toISOString(),
    reconcile_source: "signed_in_stripe_retrieve",
    subscription_id: verified.subscriptionId,
    subscription_status: verified.subscriptionStatus,
  };

  await sql(
    `update pilot_checkouts
     set status=$2, payment_status=$3, webhook_event_id=$4, metadata_json=$5::jsonb
     where id=$1`,
    [row.id, "reconciled", verified.paymentStatus, eventId, JSON.stringify(nextMeta)],
  );
  await addActivity(account.org_id, "reconcile", "TEST checkout reconciled from Stripe", {
    session_id: sid,
    offer_id: row.offer_id,
    amount_total: verified.amountTotal,
    subscription_id: verified.subscriptionId,
    subscription_status: verified.subscriptionStatus,
  });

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
    stripe_mode: "TEST",
    livemode: false,
    verified: true,
    customer_charged: false,
    billing_authorized: false,
    stripe_live_authorized: false,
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
