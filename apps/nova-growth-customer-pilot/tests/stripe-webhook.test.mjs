import test from "node:test";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import {
  createTestCheckoutSession,
  isKnownOffer,
  signTestWebhook,
  stripeSecretConfigured,
  verifyTestWebhook,
  webhookConfigured,
  OFFER_PRICES,
} from "../lib/stripe.js";

test("offer prices are separated and own-property checked", () => {
  assert.equal(OFFER_PRICES.growth_website_audit_49, 4900);
  assert.equal(OFFER_PRICES.growth_monthly_marketing_99, 9900);
  assert.equal(isKnownOffer("growth_website_audit_49"), true);
  assert.equal(isKnownOffer("toString"), false);
  assert.equal(isKnownOffer("constructor"), false);
});

test("webhook fails closed without configured secret", () => {
  const prevNova = process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET;
  const prevStripe = process.env.STRIPE_WEBHOOK_SECRET;
  delete process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET;
  delete process.env.STRIPE_WEBHOOK_SECRET;
  try {
    assert.equal(webhookConfigured(), false);
    const payload = Buffer.from(JSON.stringify({ id: "evt_1", livemode: false }));
    assert.equal(verifyTestWebhook(payload, "t=1,v1=deadbeef"), false);
  } finally {
    if (prevNova !== undefined) process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET = prevNova;
    else delete process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET;
    if (prevStripe !== undefined) process.env.STRIPE_WEBHOOK_SECRET = prevStripe;
    else delete process.env.STRIPE_WEBHOOK_SECRET;
  }
});

test("test webhook signature roundtrip with injected secret", () => {
  const secret = `whsec_unit_${crypto.randomBytes(16).toString("hex")}`;
  const payload = Buffer.from(JSON.stringify({ id: "evt_1", livemode: false }));
  const sig = signTestWebhook(payload, secret);
  assert.equal(verifyTestWebhook(payload, sig, secret), true);
  assert.equal(verifyTestWebhook(payload, "t=1,v1=deadbeef", secret), false);
  const ts = Math.floor(Date.now() / 1000);
  assert.equal(verifyTestWebhook(payload, `t=${ts},v1=deadbeef`, secret), false);
  assert.equal(verifyTestWebhook(payload, `t=${ts},v1=${"ab".repeat(80)}`, secret), false);
  assert.equal(verifyTestWebhook(payload, `t=${ts},v1=${"00".repeat(32)}`, secret), false);
});

test("checkout session is TEST FakeStripe when no sk_test bound", async () => {
  const prev = process.env.STRIPE_SECRET_KEY;
  delete process.env.STRIPE_SECRET_KEY;
  delete process.env.NOVA_GROWTH_STRIPE_SECRET_KEY;
  try {
    assert.equal(stripeSecretConfigured().mode, "fake");
    const session = await createTestCheckoutSession({
      offerId: "growth_website_audit_49",
      orgId: "org_test",
      requestId: "req_1",
      successUrl: "https://example.invalid/ok",
      cancelUrl: "https://example.invalid/cancel",
    });
    assert.equal(session.livemode, false);
    assert.equal(session.simulation_only, true);
    assert.equal(session.stripe_api_called, false);
    assert.equal(session.amount_total, 4900);
    assert.match(session.id, /^cs_test_/);
    await assert.rejects(() =>
      createTestCheckoutSession({
        offerId: "toString",
        orgId: "org_test",
        requestId: "req_bad",
        successUrl: "https://example.invalid/ok",
        cancelUrl: "https://example.invalid/cancel",
      }),
    );
  } finally {
    if (prev !== undefined) process.env.STRIPE_SECRET_KEY = prev;
    else delete process.env.STRIPE_SECRET_KEY;
  }
});

test("LIVE Stripe secrets are hard-blocked", async () => {
  const prev = process.env.STRIPE_SECRET_KEY;
  process.env.STRIPE_SECRET_KEY = "sk_live_blocked_unit_test";
  try {
    assert.equal(stripeSecretConfigured().mode, "live_blocked");
    await assert.rejects(
      () =>
        createTestCheckoutSession({
          offerId: "growth_website_audit_49",
          orgId: "org_test",
          requestId: "req_live",
          successUrl: "https://example.invalid/ok",
          cancelUrl: "https://example.invalid/cancel",
        }),
      /LIVE/,
    );
  } finally {
    if (prev !== undefined) process.env.STRIPE_SECRET_KEY = prev;
    else delete process.env.STRIPE_SECRET_KEY;
  }
});

test("webhook route rejects oversized bodies and ignores unknown event types", async () => {
  const prev = process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET;
  const secret = `whsec_unit_${crypto.randomBytes(8).toString("hex")}`;
  process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET = secret;
  try {
    const { POST } = await import("../app/api/checkout/webhook/route.js");
    const oversized = await POST(
      new Request("http://127.0.0.1/api/checkout/webhook", {
        method: "POST",
        headers: { "content-length": "20000", "content-type": "application/json" },
        body: Buffer.alloc(20000),
      }),
    );
    assert.equal(oversized.status, 413);

    const payload = Buffer.from(
      JSON.stringify({
        id: "evt_ignore",
        type: "customer.created",
        livemode: false,
        data: { object: { id: "cs_test_x", object: "checkout.session" } },
      }),
    );
    const sig = signTestWebhook(payload, secret);
    const ignored = await POST(
      new Request("http://127.0.0.1/api/checkout/webhook", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "stripe-signature": sig,
        },
        body: payload,
      }),
    );
    assert.equal(ignored.status, 200);
    const body = await ignored.json();
    assert.equal(body.status, "ignored");
    assert.equal(body.reason, "event_type_not_allowed");
  } finally {
    if (prev !== undefined) process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET = prev;
    else delete process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET;
  }
});
