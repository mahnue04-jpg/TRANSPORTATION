import test from "node:test";
import assert from "node:assert/strict";
import { listCommercialProducts } from "../lib/commercial-products.js";
import {
  bookAppointment,
  collapseExcessPendingFollowups,
  createCheckout,
  dashboard,
  discoverLead,
  discoverPublicProspects,
  runWindow,
  saveFeedback,
  resolveAlignedServiceToken,
  sanitizeServiceTokenHeader,
  tickDueSchedulesAllOrgs,
  tickSchedules,
  tokenFingerprint,
} from "../lib/pilot-store.js";
import { PERMITTED_PUBLIC_PROSPECTS } from "../lib/prospect-policy.js";

function identity(userId) {
  return {
    kind: "person",
    sub: userId,
    email: `${userId}@example.invalid`,
    verified: true,
  };
}

test("S2S token sanitize strips typographic quotes to match Health ISF", () => {
  const inner = "s2s-test-token-abcdef";
  assert.equal(sanitizeServiceTokenHeader(`\u201c${inner}\u201d`).token, inner);
  assert.equal(sanitizeServiceTokenHeader(`"${inner}'`).token, inner);
  assert.equal(sanitizeServiceTokenHeader(`\u200b ${inner} \u00a0`).token, inner);
  assert.equal(tokenFingerprint(`\u201c${inner}\u201d`), tokenFingerprint(inner));
  assert.equal(sanitizeServiceTokenHeader(`\u201c${inner}\u201d`).token.length, inner.length);
});

test("S2S align prefers fingerprint match across quote-wrapped and alt env", () => {
  const inner = "a".repeat(152);
  const expectedFp = tokenFingerprint(inner);
  const quoted = `"${inner}"`;
  assert.equal(quoted.length, 154);
  const aligned = resolveAlignedServiceToken([quoted], {
    expectedFingerprint: expectedFp,
    expectedLen: 152,
  });
  assert.equal(aligned.ok, true);
  assert.equal(aligned.matched_expected, true);
  assert.equal(aligned.len, 152);
  assert.equal(aligned.fingerprint, expectedFp);

  const wrongPrimary = "b".repeat(154);
  const altAligned = resolveAlignedServiceToken([wrongPrimary, `"${inner}"`], {
    expectedFingerprint: expectedFp,
    expectedLen: 152,
  });
  assert.equal(altAligned.ok, true);
  assert.equal(altAligned.matched_expected, true);
  assert.equal(altAligned.len, 152);
  assert.equal(altAligned.fingerprint, expectedFp);
});

test("S2S align peels bracket/backtick wrappers via expected fingerprint", () => {
  const inner = "c".repeat(152);
  const expectedFp = tokenFingerprint(inner);
  for (const wrapped of [`(${inner})`, `[${inner}]`, `{${inner}}`, `\`${inner}\``]) {
    assert.equal(wrapped.length, 154);
    const aligned = resolveAlignedServiceToken([wrapped], {
      expectedFingerprint: expectedFp,
      expectedLen: 152,
    });
    assert.equal(aligned.ok, true);
    assert.equal(aligned.matched_expected, true);
    assert.equal(aligned.len, 152);
    assert.equal(aligned.fingerprint, expectedFp);
  }
  const jsonWrapped = JSON.stringify(inner);
  assert.equal(jsonWrapped.length, 154);
  const jsonAligned = resolveAlignedServiceToken([jsonWrapped], {
    expectedFingerprint: expectedFp,
    expectedLen: 152,
  });
  assert.equal(jsonAligned.matched_expected, true);
  assert.equal(jsonAligned.len, 152);
});

test("commercial products catalog exposes both TEST offers", () => {
  const catalog = listCommercialProducts();
  assert.equal(catalog.count, 2);
  assert.equal(catalog.stripe_live_authorized, false);
  assert.deepEqual(
    catalog.products.map((p) => p.id),
    ["growth_website_audit_49", "growth_monthly_marketing_99"],
  );
  assert.equal(catalog.products[0].price_minor, 4900);
  assert.equal(catalog.products[1].price_minor, 9900);
  assert.equal(catalog.products[0].price_status, "test_catalog");
});

test("demo vs genuine leads and queued follow-ups never mark customer contacted", async () => {
  const a = identity(`pilot_demo_${Date.now()}`);
  const genuine = await discoverLead(a, {
    name: "Genuine Prospect",
    email: `genuine_${Date.now()}@bizco.org`,
    company: "Biz Co",
    consent: true,
    source: "cloudflare_amicor_leads",
    isSynthetic: false,
  });
  assert.equal(genuine.discovered_count, 1);
  assert.equal(genuine.leads[0].is_synthetic, false);
  assert.equal(genuine.leads[0].prospect_kind, "genuine");

  const demo = await discoverLead(a, {
    name: "Demo Lead",
    email: `demo_${Date.now()}@example.invalid`,
    company: "Demo Co",
    consent: true,
    source: "pilot_demo",
    isSynthetic: true,
  });
  assert.equal(demo.leads[0].prospect_kind, "demo");

  const windowRun = await runWindow(a, "prospecting");
  assert.equal(windowRun.followups_sent, 0);
  assert.equal(windowRun.customer_contacted, false);
  // Non-purchasing genuine emails do not enter the follow-up queue.
  assert.equal(windowRun.followups_queued, 0);
  assert.ok(windowRun.followups_skipped_not_purchasing >= 1);

  const dash = await dashboard(a);
  assert.equal(dash.metrics.genuine_leads, 1);
  assert.equal(dash.metrics.demo_leads, 1);
  assert.equal(dash.metrics.followups_sent, 0);
  assert.ok(dash.followups.every((fu) => fu.delivery === "queued_not_sent"));
  assert.ok(dash.followups.every((fu) => fu.customer_contacted === false));
  assert.equal(dash.customer_contact_authorized, false);
  assert.equal(typeof dash.enterprise_readback.connected, "boolean");
  assert.equal(dash.enterprise_readback.enterprise_dashboard_path, "/api/enterprise/dashboard");
  assert.equal(dash.enterprise_readback.local_catalog.product_count, 2);
  assert.ok(dash.prospect_taxonomy);

  const feedback = await saveFeedback(a, {
    contactId: genuine.leads[0].contact_id,
    score: 5,
    comment: "Great",
    repeatIntent: true,
  });
  assert.equal(feedback.delivery, "queued_not_sent");
  assert.equal(feedback.customer_contacted, false);
});

test("two-hour discovery does not duplicate pending follow-ups", async () => {
  const a = identity(`fu_dedupe_${Date.now()}`);
  const prospect = PERMITTED_PUBLIC_PROSPECTS[0];
  const discovered = await discoverPublicProspects(a, {
    consent: true,
    prospectIds: [prospect.id],
    qualify: true,
  });
  assert.ok(discovered.discovered_count + discovered.duplicate_count >= 1);
  const contactId = discovered.leads[0]?.contact_id;
  assert.ok(contactId);
  const first = await runWindow(a, "prospecting");
  assert.ok(first.followups_queued >= 1);
  assert.equal(first.window_seconds, 7200);

  const second = await runWindow(a, "prospecting");
  assert.equal(second.followups_queued, 0);
  assert.ok(second.followups_skipped_duplicate_pending >= 1);
  assert.equal(second.window_seconds, 7200);

  const dash = await dashboard(a);
  const forContact = dash.followups.filter(
    (fu) => fu.contact_id === contactId && fu.status === "scheduled",
  );
  assert.equal(forContact.length, 1);
  assert.equal(dash.customer_contact_authorized, false);
});

test("collapse excess pending follow-ups keeps one per purchasing contact", async () => {
  const a = identity(`fu_collapse_${Date.now()}`);
  const prospect = PERMITTED_PUBLIC_PROSPECTS[1];
  const discovered = await discoverPublicProspects(a, {
    consent: true,
    prospectIds: [prospect.id],
    qualify: true,
  });
  const contactId = discovered.leads[0].contact_id;
  const first = await runWindow(a, "prospecting");
  assert.ok(first.followups_queued >= 1);
  const org = (await dashboard(a)).organization_id;
  // Inject a duplicate scheduled row to simulate historical excess.
  const { sql } = await import("../lib/db.js");
  await sql(
    `insert into pilot_followups (id, org_id, contact_id, due_at, status, reason)
     values ($1,$2,$3, now() + interval '1 day', 'scheduled', 'queued_not_sent:excess_test')`,
    [`fu_extra_${Date.now()}`, org, contactId],
  );
  const collapsed = await collapseExcessPendingFollowups(org);
  assert.ok(collapsed.collapsed >= 1);
  const dash = await dashboard(a);
  const forContact = dash.followups.filter(
    (fu) => fu.contact_id === contactId && fu.status === "scheduled",
  );
  assert.equal(forContact.length, 1);
});

test("customer accounts are isolated by identity org", async () => {
  const stamp = Date.now();
  const ownerA = identity(`iso_a_${stamp}`);
  const ownerB = identity(`iso_b_${stamp}`);
  await discoverLead(ownerA, {
    name: "Only A",
    email: `only_a_${stamp}@bizco.org`,
    consent: true,
    source: "cloudflare_amicor_leads",
  });
  const dashA = await dashboard(ownerA);
  const dashB = await dashboard(ownerB);
  assert.notEqual(dashA.organization_id, dashB.organization_id);
  assert.equal(dashA.metrics.leads, 1);
  assert.equal(dashB.metrics.leads, 0);
  assert.ok(!dashB.leads.some((l) => l.email.includes(`only_a_${stamp}`)));
});

test("autonomous due tick runs without browser identity and queues only", async () => {
  const a = identity(`cron_tenant_${Date.now()}`);
  await discoverPublicProspects(a, {
    consent: true,
    prospectIds: [PERMITTED_PUBLIC_PROSPECTS[2].id],
    qualify: true,
  });
  // Force schedules due via identity tick once, then autonomous all-orgs path.
  await tickSchedules(a, { force: true });
  const autonomous = await tickDueSchedulesAllOrgs({ force: false });
  assert.equal(autonomous.autonomous, true);
  assert.equal(autonomous.customer_contact_authorized, false);
  assert.equal(autonomous.automatic_outreach_authorized, false);
  assert.ok(autonomous.tenants >= 1);

  const dash = await dashboard(a);
  assert.ok(Array.isArray(dash.runs) && dash.runs.length >= 1);
  assert.ok(dash.runs.every((run) => run.followups_sent === 0));
  assert.ok(dash.runs.some((run) => run.status === "SUCCEEDED" && run.window_seconds === 7200));
  assert.equal(typeof dash.enterprise_readback.connected, "boolean");
  assert.equal(dash.enterprise_readback.local_catalog.product_count, 2);
  assert.ok(
    dash.enterprise_readback.local_catalog.sample_product_ids.includes("growth_website_audit_49"),
  );
});

test("TEST checkout for $49 and $99 stays simulation without sk_test", async () => {
  const prev = process.env.STRIPE_SECRET_KEY;
  const prevExec = process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED;
  process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED = "true";
  delete process.env.STRIPE_SECRET_KEY;
  delete process.env.NOVA_GROWTH_STRIPE_SECRET_KEY;
  try {
    const a = identity(`checkout_${Date.now()}`);
    for (const offerId of ["growth_website_audit_49", "growth_monthly_marketing_99"]) {
      const session = await createCheckout(a, {
        offerId,
        successUrl: "https://example.invalid/ok",
        cancelUrl: "https://example.invalid/cancel",
      });
      assert.equal(session.stripe_mode, "TEST");
      assert.equal(session.livemode, false);
      assert.equal(session.simulation_only, true);
      assert.equal(session.customer_charged, false);
      assert.equal(session.stripe_live_authorized, false);
      assert.ok(session.amount_total === 4900 || session.amount_total === 9900);
    }
  } finally {
    if (prev !== undefined) process.env.STRIPE_SECRET_KEY = prev;
    else delete process.env.STRIPE_SECRET_KEY;
    if (prevExec !== undefined) process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED = prevExec;
    else delete process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED;
  }
});

test("appointment booking is org-scoped retention workflow", async () => {
  const a = identity(`appt_${Date.now()}`);
  const lead = await discoverLead(a, {
    name: "Book Me",
    email: `book_${Date.now()}@biz.example`,
    consent: true,
  });
  const starts = new Date(Date.now() + 48 * 60 * 60 * 1000).toISOString();
  const appt = await bookAppointment(a, {
    contactId: lead.leads[0].contact_id,
    startsAt: starts,
  });
  assert.equal(appt.status, "booked");
  const dash = await dashboard(a);
  assert.equal(dash.metrics.appointments, 1);
});
