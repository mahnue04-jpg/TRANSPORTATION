import assert from "node:assert/strict";
import test from "node:test";
import {
  assertApprovedDeliveryWebhookUrl,
  deliverOwnerApprovedMessage,
  outreachDeliveryConfigured,
} from "../lib/outreach-delivery.js";
import { sql } from "../lib/db.js";
import {
  approveOutreachDraft,
  deliverOutreachDraft,
  ensureAccount,
  prepareOutreachDraft,
} from "../lib/pilot-store.js";

function identity(suffix) {
  return {
    sub: `sec_${suffix}`,
    email: `${suffix}@bizco.org`,
    name: `Security ${suffix}`,
  };
}

test("delivery webhook requires https allowlisted public hosts", () => {
  assert.throws(() => assertApprovedDeliveryWebhookUrl("http://hooks.zapier.com/x"), /https_required/);
  assert.throws(() => assertApprovedDeliveryWebhookUrl("https://127.0.0.1/hook"), /host_forbidden/);
  assert.throws(() => assertApprovedDeliveryWebhookUrl("https://localhost/hook"), /host_forbidden/);
  assert.throws(() => assertApprovedDeliveryWebhookUrl("https://192.168.1.10/hook"), /host_forbidden/);
  assert.throws(() => assertApprovedDeliveryWebhookUrl("https://evil.example/hook"), /not_allowlisted/);
  assert.throws(() => assertApprovedDeliveryWebhookUrl("https://webhook.site/abc"), /not_allowlisted/);
  assert.throws(
    () => assertApprovedDeliveryWebhookUrl("https://user:pass@hooks.zapier.com/x"),
    /credentials_forbidden/,
  );
  const ok = assertApprovedDeliveryWebhookUrl("https://hooks.zapier.com/hooks/catch/123/abc");
  assert.match(ok, /^https:\/\/hooks\.zapier\.com\//);
});

test("misconfigured webhook URL does not count as delivery configured", () => {
  const prevUrl = process.env.NOVA_GROWTH_OUTREACH_DELIVERY_WEBHOOK_URL;
  const prevKey = process.env.NOVA_GROWTH_SENDGRID_API_KEY;
  const prevAuth = process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED;
  delete process.env.NOVA_GROWTH_SENDGRID_API_KEY;
  process.env.NOVA_GROWTH_OUTREACH_DELIVERY_WEBHOOK_URL = "https://169.254.169.254/latest/meta-data";
  process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED = "true";
  try {
    assert.equal(outreachDeliveryConfigured(), false);
  } finally {
    if (prevUrl !== undefined) process.env.NOVA_GROWTH_OUTREACH_DELIVERY_WEBHOOK_URL = prevUrl;
    else delete process.env.NOVA_GROWTH_OUTREACH_DELIVERY_WEBHOOK_URL;
    if (prevKey !== undefined) process.env.NOVA_GROWTH_SENDGRID_API_KEY = prevKey;
    else delete process.env.NOVA_GROWTH_SENDGRID_API_KEY;
    if (prevAuth !== undefined) process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED = prevAuth;
    else delete process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED;
  }
});

test("deliverOutreachDraft uses is_synthetic and persists durable delivery receipt", async () => {
  const prevAuth = process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED;
  const prevKey = process.env.NOVA_GROWTH_SENDGRID_API_KEY;
  const prevAuto = process.env.NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED;
  const prevKill = process.env.NOVA_GROWTH_OUTREACH_KILL_SWITCH;
  const prevFetch = globalThis.fetch;

  process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED = "true";
  process.env.NOVA_GROWTH_SENDGRID_API_KEY = "SG.unit_test_key";
  delete process.env.NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED;
  delete process.env.NOVA_GROWTH_OUTREACH_KILL_SWITCH;

  let sendgridCalls = 0;
  globalThis.fetch = async (url) => {
    assert.equal(String(url), "https://api.sendgrid.com/v3/mail/send");
    sendgridCalls += 1;
    return {
      ok: true,
      status: 202,
      headers: { get: (name) => (name.toLowerCase() === "x-message-id" ? "sg_unit_msg_1" : null) },
      text: async () => "",
      json: async () => ({}),
    };
  };

  try {
    const person = identity(`deliver_${Date.now()}`);
    const account = await ensureAccount(person);
    const leadId = `lead_${Date.now()}`;
    await sql(
      `insert into pilot_leads
        (id, org_id, name, email, company, lead_state, source, is_synthetic, do_not_contact)
       values ($1,$2,$3,$4,$5,'qualified','public_catalog',false,false)`,
      [leadId, account.org_id, "Buyer Co", "buyer@bizco.org", "Buyer Co"],
    );

    const draft = await prepareOutreachDraft(person, {
      contactId: leadId,
      subject: "Growth intro",
      body: "Hello from supervised Growth.",
    });
    assert.equal(draft.delivery, "prepared_not_sent");
    const approved = await approveOutreachDraft(person, { draftId: draft.draft_id });
    assert.equal(approved.status, "owner_approved_ready_to_send");

    const delivered = await deliverOutreachDraft(person, { draftId: draft.draft_id });
    assert.equal(delivered.delivery, "sent");
    assert.equal(delivered.customer_contacted, true);
    assert.equal(delivered.provider, "sendgrid");
    assert.equal(delivered.reference, "sg_unit_msg_1");
    assert.equal(sendgridCalls, 1);

    const rows = await sql(
      `select status, delivery_status, delivery_provider, delivery_reference, delivered_at
       from pilot_outreach_drafts where org_id=$1 and id=$2`,
      [account.org_id, draft.draft_id],
    );
    assert.equal(rows[0].status, "sent");
    assert.equal(rows[0].delivery_status, "sent");
    assert.equal(rows[0].delivery_provider, "sendgrid");
    assert.equal(rows[0].delivery_reference, "sg_unit_msg_1");
    assert.ok(rows[0].delivered_at);

    const dup = await deliverOutreachDraft(person, { draftId: draft.draft_id });
    assert.equal(dup.duplicate, true);
    assert.equal(sendgridCalls, 1);
  } finally {
    globalThis.fetch = prevFetch;
    if (prevAuth !== undefined) process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED = prevAuth;
    else delete process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED;
    if (prevKey !== undefined) process.env.NOVA_GROWTH_SENDGRID_API_KEY = prevKey;
    else delete process.env.NOVA_GROWTH_SENDGRID_API_KEY;
    if (prevAuto !== undefined) process.env.NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED = prevAuto;
    else delete process.env.NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED;
    if (prevKill !== undefined) process.env.NOVA_GROWTH_OUTREACH_KILL_SWITCH = prevKill;
    else delete process.env.NOVA_GROWTH_OUTREACH_KILL_SWITCH;
  }
});

test("deliverOwnerApprovedMessage rejects private webhook destinations", async () => {
  const prevAuth = process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED;
  const prevKey = process.env.NOVA_GROWTH_SENDGRID_API_KEY;
  const prevUrl = process.env.NOVA_GROWTH_OUTREACH_DELIVERY_WEBHOOK_URL;
  process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED = "true";
  delete process.env.NOVA_GROWTH_SENDGRID_API_KEY;
  process.env.NOVA_GROWTH_OUTREACH_DELIVERY_WEBHOOK_URL = "https://10.0.0.8/hook";
  try {
    const blocked = await deliverOwnerApprovedMessage({
      to: "buyer@bizco.org",
      subject: "Hi",
      body: "Body",
      draftId: "draft_x",
      orgId: "org_x",
    });
    assert.equal(blocked.ok, false);
    assert.equal(blocked.reason, "delivery_provider_missing");
  } finally {
    if (prevAuth !== undefined) process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED = prevAuth;
    else delete process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED;
    if (prevKey !== undefined) process.env.NOVA_GROWTH_SENDGRID_API_KEY = prevKey;
    else delete process.env.NOVA_GROWTH_SENDGRID_API_KEY;
    if (prevUrl !== undefined) process.env.NOVA_GROWTH_OUTREACH_DELIVERY_WEBHOOK_URL = prevUrl;
    else delete process.env.NOVA_GROWTH_OUTREACH_DELIVERY_WEBHOOK_URL;
  }
});
