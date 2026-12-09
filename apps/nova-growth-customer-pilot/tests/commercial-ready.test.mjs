import assert from "node:assert/strict";
import test from "node:test";
import { sql } from "../lib/db.js";
import {
  approveOutreachDraft,
  correctFictionalLeadRecords,
  discoverLead,
  discoverPublicProspects,
  ensureAccount,
  expireAbandonedCheckoutsAllOrgs,
  markCheckoutExpired,
  prepareOutreachDraft,
  runUnattendedCommerceMaintenance,
  verifyProspectsAgainstPublicSources,
  verifyUnattendedSubscriptionLifecycle,
} from "../lib/pilot-store.js";
import {
  isJordanDemoProspect,
  listPermittedPublicProspects,
  resolveSyntheticFlag,
  verifyAgainstPublicSource,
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
      name: "Clinic Coordination Desk",
      email: "coordination@mayoclinic-public.example",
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

test("owner-approved outreach prep never contacts, dedupes, and blocks demo leads", async () => {
  const person = identity(`outreach_${Date.now()}`);
  const sample = listPermittedPublicProspects()[2];
  const genuine = await discoverLead(person, {
    name: sample.name,
    email: sample.email,
    company: sample.company,
    consent: true,
    source: "permitted_public_directory",
    publicSourceId: sample.id,
    publicSourceUrl: sample.public_source_url,
  });
  const draft = await prepareOutreachDraft(person, {
    contactId: genuine.leads[0].contact_id,
  });
  assert.equal(draft.delivery, "prepared_not_sent");
  assert.equal(draft.customer_contacted, false);
  assert.equal(draft.duplicate, false);
  const draftDup = await prepareOutreachDraft(person, {
    contactId: genuine.leads[0].contact_id,
  });
  assert.equal(draftDup.duplicate, true);
  assert.equal(draftDup.draft_id, draft.draft_id);
  const approved = await approveOutreachDraft(person, { draftId: draft.draft_id });
  assert.equal(approved.status, "owner_approved_ready_to_send");
  assert.equal(approved.customer_contacted, false);
  assert.equal(approved.automatic_outreach_authorized, false);
  assert.equal(approved.duplicate, false);
  const approvedDup = await approveOutreachDraft(person, { draftId: draft.draft_id });
  assert.equal(approvedDup.duplicate, true);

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

test("public source verify and fictional lead correction", async () => {
  const person = identity(`source_${Date.now()}`);
  const sample = listPermittedPublicProspects()[0];
  const check = verifyAgainstPublicSource({
    name: sample.name,
    email: sample.email,
    company: sample.company,
    publicSourceId: sample.id,
    publicSourceUrl: sample.public_source_url,
  });
  assert.equal(check.verified, true);
  assert.ok(check.public_source_url.startsWith("https://"));

  await discoverLead(person, {
    name: sample.name,
    email: sample.email,
    company: sample.company,
    consent: true,
    source: sample.source,
    publicSourceId: sample.id,
    publicSourceUrl: sample.public_source_url,
  });
  // Mislabel Jordan Demo as genuine, then correct.
  const account = await ensureAccount(person);
  await sql(
    `insert into pilot_leads (id, org_id, name, email, company, lead_state, source, is_synthetic)
     values ($1,$2,'Jordan Lee',$3,'Jordan Studio','qualified','cloudflare_amicor_leads',false)`,
    [`lead_jordan_${Date.now()}`, account.org_id, `jordan_mislabel_${Date.now()}@business.example`],
  );
  const corrected = await correctFictionalLeadRecords(person);
  assert.ok(corrected.corrected >= 1);
  const verified = await verifyProspectsAgainstPublicSources(person);
  assert.ok(verified.verified >= 1);
  const unattended = await verifyUnattendedSubscriptionLifecycle(person);
  assert.equal(unattended.cross_tenant, false);
  assert.equal(unattended.scope, "caller_org_only");
  assert.equal(unattended.new_purchase, false);
  assert.equal(unattended.maintenance?.cross_tenant, false);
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
