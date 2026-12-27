import test from "node:test";
import assert from "node:assert/strict";
import { resolveCheckoutReturnUrl, APPROVED_CHECKOUT_ORIGINS } from "../lib/checkout-urls.js";
import { toClientError, exposeError } from "../lib/errors.js";
import { requireBoundedString, FIELD_LIMITS } from "../lib/fields.js";
import { discoverLead, tickDueSchedulesAllOrgs } from "../lib/pilot-store.js";
import { sql } from "../lib/db.js";

function identity(userId) {
  return {
    kind: "person",
    sub: userId,
    email: `${userId}@example.invalid`,
    verified: true,
  };
}

test("checkout return URLs allow only approved origins", () => {
  const ok = resolveCheckoutReturnUrl(
    `${APPROVED_CHECKOUT_ORIGINS[0]}/?checkout=success`,
    "checkout=success",
  );
  assert.match(ok, /^https:\/\/nova-growth-pilot\.apps\.grok\.bot\//);
  assert.equal(
    resolveCheckoutReturnUrl("", "checkout=cancel"),
    `${APPROVED_CHECKOUT_ORIGINS[0]}/?checkout=cancel&session_id={CHECKOUT_SESSION_ID}`,
  );
  assert.match(ok, /session_id=\{CHECKOUT_SESSION_ID\}/);
  assert.throws(
    () => resolveCheckoutReturnUrl("https://evil.example/phish", "checkout=success"),
    /checkout_return_url_not_allowed/,
  );
  assert.throws(
    () => resolveCheckoutReturnUrl("javascript:alert(1)", "checkout=success"),
    /invalid_checkout_return_url|checkout_return_url_not_allowed/,
  );
});

test("client errors never leak raw database messages", () => {
  const dbErr = new Error('relation "pilot_leads" does not exist');
  assert.deepEqual(toClientError(dbErr), { status: 500, error: "server_error" });
  const exposed = exposeError("name_too_long", 400);
  assert.deepEqual(toClientError(exposed), { status: 400, error: "name_too_long" });
  const fourXxNoExpose = Object.assign(new Error("secret internals"), { status: 400 });
  assert.deepEqual(toClientError(fourXxNoExpose), { status: 400, error: "request_failed" });
});

test("server-side field length limits reject oversized discovery fields", async () => {
  const a = identity(`len_${Date.now()}`);
  await assert.rejects(
    () =>
      discoverLead(a, {
        name: "x".repeat(FIELD_LIMITS.name + 1),
        email: `ok_${Date.now()}@bizco.org`,
        consent: true,
      }),
    /name_too_long/,
  );
  await assert.rejects(
    () =>
      discoverLead(a, {
        name: "Ok",
        email: `${"a".repeat(250)}@bizco.org`,
        consent: true,
      }),
    /email_too_long/,
  );
  await assert.rejects(
    () =>
      discoverLead(a, {
        name: "Ok",
        email: `ok2_${Date.now()}@bizco.org`,
        company: "c".repeat(FIELD_LIMITS.company + 1),
        consent: true,
      }),
    /company_too_long/,
  );
  const ok = await discoverLead(a, {
    name: "Bounded Genuine",
    email: `genuine_len_${Date.now()}@bizco.org`,
    company: "Studio",
    consent: true,
    source: "cloudflare_amicor_leads",
  });
  assert.equal(ok.leads[0].prospect_kind, "genuine");
});

test("bounded string helper rejects empty required fields", () => {
  assert.throws(() => requireBoundedString("  ", "name"), /name_required/);
  assert.equal(requireBoundedString(" Jordan ", "name"), "Jordan");
});

test("session_id validation uses the session_id field name", async () => {
  const prevStripe = process.env.STRIPE_SECRET_KEY;
  const prevNova = process.env.NOVA_GROWTH_STRIPE_SECRET_KEY;
  const prevExec = process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED;
  process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED = "true";
  delete process.env.STRIPE_SECRET_KEY;
  delete process.env.NOVA_GROWTH_STRIPE_SECRET_KEY;
  try {
    const { storeAcceptance, createCheckout, discoverLead } = await import(
      "../lib/pilot-store.js"
    );
    const a = {
      kind: "person",
      sub: `sess_${Date.now()}`,
      email: "sess@example.invalid",
      verified: true,
    };
    await discoverLead(a, {
      name: "Sess",
      email: `sess_${Date.now()}@biz.example`,
      consent: true,
    });
    const checkout = await createCheckout(a, {
      offerId: "growth_website_audit_49",
      successUrl: "https://nova-growth-pilot.apps.grok.bot/?checkout=success",
      cancelUrl: "https://nova-growth-pilot.apps.grok.bot/?checkout=cancel",
    });
    assert.equal(checkout.simulation_only, true);
    assert.equal(checkout.stripe_api_called, false);
    await assert.rejects(
      () =>
        storeAcceptance(a, {
          offerId: "growth_website_audit_49",
          evidenceKey: `ev-${checkout.session_id}`,
          scorecard: {},
        }),
      /session_id_required/,
    );
  } finally {
    if (prevStripe !== undefined) process.env.STRIPE_SECRET_KEY = prevStripe;
    else delete process.env.STRIPE_SECRET_KEY;
    if (prevNova !== undefined) process.env.NOVA_GROWTH_STRIPE_SECRET_KEY = prevNova;
    else delete process.env.NOVA_GROWTH_STRIPE_SECRET_KEY;
    if (prevExec !== undefined) process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED = prevExec;
    else delete process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED;
  }
});

test("scorecard payload is size-capped", async () => {
  const { sealScorecard, FIELD_LIMITS } = await import("../lib/fields.js");
  const huge = { pad: "y".repeat(FIELD_LIMITS.scorecard_json_bytes) };
  assert.throws(() => sealScorecard(huge, { offer_id: "x" }), /scorecard_too_large/);
});

test("multi-tenant cron isolates a failing tenant and continues", async () => {
  const stamp = Date.now();
  const healthy = identity(`cron_ok_${stamp}`);
  const broken = identity(`cron_bad_${stamp}`);
  await discoverLead(healthy, {
    name: "Healthy",
    email: `healthy_${stamp}@biz.example`,
    consent: true,
  });
  await discoverLead(broken, {
    name: "Broken",
    email: `broken_${stamp}@biz.example`,
    consent: true,
  });
  const brokenOrg = (
    await sql(`select org_id from pilot_accounts where owner_sub=$1`, [broken.sub])
  )[0].org_id;
  // Force the broken tenant over the run cap so its tick throws.
  for (let i = 0; i < 200; i += 1) {
    await sql(
      `insert into pilot_runs (id, org_id, window_kind, status, summary_json)
       values ($1,$2,'prospecting','SUCCEEDED','{"seed":true}'::jsonb)`,
      [`run_seed_${stamp}_${i}`, brokenOrg],
    );
  }
  const result = await tickDueSchedulesAllOrgs({ force: true });
  assert.equal(result.autonomous, true);
  assert.ok(result.failed >= 1);
  assert.ok(result.succeeded >= 1);
  assert.ok(result.failures.some((f) => f.organization_id === brokenOrg));
  assert.ok(result.results.some((r) => r.organization_id !== brokenOrg));
  const healthyRuns = await sql(
    `select count(*)::int as n from pilot_runs r
     join pilot_accounts a on a.org_id=r.org_id
     where a.owner_sub=$1 and r.summary_json->>'seed' is null`,
    [healthy.sub],
  );
  assert.ok(healthyRuns[0].n >= 1);
});
