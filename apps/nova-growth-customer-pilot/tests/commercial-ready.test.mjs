import assert from "node:assert/strict";
import test from "node:test";
import { sql } from "../lib/db.js";
import {
  approveOutreachDraft,
  discoverLead,
  discoverPublicProspects,
  ensureAccount,
  expireAbandonedCheckoutsAllOrgs,
  markCheckoutExpired,
  prepareOutreachDraft,
  runUnattendedCommerceMaintenance,
} from "../lib/pilot-store.js";
import {
  isJordanDemoProspect,
  listPermittedPublicProspects,
  resolveSyntheticFlag,
} from "../lib/prospect-policy.js";
import { assertSubscriptionLifecycle, expireTestCheckoutSession } from "../lib/stripe.js";

function identity(userId) {
  return {
    verified: true,
    kind: "person",
    sub: `user:${userId}`,
    email: `${userId}@example.com`,
    name: "Commercial Tester",
    emailVerified: true,
  };
}

test("Jordan Demo fingerprints classify as fictional", () => {
  assert.equal(
    isJordanDemoProspect({
      name: "Jordan Lee",
      email: "jordan@business.example",
      company: "Jordan Studio",
    }),
    true,
  );
  assert.equal(
    resolveSyntheticFlag({
      name: "Jordan Lee",
      email: "jordan@business.example",
      company: "Jordan Studio",
      source: "cloudflare_amicor_leads",
      isSynthetic: false,
    }),
    true,
  );
  assert.equal(
    resolveSyntheticFlag({
      name: "Priya Natarajan",
      email: "admin@rivervalleyclinic.example",
      source: "permitted_public_directory",
      isSynthetic: false,
    }),
    false,
  );
});

test("discoverLead forces Jordan Demo to demo prospect_kind", async () => {
  const person = identity(`jordan_${Date.now()}`);
  const result = await discoverLead(person, {
    name: "Jordan Lee",
    email: `jordan_${Date.now()}@business.example`,
    company: "Jordan Studio",
    consent: true,
    source: "cloudflare_amicor_leads",
    isSynthetic: false,
  });
  // Email is unique; name/company still trip Jordan Demo classification.
  assert.equal(result.leads[0].prospect_kind, "demo");
  assert.equal(result.leads[0].is_synthetic, true);
  assert.equal(result.leads[0].jordan_demo, true);
});

test("permitted public discovery qualifies genuine prospects with consent and dedupes", async () => {
  const person = identity(`public_${Date.now()}`);
  await ensureAccount(person);
  const catalog = await discoverPublicProspects(person, { qualify: false });
  assert.ok(catalog.count >= 1);
  assert.equal(catalog.source, "permitted_public_directory");

  const first = await discoverPublicProspects(person, {
    consent: true,
    qualify: true,
    prospectIds: [listPermittedPublicProspects()[0].id],
  });
  assert.equal(first.discovered_count, 1);
  assert.equal(first.leads[0].prospect_kind, "genuine");

  const again = await discoverPublicProspects(person, {
    consent: true,
    qualify: true,
    prospectIds: [listPermittedPublicProspects()[0].id],
  });
  assert.equal(again.discovered_count, 0);
  assert.equal(again.duplicate_count, 1);

  await assert.rejects(
    () => discoverPublicProspects(person, { consent: false, qualify: true }),
    /Explicit consent required/,
  );
});

test("owner-approved outreach prep never contacts and blocks demo leads", async () => {
  const person = identity(`outreach_${Date.now()}`);
  const genuine = await discoverLead(person, {
    name: "Elena Brooks",
    email: `elena_${Date.now()}@northstarfreight.example`,
    company: "Northstar Freight Coordinators",
    consent: true,
    source: "permitted_public_directory",
  });
  const draft = await prepareOutreachDraft(person, {
    contactId: genuine.leads[0].contact_id,
  });
  assert.equal(draft.delivery, "prepared_not_sent");
  assert.equal(draft.customer_contacted, false);
  const approved = await approveOutreachDraft(person, { draftId: draft.draft_id });
  assert.equal(approved.status, "owner_approved_ready_to_send");
  assert.equal(approved.customer_contacted, false);
  assert.equal(approved.automatic_outreach_authorized, false);

  const demo = await discoverLead(person, {
    name: "Jordan Demo",
    email: `jordan_demo_${Date.now()}@example.invalid`,
    company: "Jordan Demo",
    consent: true,
    source: "pilot_demo",
    isSynthetic: true,
  });
  await assert.rejects(
    () => prepareOutreachDraft(person, { contactId: demo.leads[0].contact_id }),
    /demo_prospect_outreach_blocked/,
  );
});

test("abandoned TEST checkout expire path is idempotent", async () => {
  const person = identity(`expire_${Date.now()}`);
  const account = await ensureAccount(person);
  const sessionId = `cs_test_expire_${Date.now()}`;
  await sql(
    `insert into pilot_checkouts
      (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, metadata_json, created_at)
     values ($1,$2,$3,$4,'open','unpaid',4900,true,'{}'::jsonb, now() - interval '2 hours')`,
    [`co_expire_${Date.now()}`, account.org_id, "growth_website_audit_49", sessionId],
  );
  const prev = process.env.STRIPE_SECRET_KEY;
  delete process.env.STRIPE_SECRET_KEY;
  try {
    await expireTestCheckoutSession(sessionId);
    const first = await markCheckoutExpired({ sessionId, eventId: `evt_${sessionId}` });
    assert.equal(first.status, "expired");
    const second = await markCheckoutExpired({ sessionId, eventId: `evt_${sessionId}_2` });
    assert.equal(second.status, "duplicate");
    const batch = await expireAbandonedCheckoutsAllOrgs({ olderThanMs: 60 * 60 * 1000 });
    assert.ok(batch.scanned >= 0);
  } finally {
    if (prev !== undefined) process.env.STRIPE_SECRET_KEY = prev;
    else delete process.env.STRIPE_SECRET_KEY;
  }
});

test("subscription lifecycle assert accepts active and rejects live", () => {
  const ok = assertSubscriptionLifecycle({
    id: "sub_test_unit",
    object: "subscription",
    livemode: false,
    status: "active",
    cancel_at_period_end: false,
    current_period_end: 1_800_000_000,
  });
  assert.equal(ok.verified, true);
  assert.throws(
    () =>
      assertSubscriptionLifecycle({
        id: "sub_live",
        object: "subscription",
        livemode: true,
        status: "active",
      }),
    /live_stripe_blocked/,
  );
});

test("unattended commerce maintenance returns safe flags", async () => {
  const out = await runUnattendedCommerceMaintenance();
  assert.equal(out.unattended, true);
  assert.equal(out.automatic_outreach_authorized, false);
  assert.equal(out.stripe_live_authorized, false);
  assert.equal(out.customer_charged, false);
  assert.ok(out.expired);
  assert.ok(out.reconciled);
});
