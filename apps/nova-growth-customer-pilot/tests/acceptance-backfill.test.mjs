import assert from "node:assert/strict";
import test from "node:test";
import { sql } from "../lib/db.js";
import {
  KNOWN_EXPIRED_AUDIT_49_SESSIONS,
  KNOWN_PAID_AUDIT_49_SESSIONS,
  KNOWN_PAID_MONTHLY_99_SESSION,
  KNOWN_ACTIVE_MONTHLY_99_SUBSCRIPTION,
} from "../lib/known-test-sessions.js";
import {
  backfillVerifiedAcceptance,
  completeCommercialVerification,
  demonstrateCommercialReadiness,
  ensureAccount,
  storeAcceptance,
  verifyExistingSubscriptionLifecycle,
} from "../lib/pilot-store.js";

function identity(userId) {
  return {
    verified: true,
    kind: "person",
    sub: `user:${userId}`,
    email: `${userId}@example.com`,
    name: "Backfill Tester",
    emailVerified: true,
  };
}

test("known session catalogs separate paid $49 from expired historical", () => {
  assert.equal(KNOWN_PAID_AUDIT_49_SESSIONS.length, 2);
  assert.equal(KNOWN_EXPIRED_AUDIT_49_SESSIONS.length, 2);
  assert.ok(KNOWN_PAID_MONTHLY_99_SESSION.startsWith("cs_test_"));
  assert.ok(KNOWN_ACTIVE_MONTHLY_99_SUBSCRIPTION.startsWith("sub_"));
  for (const sid of KNOWN_EXPIRED_AUDIT_49_SESSIONS) {
    assert.equal(KNOWN_PAID_AUDIT_49_SESSIONS.includes(sid), false);
  }
});

test("expired checkouts cannot store successful acceptance evidence", async () => {
  const person = identity(`acc_exp_${Date.now()}`);
  const account = await ensureAccount(person);
  const sessionId = KNOWN_EXPIRED_AUDIT_49_SESSIONS[0];
  await sql(
    `insert into pilot_checkouts
      (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, metadata_json)
     values ($1,$2,$3,$4,'expired','unpaid',4900,false,'{}'::jsonb)
     on conflict (org_id, session_id) do update set status='expired', payment_status='unpaid'`,
    [`co_exp_${Date.now()}`, account.org_id, "growth_website_audit_49", sessionId],
  );
  await assert.rejects(
    () =>
      storeAcceptance(person, {
        offerId: "growth_website_audit_49",
        evidenceKey: `should-fail-${sessionId}`,
        scorecard: { session_id: sessionId },
      }),
    /expired_checkout_not_acceptable/,
  );
});

test("backfill skips expired historical session ids without counting success", async () => {
  const person = identity(`acc_bf_${Date.now()}`);
  await ensureAccount(person);
  const prev = process.env.STRIPE_SECRET_KEY;
  delete process.env.STRIPE_SECRET_KEY;
  try {
    const out = await backfillVerifiedAcceptance(person, {
      sessionIds: [...KNOWN_EXPIRED_AUDIT_49_SESSIONS],
    });
    assert.equal(out.verified, 0);
    assert.equal(out.skipped_expired, 2);
    assert.equal(out.new_purchase, false);
    assert.ok(out.results.every((r) => r.counted_as_acceptance === false));
  } finally {
    if (prev !== undefined) process.env.STRIPE_SECRET_KEY = prev;
    else delete process.env.STRIPE_SECRET_KEY;
  }
});

test("backfill verifies already-reconciled paid $49 rows into acceptance", async () => {
  const person = identity(`acc_paid_${Date.now()}`);
  const account = await ensureAccount(person);
  const sessionId = `cs_test_local_paid_${Date.now()}`;
  await sql(
    `insert into pilot_checkouts
      (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, metadata_json, webhook_event_id)
     values ($1,$2,$3,$4,'reconciled','paid',4900,false,$5::jsonb,$6)`,
    [
      `co_paid_${Date.now()}`,
      account.org_id,
      "growth_website_audit_49",
      sessionId,
      JSON.stringify({ reconcile_source: "unit" }),
      `reconcile_${sessionId}`,
    ],
  );
  const out = await backfillVerifiedAcceptance(person, { sessionIds: [sessionId] });
  assert.equal(out.verified, 1);
  assert.equal(out.new_purchase, false);
  assert.equal(out.results[0].acceptance_status, "EXECUTED_TEST_CHECKOUT_VERIFIED");
  const again = await backfillVerifiedAcceptance(person, { sessionIds: [sessionId] });
  assert.equal(again.duplicates, 1);
  assert.equal(again.verified, 0);
});

test("existing $99 subscription verify uses durable row without repurchase", async () => {
  const person = identity(`acc_sub_${Date.now()}`);
  const account = await ensureAccount(person);
  const sessionId = KNOWN_PAID_MONTHLY_99_SESSION;
  await sql(
    `insert into pilot_checkouts
      (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, metadata_json, webhook_event_id)
     values ($1,$2,$3,$4,'reconciled','paid',9900,false,$5::jsonb,$6)
     on conflict (org_id, session_id) do update
       set status='reconciled', payment_status='paid', amount_total=9900, offer_id='growth_monthly_marketing_99',
           metadata_json=excluded.metadata_json`,
    [
      `co_sub_${Date.now()}`,
      account.org_id,
      "growth_monthly_marketing_99",
      sessionId,
      JSON.stringify({
        subscription_id: KNOWN_ACTIVE_MONTHLY_99_SUBSCRIPTION,
        subscription_status: "active",
        reconcile_source: "unit",
      }),
      `reconcile_${sessionId}`,
    ],
  );
  const prev = process.env.STRIPE_SECRET_KEY;
  delete process.env.STRIPE_SECRET_KEY;
  try {
    const out = await verifyExistingSubscriptionLifecycle(person, {
      sessionId,
      subscriptionId: KNOWN_ACTIVE_MONTHLY_99_SUBSCRIPTION,
    });
    assert.equal(out.new_purchase, false);
    assert.equal(out.offer_id, "growth_monthly_marketing_99");
    assert.equal(out.subscription_id, KNOWN_ACTIVE_MONTHLY_99_SUBSCRIPTION);
    assert.equal(out.acceptance_status, "EXECUTED_TEST_CHECKOUT_VERIFIED");
    assert.equal(out.customer_charged, false);
  } finally {
    if (prev !== undefined) process.env.STRIPE_SECRET_KEY = prev;
    else delete process.env.STRIPE_SECRET_KEY;
  }
});

test("commercial readiness demonstration discovers, dedupes, prepares outreach, probes enterprise", async () => {
  const person = identity(`acc_demo_${Date.now()}`);
  const first = await demonstrateCommercialReadiness(person);
  assert.ok(first.public_catalog_count >= 1);
  assert.equal(first.discovered_count, 1);
  assert.equal(first.duplicate_count, 1);
  assert.equal(first.outreach_draft_status, "owner_approved_ready_to_send");
  assert.equal(first.customer_contacted, false);
  assert.equal(first.automatic_outreach_authorized, false);
  assert.equal(first.stripe_live_authorized, false);
  assert.ok(first.enterprise_readback);
  assert.equal(typeof first.enterprise_readback.connected, "boolean");
});

test("complete commercial verification pack stays purchase-free with durable $49/$99 rows", async () => {
  const person = identity(`acc_pack_${Date.now()}`);
  const account = await ensureAccount(person);
  const paid49 = `cs_test_pack_49_${Date.now()}`;
  await sql(
    `insert into pilot_checkouts
      (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, metadata_json, webhook_event_id)
     values ($1,$2,'growth_website_audit_49',$3,'reconciled','paid',4900,false,'{}'::jsonb,$4)`,
    [`co_pack49_${Date.now()}`, account.org_id, paid49, `reconcile_${paid49}`],
  );
  await sql(
    `insert into pilot_checkouts
      (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, metadata_json, webhook_event_id)
     values ($1,$2,'growth_monthly_marketing_99',$3,'reconciled','paid',9900,false,$4::jsonb,$5)
     on conflict (org_id, session_id) do update
       set status='reconciled', payment_status='paid', amount_total=9900,
           offer_id='growth_monthly_marketing_99', metadata_json=excluded.metadata_json`,
    [
      `co_pack99_${Date.now()}`,
      account.org_id,
      KNOWN_PAID_MONTHLY_99_SESSION,
      JSON.stringify({
        subscription_id: KNOWN_ACTIVE_MONTHLY_99_SUBSCRIPTION,
        subscription_status: "active",
      }),
      `reconcile_${KNOWN_PAID_MONTHLY_99_SESSION}`,
    ],
  );
  const prev = process.env.STRIPE_SECRET_KEY;
  delete process.env.STRIPE_SECRET_KEY;
  try {
    // Pack uses known $49 list by default; seed those as reconciled for this org too.
    for (const sid of KNOWN_PAID_AUDIT_49_SESSIONS) {
      await sql(
        `insert into pilot_checkouts
          (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, metadata_json, webhook_event_id)
         values ($1,$2,'growth_website_audit_49',$3,'reconciled','paid',4900,false,'{}'::jsonb,$4)
         on conflict (org_id, session_id) do update
           set status='reconciled', payment_status='paid'`,
        [`co_${sid.slice(-10)}_${Date.now()}`, account.org_id, sid, `reconcile_${sid}`],
      );
    }
    const out = await completeCommercialVerification(person);
    assert.equal(out.status, "complete");
    assert.equal(out.new_purchase, false);
    assert.equal(out.customer_charged, false);
    assert.ok(out.acceptance.verified + out.acceptance.duplicates >= 2);
    assert.equal(out.subscription.new_purchase, false);
    assert.equal(out.demo.customer_contacted, false);
  } finally {
    if (prev !== undefined) process.env.STRIPE_SECRET_KEY = prev;
    else delete process.env.STRIPE_SECRET_KEY;
  }
});
