import assert from "node:assert/strict";
import test from "node:test";
import { sql } from "../lib/db.js";
import {
  approveOutreachDraft,
  buildOpsReportPayload,
  correctFictionalLeadRecords,
  discoverLead,
  discoverPublicProspects,
  ensureAccount,
  expireAbandonedCheckoutsAllOrgs,
  markCheckoutExpired,
  prepareOutreachDraft,
  runUnattendedCommerceMaintenance,
  suppressInvalidPendingFollowups,
  verifyProspectsAgainstPublicSources,
  verifyUnattendedSubscriptionLifecycle,
} from "../lib/pilot-store.js";
import {
  classifyProspectTaxonomy,
  isJordanDemoProspect,
  isMediaContact,
  isPlaceholderEmail,
  isPurchasingContact,
  listPermittedPublicProspects,
  MEDIA_PUBLIC_CONTACTS,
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
      name: "Mayo Clinic News Bureau",
      email: "newsbureau@mayo.edu",
      source: "permitted_public_directory",
      isSynthetic: false,
    }),
    false,
  );
  assert.equal(isPlaceholderEmail("coordination@mayoclinic-public.example"), true);
  assert.equal(isPlaceholderEmail("someone@example.com"), true);
  assert.equal(isPlaceholderEmail("newsbureau@mayo.edu"), false);
});

test("prospect taxonomy separates orgs, contacts, buyers, and consent", () => {
  const sample = listPermittedPublicProspects()[0];
  assert.equal(sample.contact_role, "purchasing");
  const tax = classifyProspectTaxonomy({
    name: sample.name,
    email: sample.email,
    company: sample.company,
    lead_state: "qualified",
    is_synthetic: false,
    public_source_id: sample.id,
    public_source_url: sample.public_source_url,
    public_source_verified_at: new Date().toISOString(),
    outreach_consent: true,
    contact_email_published: true,
    organization_verified: true,
    contact_role: "purchasing",
  });
  assert.equal(tax.verified_organization, true);
  assert.equal(tax.verified_business_contact, true);
  assert.equal(tax.qualified_buyer, true);
  assert.equal(tax.outreach_consent, true);
  assert.equal(tax.contactable, true);

  const placeholder = classifyProspectTaxonomy({
    name: "Placeholder Desk",
    email: "desk@clinic.example",
    company: "Clinic",
    lead_state: "qualified",
    is_synthetic: false,
    public_source_id: "x",
    public_source_url: "https://www.mayoclinic.org/",
    public_source_verified_at: new Date().toISOString(),
    outreach_consent: true,
    organization_verified: true,
  });
  assert.equal(placeholder.placeholder_email, true);
  assert.equal(placeholder.verified_business_contact, false);
  assert.equal(placeholder.qualified_buyer, false);
  assert.equal(placeholder.contactable, false);
});

test("media contacts are distinct from purchasing contacts and not buyers", () => {
  const media = MEDIA_PUBLIC_CONTACTS[0];
  assert.equal(isMediaContact({ email: media.email, publicSourceId: media.id }), true);
  assert.equal(isPurchasingContact({ email: media.email, publicSourceId: media.id }), false);
  const check = verifyAgainstPublicSource({
    name: media.name,
    email: media.email,
    company: media.company,
    publicSourceId: media.id,
    publicSourceUrl: media.public_source_url,
  });
  assert.equal(check.verified, false);
  assert.equal(check.reason, "media_contact_not_purchasing");
  assert.equal(check.purchasable, false);
  const purchasing = listPermittedPublicProspects()[0];
  assert.equal(isPurchasingContact({ email: purchasing.email, publicSourceId: purchasing.id }), true);
  assert.equal(isMediaContact({ email: purchasing.email, publicSourceId: purchasing.id }), false);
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
  // Placeholder .example with a public_source_id must still be forced synthetic (never genuine).
  await sql(
    `insert into pilot_leads
      (id, org_id, name, email, company, lead_state, source, is_synthetic, public_source_id, public_source_url)
     values ($1,$2,'Desk Contact',$3,'Clinic Example','qualified','permitted_public_directory',false,$4,$5)`,
    [
      `lead_placeholder_${Date.now()}`,
      account.org_id,
      `desk_${Date.now()}@clinic.example`,
      "pp_fake_source",
      "https://example.invalid/public",
    ],
  ).catch(async () => {
    await sql(
      `insert into pilot_leads (id, org_id, name, email, company, lead_state, source, is_synthetic)
       values ($1,$2,'Desk Contact',$3,'Clinic Example','qualified','permitted_public_directory',false)`,
      [`lead_placeholder_${Date.now()}`, account.org_id, `desk_${Date.now()}@clinic.example`],
    );
  });
  const corrected = await correctFictionalLeadRecords(person);
  assert.ok(corrected.corrected >= 2);
  assert.ok(corrected.placeholder_marked >= 1);
  const leftover = await sql(
    `select id, email, is_synthetic, source from pilot_leads
     where org_id=$1 and email like '%@%.example' and is_synthetic=false`,
    [account.org_id],
  );
  assert.equal(leftover.length, 0);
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

test("enterprise S2S probe authenticates and reports nova_growth.connected", async () => {
  const http = await import("node:http");
  const token = `s2s_local_${Date.now()}`;
  const server = http.createServer((req, res) => {
    const url = String(req.url || "");
    // Optional production preflight path (skipped for 127.0.0.1, but keep for realism).
    if (url.includes("/api/health/live")) {
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ status: "ok", deploy_commit: "test" }));
      return;
    }
    if (!url.includes("/api/enterprise/dashboard")) {
      res.writeHead(404);
      res.end("missing");
      return;
    }
    if (
      req.headers["x-amicor-nova-growth-service-token"] !== token ||
      req.headers.authorization !== `Bearer ${token}`
    ) {
      res.writeHead(401, { "content-type": "application/json" });
      res.end(JSON.stringify({ detail: "Authentication required" }));
      return;
    }
    res.writeHead(200, { "content-type": "application/json" });
    res.end(
      JSON.stringify({
        auth_mode: "nova_growth_service_token",
        nova_growth: {
          connected: true,
          source: "central_commercial_products",
          product_count: 2,
          sample_product_ids: ["growth_website_audit_49", "growth_monthly_marketing_99"],
          commercial_products_path: "/api/nova/commercial-products",
          stripe_live_authorized: false,
          automatic_outreach_authorized: false,
        },
      }),
    );
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  const prevBase = process.env.NOVA_ENTERPRISE_API_BASE;
  const prevToken = process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN;
  process.env.NOVA_ENTERPRISE_API_BASE = `http://127.0.0.1:${port}`;
  process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN = token;
  try {
    const person = identity(`s2s_${Date.now()}`);
    const { demonstrateCommercialReadiness } = await import("../lib/pilot-store.js");
    const demo = await demonstrateCommercialReadiness(person);
    assert.equal(demo.enterprise_readback.connected, true);
    assert.equal(demo.enterprise_readback.nova_growth.connected, true);
    assert.match(String(demo.enterprise_central_source), /authenticated/);
    assert.equal(demo.enterprise_readback.service_auth_configured, true);
    assert.equal(demo.verified_business_contact, true);
    assert.equal(listPermittedPublicProspects()[0].contact_role, "purchasing");
  } finally {
    if (prevBase === undefined) delete process.env.NOVA_ENTERPRISE_API_BASE;
    else process.env.NOVA_ENTERPRISE_API_BASE = prevBase;
    if (prevToken === undefined) delete process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN;
    else process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN = prevToken;
    await new Promise((resolve) => server.close(resolve));
  }
});

test("enterprise S2S strips embedded newlines to match Health ISF normalize", async () => {
  const http = await import("node:http");
  const { createHash } = await import("node:crypto");
  const token = `s2s_newline_${Date.now()}`;
  const server = http.createServer((req, res) => {
    const url = String(req.url || "");
    if (url.includes("/api/health/live")) {
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ status: "ok" }));
      return;
    }
    if (url.includes("/api/enterprise/nova-growth/auth-metadata")) {
      const fp = createHash("sha256").update(token, "utf8").digest("hex").slice(0, 12);
      res.writeHead(200, { "content-type": "application/json" });
      res.end(
        JSON.stringify({
          configured: true,
          expected_len: token.length,
          expected_token_fingerprint: fp,
          normalize_status: "ok",
          org_scope: { resolved: true, matched_code: "AMICOR-DEFAULT" },
        }),
      );
      return;
    }
    if (url.includes("/api/enterprise/dashboard")) {
      const provided = req.headers["x-amicor-nova-growth-service-token"] || "";
      const bearer = String(req.headers.authorization || "");
      if (provided !== token || bearer !== `Bearer ${token}`) {
        res.writeHead(401, { "content-type": "application/json" });
        res.end(JSON.stringify({ detail: { code: "service_token_mismatch" } }));
        return;
      }
      res.writeHead(200, { "content-type": "application/json" });
      res.end(
        JSON.stringify({
          auth_mode: "nova_growth_service_token",
          nova_growth: { connected: true, source: "central_commercial_products", product_count: 1 },
        }),
      );
      return;
    }
    res.writeHead(404);
    res.end("missing");
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  const prevBase = process.env.NOVA_ENTERPRISE_API_BASE;
  const prevToken = process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN;
  process.env.NOVA_ENTERPRISE_API_BASE = `http://127.0.0.1:${port}`;
  // Embedded CR/LF must be stripped (Health ISF parity), not rejected as header_invalid.
  process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN = `${token.slice(0, 8)}\n${token.slice(8)}`;
  try {
    const person = identity(`s2s_newline_${Date.now()}`);
    const { dashboard } = await import("../lib/pilot-store.js");
    const dash = await dashboard(person);
    assert.equal(dash.enterprise_readback.service_auth_header_valid, true);
    assert.equal(dash.enterprise_readback.fingerprint_match, true);
    assert.equal(dash.enterprise_readback.probe_status, 200);
    assert.equal(dash.enterprise_readback.connected, true);
  } finally {
    if (prevBase === undefined) delete process.env.NOVA_ENTERPRISE_API_BASE;
    else process.env.NOVA_ENTERPRISE_API_BASE = prevBase;
    if (prevToken === undefined) delete process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN;
    else process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN = prevToken;
    await new Promise((resolve) => server.close(resolve));
  }
});

test("enterprise S2S retries TypeError after preflight 200 then authenticates", async () => {
  const http = await import("node:http");
  const token = `s2s_retry_${Date.now()}`;
  let dashboardHits = 0;
  const server = http.createServer((req, res) => {
    const url = String(req.url || "");
    if (url.includes("/api/health/live")) {
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ status: "ok" }));
      return;
    }
    if (!url.includes("/api/enterprise/dashboard")) {
      res.writeHead(404);
      res.end("missing");
      return;
    }
    dashboardHits += 1;
    if (dashboardHits === 1) {
      // Simulate undici TypeError: fetch failed by destroying the socket mid-request.
      req.socket.destroy();
      return;
    }
    if (
      req.headers["x-amicor-nova-growth-service-token"] !== token ||
      req.headers.authorization !== `Bearer ${token}`
    ) {
      res.writeHead(401, { "content-type": "application/json" });
      res.end(JSON.stringify({ detail: "Authentication required" }));
      return;
    }
    res.writeHead(200, { "content-type": "application/json" });
    res.end(
      JSON.stringify({
        auth_mode: "nova_growth_service_token",
        nova_growth: {
          connected: true,
          source: "central_commercial_products",
          product_count: 2,
          sample_product_ids: ["growth_website_audit_49", "growth_monthly_marketing_99"],
          commercial_products_path: "/api/nova/commercial-products",
          stripe_live_authorized: false,
          automatic_outreach_authorized: false,
        },
      }),
    );
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  const prevBase = process.env.NOVA_ENTERPRISE_API_BASE;
  const prevToken = process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN;
  process.env.NOVA_ENTERPRISE_API_BASE = `http://127.0.0.1:${port}`;
  process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN = token;
  try {
    const person = identity(`s2s_retry_${Date.now()}`);
    const { dashboard } = await import("../lib/pilot-store.js");
    const dash = await dashboard(person);
    assert.equal(dash.enterprise_readback.connected, true);
    assert.match(String(dash.enterprise_readback.source), /authenticated/);
    assert.ok(dashboardHits >= 2);
    assert.equal(dash.enterprise_readback.preflight_live_status, null); // localhost skips preflight
  } finally {
    if (prevBase === undefined) delete process.env.NOVA_ENTERPRISE_API_BASE;
    else process.env.NOVA_ENTERPRISE_API_BASE = prevBase;
    if (prevToken === undefined) delete process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN;
    else process.env.NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN = prevToken;
    await new Promise((resolve) => server.close(resolve));
  }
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

test("invalid pending follow-ups are suppressed with audit preserved", async () => {
  const person = identity(`suppress_${Date.now()}`);
  const account = await ensureAccount(person);
  const leadId = `lead_fu_${Date.now()}`;
  await sql(
    `insert into pilot_leads (id, org_id, name, email, company, lead_state, source, is_synthetic)
     values ($1,$2,'Jordan Lee',$3,'Jordan Studio','followup_queued','pilot_demo',true)`,
    [leadId, account.org_id, `jordan_fu_${Date.now()}@example.com`],
  );
  const fuId = `fu_${Date.now()}`;
  await sql(
    `insert into pilot_followups (id, org_id, contact_id, due_at, status, reason)
     values ($1,$2,$3, now() + interval '1 day', 'scheduled', 'queued_not_sent:test')`,
    [fuId, account.org_id, leadId],
  );
  const out = await suppressInvalidPendingFollowups(person);
  assert.ok(out.suppressed >= 1);
  assert.equal(out.preserved_audit_history, true);
  const [row] = await sql(`select status, reason from pilot_followups where id=$1`, [fuId]);
  assert.equal(row.status, "suppressed");
  assert.match(row.reason, /suppressed_invalid_or_fictional/);
});

test("Enterprise counts each fictional lead once, including unflagged demos", async () => {
  const tag = "report_" + Date.now();
  const account = await ensureAccount(identity(tag));
  for (let i = 0; i < 12; i++) {
    await sql(
      `insert into pilot_leads (id, org_id, name, email, company, lead_state, source, is_synthetic)
       values ($1,$2,$3,$4,'Test Firm','qualified','cloudflare_amicor_leads',$5)`,
      [tag + i, account.org_id, i === 11 ? "Jordan Demo" : "Desk Contact",
        tag + i + "@test.invalid", i >= 8],
    );
  }
  const report = await buildOpsReportPayload(account.org_id);
  assert.equal(report.genuine_prospects, 8);
  assert.equal(report.demo_leads, 4);
  await sql("update pilot_leads set is_synthetic=false where org_id=$1 and id=$2", [account.org_id, tag + 11]);
  const corrected = await buildOpsReportPayload(account.org_id);
  assert.equal(corrected.genuine_prospects, 8);
  assert.equal(corrected.demo_leads, 4);
});
