import assert from "node:assert/strict";
import test from "node:test";
import {
  classifyStripeSecretPrefix,
  liveBillingAuthorized,
  liveSecretKeyPrefixClass,
  OFFER_LIVE_PRICE_IDS,
  OFFER_LIVE_PRODUCT_IDS,
  stripeLiveSecretKey,
  stripeSecretConfigured,
  createTestCheckoutSession,
  verifyIncomingWebhook,
  signTestWebhook,
  verifyLiveOfferPrices,
  webhookConfigured,
} from "../lib/stripe.js";
import { listCommercialProducts } from "../lib/commercial-products.js";
import {
  outreachDeliveryAuthorized,
  killSwitchEngaged,
  deliverOwnerApprovedMessage,
} from "../lib/outreach-delivery.js";

test("owner-verified LIVE price IDs are pinned", () => {
  assert.equal(OFFER_LIVE_PRICE_IDS.growth_website_audit_49, "price_1Ukx9cBCDlIbm4gm4mUTrumi");
  assert.equal(OFFER_LIVE_PRICE_IDS.growth_monthly_marketing_99, "price_1UkxAABCDlIbm4gmzA065cYd");
  assert.equal(OFFER_LIVE_PRODUCT_IDS.growth_website_audit_49, "prod_AmicorGrowthAudit49");
  assert.equal(OFFER_LIVE_PRODUCT_IDS.growth_monthly_marketing_99, "prod_AmicorGrowthMarketing99");
});

test("LIVE secret prefix classifier accepts sk_live_/rk_live_ only", () => {
  assert.deepEqual(classifyStripeSecretPrefix("sk_live_abc"), {
    kind: "sk_live",
    live_api_usable: true,
  });
  assert.deepEqual(classifyStripeSecretPrefix("rk_live_abc"), {
    kind: "rk_live",
    live_api_usable: true,
  });
  assert.equal(classifyStripeSecretPrefix("mk_live_abc").kind, "mk_invalid");
  assert.equal(classifyStripeSecretPrefix("mk_live_abc").live_api_usable, false);
  assert.equal(classifyStripeSecretPrefix("pk_live_abc").live_api_usable, false);
});

test("dedicated mk_ LIVE secret is rejected without calling Stripe", async () => {
  const prevAuth = process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED;
  const prevLive = process.env.NOVA_GROWTH_STRIPE_LIVE_SECRET_KEY;
  const prevShared = process.env.STRIPE_SECRET_KEY;
  process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED = "true";
  process.env.NOVA_GROWTH_STRIPE_LIVE_SECRET_KEY = "mk_invalid_not_a_stripe_secret";
  delete process.env.STRIPE_SECRET_KEY;
  try {
    assert.equal(stripeLiveSecretKey(), "");
    assert.equal(liveSecretKeyPrefixClass().kind, "mk_invalid");
    const verify = await verifyLiveOfferPrices();
    assert.equal(verify.ok, false);
    assert.equal(verify.reason, "live_secret_invalid_prefix:mk_invalid");
    assert.equal(verify.live_secret_key_kind, "mk_invalid");
  } finally {
    if (prevAuth !== undefined) process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED = prevAuth;
    else delete process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED;
    if (prevLive !== undefined) process.env.NOVA_GROWTH_STRIPE_LIVE_SECRET_KEY = prevLive;
    else delete process.env.NOVA_GROWTH_STRIPE_LIVE_SECRET_KEY;
    if (prevShared !== undefined) process.env.STRIPE_SECRET_KEY = prevShared;
    else delete process.env.STRIPE_SECRET_KEY;
  }
});

test("LIVE remains blocked without authorization flag", async () => {
  const prevAuth = process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED;
  const prevKey = process.env.STRIPE_SECRET_KEY;
  delete process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED;
  process.env.STRIPE_SECRET_KEY = "sk_live_unit_test_blocked";
  try {
    assert.equal(liveBillingAuthorized(), false);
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
    if (prevAuth !== undefined) process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED = prevAuth;
    else delete process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED;
    if (prevKey !== undefined) process.env.STRIPE_SECRET_KEY = prevKey;
    else delete process.env.STRIPE_SECRET_KEY;
  }
});

test("LIVE authorization unlocks catalog flags without auto-outreach", () => {
  const prev = process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED;
  process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED = "true";
  try {
    assert.equal(liveBillingAuthorized(), true);
    const catalog = listCommercialProducts();
    assert.equal(catalog.stripe_live_authorized, true);
    assert.equal(catalog.billing_authorized, true);
    assert.equal(catalog.products[0].stripe_live_price_id, OFFER_LIVE_PRICE_IDS.growth_website_audit_49);
  } finally {
    if (prev !== undefined) process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED = prev;
    else delete process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED;
  }
});

test("controlled outreach requires delivery auth and stays non-automatic", async () => {
  const prevAuth = process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED;
  const prevKill = process.env.NOVA_GROWTH_OUTREACH_KILL_SWITCH;
  const prevAuto = process.env.NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED;
  const prevKey = process.env.NOVA_GROWTH_SENDGRID_API_KEY;
  delete process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED;
  delete process.env.NOVA_GROWTH_OUTREACH_KILL_SWITCH;
  delete process.env.NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED;
  delete process.env.NOVA_GROWTH_SENDGRID_API_KEY;
  try {
    assert.equal(outreachDeliveryAuthorized(), false);
    const blocked = await deliverOwnerApprovedMessage({
      to: "buyer@bizco.org",
      subject: "Hello",
      body: "Body",
      draftId: "draft_1",
      orgId: "org_1",
    });
    assert.equal(blocked.ok, false);
    assert.equal(blocked.reason, "delivery_not_authorized");

    process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED = "true";
    const missing = await deliverOwnerApprovedMessage({
      to: "buyer@bizco.org",
      subject: "Hello",
      body: "Body",
      draftId: "draft_1",
      orgId: "org_1",
    });
    assert.equal(missing.reason, "delivery_provider_missing");

    process.env.NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED = "true";
    process.env.NOVA_GROWTH_SENDGRID_API_KEY = "SG.unit";
    const autoBlocked = await deliverOwnerApprovedMessage({
      to: "buyer@bizco.org",
      subject: "Hello",
      body: "Body",
      draftId: "draft_1",
      orgId: "org_1",
    });
    assert.equal(autoBlocked.reason, "automatic_outreach_must_remain_disabled");

    delete process.env.NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED;
    process.env.NOVA_GROWTH_OUTREACH_KILL_SWITCH = "true";
    assert.equal(killSwitchEngaged(), true);
    const killed = await deliverOwnerApprovedMessage({
      to: "buyer@bizco.org",
      subject: "Hello",
      body: "Body",
      draftId: "draft_1",
      orgId: "org_1",
    });
    assert.equal(killed.reason, "kill_switch");
  } finally {
    if (prevAuth !== undefined) process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED = prevAuth;
    else delete process.env.NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED;
    if (prevKill !== undefined) process.env.NOVA_GROWTH_OUTREACH_KILL_SWITCH = prevKill;
    else delete process.env.NOVA_GROWTH_OUTREACH_KILL_SWITCH;
    if (prevAuto !== undefined) process.env.NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED = prevAuto;
    else delete process.env.NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED;
    if (prevKey !== undefined) process.env.NOVA_GROWTH_SENDGRID_API_KEY = prevKey;
    else delete process.env.NOVA_GROWTH_SENDGRID_API_KEY;
  }
});

test("LIVE webhook signature verifies when authorized", () => {
  const prevAuth = process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED;
  const prevLive = process.env.NOVA_GROWTH_STRIPE_LIVE_WEBHOOK_SECRET;
  const prevTest = process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET;
  process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED = "true";
  const secret = "whsec_live_unit_test";
  process.env.NOVA_GROWTH_STRIPE_LIVE_WEBHOOK_SECRET = secret;
  process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET = "whsec_test_must_not_accept_live";
  try {
    const payload = Buffer.from(JSON.stringify({ livemode: true, type: "checkout.session.completed" }));
    const sig = signTestWebhook(payload, secret);
    const ok = verifyIncomingWebhook(payload, sig, { livemode: true });
    assert.equal(ok.ok, true);
    assert.equal(ok.mode, "LIVE");
    assert.equal(webhookConfigured(), true);

    // TEST signing secret must never validate livemode events.
    const testSigned = signTestWebhook(payload, process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET);
    const rejected = verifyIncomingWebhook(payload, testSigned, { livemode: true });
    assert.equal(rejected.ok, false);

    delete process.env.NOVA_GROWTH_STRIPE_LIVE_WEBHOOK_SECRET;
    const missingLive = verifyIncomingWebhook(payload, sig, { livemode: true });
    assert.equal(missingLive.ok, false);
  } finally {
    if (prevAuth !== undefined) process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED = prevAuth;
    else delete process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED;
    if (prevLive !== undefined) process.env.NOVA_GROWTH_STRIPE_LIVE_WEBHOOK_SECRET = prevLive;
    else delete process.env.NOVA_GROWTH_STRIPE_LIVE_WEBHOOK_SECRET;
    if (prevTest !== undefined) process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET = prevTest;
    else delete process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET;
  }
});
