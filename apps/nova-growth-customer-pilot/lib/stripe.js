import crypto from "node:crypto";
import Stripe from "stripe";

export const OFFER_PRICES = Object.freeze({
  growth_website_audit_49: 4900,
  growth_monthly_marketing_99: 9900,
});

/** Owner-verified LIVE Stripe Price IDs — do not recreate. */
export const OFFER_LIVE_PRICE_IDS = Object.freeze({
  growth_website_audit_49: "price_1Ukx9cBCDlIbm4gm4mUTrumi",
  growth_monthly_marketing_99: "price_1UkxAABCDlIbm4gmzA065cYd",
});

export const OFFER_LIVE_PRODUCT_IDS = Object.freeze({
  growth_website_audit_49: "prod_AmicorGrowthAudit49",
  growth_monthly_marketing_99: "prod_AmicorGrowthMarketing99",
});

const OFFER_LABELS_TEST = Object.freeze({
  growth_website_audit_49: "Nova Growth website audit (TEST $49)",
  growth_monthly_marketing_99: "Nova Growth monthly marketing (TEST $99)",
});

const OFFER_LABELS_LIVE = Object.freeze({
  growth_website_audit_49: "Nova Growth website audit ($49)",
  growth_monthly_marketing_99: "Nova Growth monthly marketing ($99/month)",
});

const cache = globalThis;

function fakeStore() {
  cache.growthFakeSessions ??= new Map();
  return cache.growthFakeSessions;
}

function envFlag(name) {
  const v = String(process.env[name] || "")
    .trim()
    .toLowerCase();
  return ["1", "true", "yes", "authorized", "live", "on"].includes(v);
}

export function isKnownOffer(offerId) {
  return Object.prototype.hasOwnProperty.call(OFFER_PRICES, offerId);
}

export function liveBillingAuthorized() {
  return envFlag("NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED");
}

/** Payment execution stays off until a separate owner authorization. */
export function paymentExecutionAuthorized() {
  return envFlag("NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED");
}

export function stripeSecretKey() {
  return (process.env.STRIPE_SECRET_KEY || process.env.NOVA_GROWTH_STRIPE_SECRET_KEY || "").trim();
}

/**
 * Classify a Stripe credential by prefix only — never return the secret value.
 * Valid LIVE API secrets are sk_live_ or rk_live_ (restricted).
 */
export function classifyStripeSecretPrefix(raw) {
  const secret = String(raw || "").trim();
  if (!secret) return { kind: "empty", live_api_usable: false };
  if (secret.startsWith("sk_live_")) return { kind: "sk_live", live_api_usable: true };
  if (secret.startsWith("rk_live_")) return { kind: "rk_live", live_api_usable: true };
  if (secret.startsWith("sk_test_")) return { kind: "sk_test", live_api_usable: false };
  if (secret.startsWith("rk_test_")) return { kind: "rk_test", live_api_usable: false };
  if (secret.startsWith("pk_live_") || secret.startsWith("pk_test_")) {
    return { kind: "publishable", live_api_usable: false };
  }
  if (secret.startsWith("whsec_")) return { kind: "webhook_signing", live_api_usable: false };
  if (/^mk[_-]/i.test(secret)) return { kind: "mk_invalid", live_api_usable: false };
  const head = secret.slice(0, Math.min(8, secret.indexOf("_") + 1 || 3));
  return { kind: `other:${head.replace(/[^a-z0-9_]/gi, "") || "unknown"}`, live_api_usable: false };
}

export function stripeLiveSecretKey() {
  const dedicated = (process.env.NOVA_GROWTH_STRIPE_LIVE_SECRET_KEY || "").trim();
  if (dedicated) {
    const classified = classifyStripeSecretPrefix(dedicated);
    // Accept only real LIVE Stripe secret/restricted keys for API calls.
    if (classified.live_api_usable) return dedicated;
    return "";
  }
  const shared = stripeSecretKey();
  if (shared.startsWith("sk_live_") || shared.startsWith("rk_live_")) return shared;
  return "";
}

/** Prefix-only view of the dedicated LIVE App Secret (never the value). */
export function liveSecretKeyPrefixClass() {
  const dedicated = (process.env.NOVA_GROWTH_STRIPE_LIVE_SECRET_KEY || "").trim();
  if (dedicated) return classifyStripeSecretPrefix(dedicated);
  const shared = stripeSecretKey();
  if (shared.startsWith("sk_live_") || shared.startsWith("rk_live_")) {
    return classifyStripeSecretPrefix(shared);
  }
  if (shared) return classifyStripeSecretPrefix(shared);
  return { kind: "empty", live_api_usable: false };
}

export function stripeTestSecretKey() {
  const dedicated = (process.env.NOVA_GROWTH_STRIPE_TEST_SECRET_KEY || "").trim();
  if (dedicated) return dedicated;
  const shared = stripeSecretKey();
  if (shared.startsWith("sk_test_")) return shared;
  return "";
}

export function stripeSecretConfigured() {
  const live = stripeLiveSecretKey();
  const test = stripeTestSecretKey();
  if (live && !liveBillingAuthorized()) {
    return { mode: "live_blocked", ready: false, usesFakeTransport: false };
  }
  if (test) {
    return { mode: "test_env_bound", ready: true, usesFakeTransport: false };
  }
  if (live && liveBillingAuthorized()) {
    // LIVE-only binding: TEST path uses FakeStripe; LIVE path uses live client.
    return { mode: "live_only", ready: true, usesFakeTransport: true };
  }
  if (!live && !test) {
    return { mode: "fake", ready: true, usesFakeTransport: true };
  }
  return { mode: "unknown", ready: false, usesFakeTransport: false };
}

export function liveStripeConfigured() {
  return liveBillingAuthorized() && Boolean(stripeLiveSecretKey());
}

/** Fail closed: no hardcoded webhook secret ships with the app. */
export function webhookSecret() {
  return (process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET || process.env.STRIPE_WEBHOOK_SECRET || "").trim();
}

export function liveWebhookSecret() {
  return (
    process.env.NOVA_GROWTH_STRIPE_LIVE_WEBHOOK_SECRET ||
    process.env.STRIPE_LIVE_WEBHOOK_SECRET ||
    ""
  ).trim();
}

export function webhookConfigured() {
  return webhookSecret().length > 0 || liveWebhookSecret().length > 0;
}

function fakeSession({ offerId, orgId, requestId, successUrl, cancelUrl }) {
  const sessionId = `cs_test_growth_${crypto.randomUUID().replace(/-/g, "").slice(0, 16)}`;
  const session = {
    id: sessionId,
    object: "checkout.session",
    mode: offerId === "growth_monthly_marketing_99" ? "subscription" : "payment",
    status: "open",
    payment_status: "unpaid",
    livemode: false,
    amount_total: OFFER_PRICES[offerId],
    currency: "usd",
    url: `https://checkout.stripe.com/c/pay/${sessionId}`,
    metadata: {
      nova_growth_offer_id: offerId,
      nova_growth_request_id: requestId,
      nova_growth_scope: orgId,
      nova_growth_proposed_price_minor: String(OFFER_PRICES[offerId]),
      stripe_mode: "TEST",
      stripe_live_authorized: "false",
    },
    success_url: successUrl,
    cancel_url: cancelUrl,
    simulation_only: true,
    stripe_api_called: false,
  };
  fakeStore().set(sessionId, session);
  return session;
}

/**
 * Create a TEST checkout session.
 * Uses Stripe Checkout API when sk_test_ is bound; otherwise FakeStripe simulation (no spend).
 */
export async function createTestCheckoutSession({ offerId, orgId, requestId, successUrl, cancelUrl }) {
  const gate = stripeSecretConfigured();
  if (gate.mode === "live_blocked") {
    throw new Error("Stripe LIVE keys are present but NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED is not set");
  }
  if (!gate.ready) {
    throw new Error("Stripe secret is not ready for TEST checkout");
  }
  if (!isKnownOffer(offerId)) throw new Error("Unknown offer");

  if (gate.mode !== "test_env_bound") {
    return fakeSession({ offerId, orgId, requestId, successUrl, cancelUrl });
  }

  const stripe = new Stripe(stripeTestSecretKey(), {
    apiVersion: "2025-02-24.acacia",
  });
  const mode = offerId === "growth_monthly_marketing_99" ? "subscription" : "payment";
  const lineItem =
    mode === "payment"
      ? {
          price_data: {
            currency: "usd",
            unit_amount: OFFER_PRICES[offerId],
            product_data: { name: OFFER_LABELS_TEST[offerId] },
          },
          quantity: 1,
        }
      : {
          price_data: {
            currency: "usd",
            unit_amount: OFFER_PRICES[offerId],
            recurring: { interval: "month" },
            product_data: { name: OFFER_LABELS_TEST[offerId] },
          },
          quantity: 1,
        };

  const session = await stripe.checkout.sessions.create({
    mode,
    line_items: [lineItem],
    success_url: successUrl,
    cancel_url: cancelUrl,
    metadata: {
      nova_growth_offer_id: offerId,
      nova_growth_request_id: requestId,
      nova_growth_scope: orgId,
      nova_growth_proposed_price_minor: String(OFFER_PRICES[offerId]),
      stripe_mode: "TEST",
      stripe_live_authorized: "false",
    },
  });

  if (session.livemode === true) {
    throw new Error("TEST checkout unexpectedly returned a LIVE session");
  }

  return {
    id: session.id,
    object: "checkout.session",
    mode: session.mode,
    status: session.status || "open",
    payment_status: session.payment_status || "unpaid",
    livemode: false,
    amount_total: session.amount_total ?? OFFER_PRICES[offerId],
    currency: session.currency || "usd",
    url: session.url,
    metadata: session.metadata || {},
    success_url: successUrl,
    cancel_url: cancelUrl,
    simulation_only: false,
    stripe_api_called: true,
  };
}

/**
 * Create a LIVE checkout session using owner-approved Price IDs.
 * Requires NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED + live secret. Does not complete payment.
 */
export async function createLiveCheckoutSession({ offerId, orgId, requestId, successUrl, cancelUrl }) {
  if (!liveBillingAuthorized()) {
    throw Object.assign(new Error("live_stripe_not_authorized"), { status: 403, expose: true });
  }
  const liveKey = stripeLiveSecretKey();
  if (!liveKey) {
    throw Object.assign(new Error("live_stripe_secret_missing"), { status: 503, expose: true });
  }
  if (!isKnownOffer(offerId)) throw new Error("Unknown offer");

  const priceId = OFFER_LIVE_PRICE_IDS[offerId];
  if (!priceId) {
    throw Object.assign(new Error("live_price_missing"), { status: 500, expose: true });
  }

  const stripe = new Stripe(liveKey, {
    apiVersion: "2025-02-24.acacia",
  });
  const mode = offerId === "growth_monthly_marketing_99" ? "subscription" : "payment";

  const session = await stripe.checkout.sessions.create({
    mode,
    line_items: [{ price: priceId, quantity: 1 }],
    success_url: successUrl,
    cancel_url: cancelUrl,
    automatic_tax: { enabled: true },
    billing_address_collection: "required",
    customer_creation: mode === "payment" ? "always" : undefined,
    tax_id_collection: { enabled: true },
    metadata: {
      nova_growth_offer_id: offerId,
      nova_growth_request_id: requestId,
      nova_growth_scope: orgId,
      nova_growth_authorized_price_minor: String(OFFER_PRICES[offerId]),
      // Compat alias for existing webhook / fulfillment readers.
      nova_growth_proposed_price_minor: String(OFFER_PRICES[offerId]),
      nova_growth_live_price_id: priceId,
      nova_growth_live_product_id: OFFER_LIVE_PRODUCT_IDS[offerId] || "",
      stripe_mode: "LIVE",
      stripe_live_authorized: "true",
    },
    subscription_data:
      mode === "subscription"
        ? {
            metadata: {
              nova_growth_offer_id: offerId,
              nova_growth_scope: orgId,
              stripe_mode: "LIVE",
            },
          }
        : undefined,
  });

  if (session.livemode !== true) {
    throw Object.assign(new Error("live_session_expected"), { status: 502, expose: true });
  }

  return {
    id: session.id,
    object: "checkout.session",
    mode: session.mode,
    status: session.status || "open",
    payment_status: session.payment_status || "unpaid",
    livemode: true,
    amount_total: session.amount_total ?? OFFER_PRICES[offerId],
    currency: session.currency || "usd",
    url: session.url,
    metadata: session.metadata || {},
    success_url: successUrl,
    cancel_url: cancelUrl,
    simulation_only: false,
    stripe_api_called: true,
    live_price_id: priceId,
    live_product_id: OFFER_LIVE_PRODUCT_IDS[offerId] || "",
    offer_label: OFFER_LABELS_LIVE[offerId],
  };
}

/** Retrieve LIVE price objects for readiness (no charge). */
export async function verifyLiveOfferPrices() {
  if (!liveBillingAuthorized()) {
    return { ok: false, reason: "live_not_authorized", prices: [] };
  }
  const prefix = liveSecretKeyPrefixClass();
  if (!prefix.live_api_usable) {
    return {
      ok: false,
      reason:
        prefix.kind === "empty" ? "live_secret_missing" : `live_secret_invalid_prefix:${prefix.kind}`,
      live_secret_key_kind: prefix.kind,
      prices: [],
    };
  }
  const liveKey = stripeLiveSecretKey();
  if (!liveKey) {
    return {
      ok: false,
      reason: "live_secret_missing",
      live_secret_key_kind: prefix.kind,
      prices: [],
    };
  }
  const stripe = new Stripe(liveKey, { apiVersion: "2025-02-24.acacia" });
  const prices = [];
  for (const [offerId, priceId] of Object.entries(OFFER_LIVE_PRICE_IDS)) {
    const price = await stripe.prices.retrieve(priceId);
    if (price.livemode !== true) {
      return { ok: false, reason: "price_not_livemode", offer_id: offerId, price_id: priceId, prices };
    }
    if (Number(price.unit_amount) !== OFFER_PRICES[offerId]) {
      return {
        ok: false,
        reason: "amount_mismatch",
        offer_id: offerId,
        price_id: priceId,
        expected: OFFER_PRICES[offerId],
        actual: price.unit_amount,
        prices,
      };
    }
    prices.push({
      offer_id: offerId,
      price_id: price.id,
      product_id: typeof price.product === "string" ? price.product : price.product?.id,
      unit_amount: price.unit_amount,
      currency: price.currency,
      recurring: price.recurring || null,
      active: price.active,
      livemode: price.livemode,
    });
  }
  return { ok: true, reason: "verified", prices };
}

export function signTestWebhook(payload, secret, timestamp = Math.floor(Date.now() / 1000)) {
  if (!secret) throw new Error("Webhook secret required");
  const signed = Buffer.concat([Buffer.from(`${timestamp}.`, "utf8"), Buffer.from(payload)]);
  const digest = crypto.createHmac("sha256", secret).update(signed).digest("hex");
  return `t=${timestamp},v1=${digest}`;
}

export function verifyWebhookSignature(payload, sigHeader, secret) {
  if (!secret || !sigHeader) return false;
  const parts = {};
  for (const item of String(sigHeader).split(",")) {
    const idx = item.indexOf("=");
    if (idx < 0) continue;
    const key = item.slice(0, idx).trim();
    const value = item.slice(idx + 1).trim();
    (parts[key] ||= []).push(value);
  }
  const timestamp = parts.t?.[0];
  const signatures = parts.v1 || [];
  if (!timestamp || !signatures.length) return false;
  const ts = Number(timestamp);
  if (!Number.isFinite(ts) || Math.abs(Math.floor(Date.now() / 1000) - ts) > 300) return false;
  const signed = Buffer.concat([Buffer.from(`${timestamp}.`, "utf8"), Buffer.from(payload)]);
  const expected = Buffer.from(crypto.createHmac("sha256", secret).update(signed).digest("hex"));
  return signatures.some((sig) => {
    const provided = Buffer.from(sig);
    if (provided.length !== expected.length) return false;
    return crypto.timingSafeEqual(provided, expected);
  });
}

export function verifyTestWebhook(payload, sigHeader, secret = webhookSecret()) {
  return verifyWebhookSignature(payload, sigHeader, secret);
}

/** Verify TEST or LIVE webhook signature. Returns which mode matched. */
export function verifyIncomingWebhook(payload, sigHeader, { livemode } = {}) {
  const liveSecret = liveWebhookSecret();
  const testSecret = webhookSecret();
  if (livemode === true) {
    // LIVE events require a dedicated LIVE webhook secret — never fall back to TEST whsec.
    if (!liveBillingAuthorized()) return { ok: false, mode: null };
    if (!liveSecret) return { ok: false, mode: null };
    if (verifyWebhookSignature(payload, sigHeader, liveSecret)) {
      return { ok: true, mode: "LIVE" };
    }
    return { ok: false, mode: null };
  }
  if (testSecret && verifyWebhookSignature(payload, sigHeader, testSecret)) {
    return { ok: true, mode: "TEST" };
  }
  return { ok: false, mode: null };
}

function requireTestStripeClient() {
  const gate = stripeSecretConfigured();
  if (gate.mode === "live_blocked") {
    throw new Error("Stripe LIVE keys are present but NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED is not set");
  }
  if (gate.mode !== "test_env_bound") {
    throw new Error("Stripe TEST secret is not bound");
  }
  return new Stripe(stripeTestSecretKey(), {
    apiVersion: "2025-02-24.acacia",
  });
}

function requireLiveStripeClient() {
  if (!liveBillingAuthorized()) {
    throw new Error("live_stripe_not_authorized");
  }
  const key = stripeLiveSecretKey();
  if (!key) throw new Error("live_stripe_secret_missing");
  return new Stripe(key, { apiVersion: "2025-02-24.acacia" });
}

/** Server-side retrieve of a TEST Checkout Session (no LIVE). */
export async function retrieveTestCheckoutSession(sessionId, { expandSubscription = true } = {}) {
  if (!sessionId || typeof sessionId !== "string" || !sessionId.startsWith("cs_test_")) {
    throw new Error("invalid_test_checkout_session_id");
  }
  const gate = stripeSecretConfigured();
  if (gate.mode !== "test_env_bound") {
    const fake = fakeStore().get(sessionId);
    if (!fake) throw new Error("fake_session_not_found");
    return fake;
  }
  const stripe = requireTestStripeClient();
  const expand = expandSubscription ? ["subscription"] : [];
  const session = await stripe.checkout.sessions.retrieve(
    sessionId,
    expand.length ? { expand } : undefined,
  );
  if (session.livemode === true) {
    throw new Error("TEST retrieve unexpectedly returned LIVE session");
  }
  return session;
}

/** Server-side retrieve of a LIVE Checkout Session. */
export async function retrieveLiveCheckoutSession(sessionId, { expandSubscription = true } = {}) {
  if (!sessionId || typeof sessionId !== "string" || !sessionId.startsWith("cs_live_")) {
    throw new Error("invalid_live_checkout_session_id");
  }
  const stripe = requireLiveStripeClient();
  const expand = expandSubscription ? ["subscription"] : [];
  const session = await stripe.checkout.sessions.retrieve(
    sessionId,
    expand.length ? { expand } : undefined,
  );
  if (session.livemode !== true) {
    throw new Error("live_session_expected");
  }
  return session;
}

/** Expire an open TEST Checkout Session (no LIVE; FakeStripe marks local only). */
export async function expireTestCheckoutSession(sessionId) {
  if (!sessionId || typeof sessionId !== "string" || !sessionId.startsWith("cs_test_")) {
    throw new Error("invalid_test_checkout_session_id");
  }
  const gate = stripeSecretConfigured();
  if (gate.mode === "live_blocked") {
    throw new Error("Stripe LIVE keys are present but NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED is not set");
  }
  if (gate.mode !== "test_env_bound") {
    const fake = fakeStore().get(sessionId);
    if (fake) {
      fake.status = "expired";
      fakeStore().set(sessionId, fake);
    }
    return { id: sessionId, status: "expired", simulation_only: true, stripe_api_called: false };
  }
  const stripe = requireTestStripeClient();
  const session = await stripe.checkout.sessions.expire(sessionId);
  if (session.livemode === true) {
    throw new Error("TEST expire unexpectedly returned LIVE session");
  }
  return { ...session, simulation_only: false, stripe_api_called: true };
}

/** Expire an open LIVE Checkout Session without collecting payment. */
export async function expireLiveCheckoutSession(sessionId) {
  if (!sessionId || typeof sessionId !== "string" || !sessionId.startsWith("cs_live_")) {
    throw new Error("invalid_live_checkout_session_id");
  }
  const stripe = requireLiveStripeClient();
  const session = await stripe.checkout.sessions.expire(sessionId);
  return { ...session, simulation_only: false, stripe_api_called: true, customer_charged: false };
}

/** Retrieve a TEST subscription for lifecycle verification. */
export async function retrieveTestSubscription(subscriptionId) {
  if (!subscriptionId || typeof subscriptionId !== "string" || !subscriptionId.startsWith("sub_")) {
    throw new Error("invalid_test_subscription_id");
  }
  const stripe = requireTestStripeClient();
  const sub = await stripe.subscriptions.retrieve(subscriptionId);
  if (sub.livemode === true) {
    throw new Error("TEST subscription retrieve returned LIVE object");
  }
  return sub;
}

/** Retrieve a LIVE subscription for lifecycle verification. */
export async function retrieveLiveSubscription(subscriptionId) {
  if (!subscriptionId || typeof subscriptionId !== "string" || !subscriptionId.startsWith("sub_")) {
    throw new Error("invalid_live_subscription_id");
  }
  const stripe = requireLiveStripeClient();
  const sub = await stripe.subscriptions.retrieve(subscriptionId);
  if (sub.livemode !== true) {
    throw new Error("live_subscription_expected");
  }
  return sub;
}

export function assertSubscriptionLifecycle(sub, { allowLive = false } = {}) {
  if (!sub || sub.object !== "subscription") {
    throw Object.assign(new Error("invalid_subscription"), { status: 400, expose: true });
  }
  if (sub.livemode === true && !(allowLive && liveBillingAuthorized())) {
    throw Object.assign(new Error("live_stripe_blocked"), { status: 403, expose: true });
  }
  const status = String(sub.status || "");
  return {
    subscriptionId: sub.id,
    status,
    cancelAtPeriodEnd: Boolean(sub.cancel_at_period_end),
    currentPeriodEnd: sub.current_period_end || null,
    livemode: Boolean(sub.livemode),
    verified: ["active", "trialing", "past_due", "canceled", "unpaid"].includes(status),
  };
}

/**
 * Validate a retrieved Stripe session against the local checkout row / offer catalog.
 */
export function assertReconcileSession(session, { offerId, orgId, expectedAmount, allowLive = false }) {
  if (!session || session.object !== "checkout.session") {
    throw Object.assign(new Error("invalid_checkout_session"), { status: 400, expose: true });
  }
  const wantsLive = Boolean(session.livemode) || allowLive;
  if (wantsLive) {
    if (!liveBillingAuthorized()) {
      throw Object.assign(new Error("live_stripe_blocked"), { status: 403, expose: true });
    }
    if (!String(session.id || "").startsWith("cs_live_")) {
      throw Object.assign(new Error("invalid_live_checkout_session_id"), { status: 400, expose: true });
    }
  } else {
    if (session.livemode === true) {
      throw Object.assign(new Error("live_stripe_blocked"), { status: 403, expose: true });
    }
    if (!String(session.id || "").startsWith("cs_test_")) {
      throw Object.assign(new Error("invalid_test_checkout_session_id"), { status: 400, expose: true });
    }
  }
  if (session.status !== "complete") {
    throw Object.assign(new Error("checkout_not_complete"), { status: 409, expose: true });
  }
  if (!["paid", "no_payment_required"].includes(String(session.payment_status))) {
    throw Object.assign(new Error("payment_not_paid"), { status: 409, expose: true });
  }
  const currency = String(session.currency || "").toLowerCase();
  if (currency !== "usd") {
    throw Object.assign(new Error("currency_mismatch"), { status: 409, expose: true });
  }
  const meta = session.metadata || {};
  const metaOffer = String(meta.nova_growth_offer_id || "");
  const metaOrg = String(meta.nova_growth_scope || "");
  if (metaOffer && metaOffer !== offerId) {
    throw Object.assign(new Error("offer_mismatch"), { status: 409, expose: true });
  }
  if (metaOrg && metaOrg !== orgId) {
    throw Object.assign(new Error("tenant_mismatch"), { status: 403, expose: true });
  }
  const expected = Number(expectedAmount ?? OFFER_PRICES[offerId]);
  // LIVE automatic tax may increase amount_total above catalog; require catalog floor.
  if (!Number.isFinite(expected)) {
    throw Object.assign(new Error("amount_mismatch"), { status: 409, expose: true });
  }
  if (wantsLive) {
    if (Number(session.amount_total) < expected) {
      throw Object.assign(new Error("amount_mismatch"), { status: 409, expose: true });
    }
  } else if (Number(session.amount_total) !== expected) {
    throw Object.assign(new Error("amount_mismatch"), { status: 409, expose: true });
  }
  const expectedMode = offerId === "growth_monthly_marketing_99" ? "subscription" : "payment";
  if (String(session.mode) !== expectedMode) {
    throw Object.assign(new Error("mode_mismatch"), { status: 409, expose: true });
  }
  let subscriptionStatus = null;
  let subscriptionId = null;
  if (expectedMode === "subscription") {
    const sub = session.subscription;
    if (!sub) {
      throw Object.assign(new Error("subscription_missing"), { status: 409, expose: true });
    }
    if (typeof sub === "string") {
      subscriptionId = sub;
    } else {
      subscriptionId = sub.id || null;
      subscriptionStatus = sub.status || null;
      if (sub.status && !["active", "trialing"].includes(String(sub.status))) {
        throw Object.assign(new Error("subscription_not_active"), { status: 409, expose: true });
      }
    }
  }
  return {
    sessionId: session.id,
    offerId,
    orgId,
    amountTotal: session.amount_total,
    currency,
    mode: session.mode,
    status: session.status,
    paymentStatus: session.payment_status,
    subscriptionId,
    subscriptionStatus,
    livemode: Boolean(session.livemode),
  };
}
