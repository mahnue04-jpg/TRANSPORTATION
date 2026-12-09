import crypto from "node:crypto";
import Stripe from "stripe";

export const OFFER_PRICES = Object.freeze({
  growth_website_audit_49: 4900,
  growth_monthly_marketing_99: 9900,
});

const OFFER_LABELS = Object.freeze({
  growth_website_audit_49: "Nova Growth website audit (TEST $49)",
  growth_monthly_marketing_99: "Nova Growth monthly marketing (TEST $99)",
});

const cache = globalThis;

function fakeStore() {
  cache.growthFakeSessions ??= new Map();
  return cache.growthFakeSessions;
}

export function isKnownOffer(offerId) {
  return Object.prototype.hasOwnProperty.call(OFFER_PRICES, offerId);
}

export function stripeSecretKey() {
  return (process.env.STRIPE_SECRET_KEY || process.env.NOVA_GROWTH_STRIPE_SECRET_KEY || "").trim();
}

export function stripeSecretConfigured() {
  const secret = stripeSecretKey();
  if (!secret) return { mode: "fake", ready: true, usesFakeTransport: true };
  if (secret.startsWith("sk_live_") || secret.startsWith("rk_live_")) {
    return { mode: "live_blocked", ready: false, usesFakeTransport: false };
  }
  if (secret.startsWith("sk_test_")) {
    return { mode: "test_env_bound", ready: true, usesFakeTransport: false };
  }
  return { mode: "unknown", ready: false, usesFakeTransport: false };
}

/** Fail closed: no hardcoded webhook secret ships with the app. */
export function webhookSecret() {
  return (process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET || process.env.STRIPE_WEBHOOK_SECRET || "").trim();
}

export function webhookConfigured() {
  return webhookSecret().length > 0;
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
  if (!gate.ready || gate.mode === "live_blocked") {
    throw new Error("Stripe LIVE keys are hard-disabled for Growth pilot");
  }
  if (!isKnownOffer(offerId)) throw new Error("Unknown offer");

  if (gate.mode !== "test_env_bound") {
    return fakeSession({ offerId, orgId, requestId, successUrl, cancelUrl });
  }

  const stripe = new Stripe(stripeSecretKey(), {
    apiVersion: "2025-02-24.acacia",
  });
  const mode = offerId === "growth_monthly_marketing_99" ? "subscription" : "payment";
  const lineItem =
    mode === "payment"
      ? {
          price_data: {
            currency: "usd",
            unit_amount: OFFER_PRICES[offerId],
            product_data: { name: OFFER_LABELS[offerId] },
          },
          quantity: 1,
        }
      : {
          price_data: {
            currency: "usd",
            unit_amount: OFFER_PRICES[offerId],
            recurring: { interval: "month" },
            product_data: { name: OFFER_LABELS[offerId] },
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
    throw new Error("Stripe LIVE sessions are hard-disabled for Growth pilot");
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

export function signTestWebhook(payload, secret, timestamp = Math.floor(Date.now() / 1000)) {
  if (!secret) throw new Error("Webhook secret required");
  const signed = Buffer.concat([Buffer.from(`${timestamp}.`, "utf8"), Buffer.from(payload)]);
  const digest = crypto.createHmac("sha256", secret).update(signed).digest("hex");
  return `t=${timestamp},v1=${digest}`;
}

export function verifyTestWebhook(payload, sigHeader, secret = webhookSecret()) {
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
    return crypto.timingSafeEqual(expected, provided);
  });
}

function requireTestStripeClient() {
  const gate = stripeSecretConfigured();
  if (gate.mode === "live_blocked") {
    throw new Error("Stripe LIVE keys are hard-disabled for Growth pilot");
  }
  if (gate.mode !== "test_env_bound") {
    throw new Error("Stripe TEST secret is not bound");
  }
  return new Stripe(stripeSecretKey(), {
    apiVersion: "2025-02-24.acacia",
  });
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
    throw new Error("Stripe LIVE sessions are hard-disabled for Growth pilot");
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
    throw new Error("Stripe LIVE keys are hard-disabled for Growth pilot");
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
    throw new Error("Stripe LIVE sessions are hard-disabled for Growth pilot");
  }
  return { ...session, simulation_only: false, stripe_api_called: true };
}

/** Retrieve a TEST subscription for lifecycle verification. */
export async function retrieveTestSubscription(subscriptionId) {
  if (!subscriptionId || typeof subscriptionId !== "string" || !subscriptionId.startsWith("sub_")) {
    throw new Error("invalid_test_subscription_id");
  }
  const stripe = requireTestStripeClient();
  const sub = await stripe.subscriptions.retrieve(subscriptionId);
  if (sub.livemode === true) {
    throw new Error("Stripe LIVE subscriptions are hard-disabled for Growth pilot");
  }
  return sub;
}

export function assertSubscriptionLifecycle(sub) {
  if (!sub || sub.object !== "subscription") {
    throw Object.assign(new Error("invalid_subscription"), { status: 400, expose: true });
  }
  if (sub.livemode === true) {
    throw Object.assign(new Error("live_stripe_blocked"), { status: 403, expose: true });
  }
  const status = String(sub.status || "");
  return {
    subscriptionId: sub.id,
    status,
    cancelAtPeriodEnd: Boolean(sub.cancel_at_period_end),
    currentPeriodEnd: sub.current_period_end || null,
    verified: ["active", "trialing", "past_due", "canceled", "unpaid"].includes(status),
  };
}

/**
 * Validate a retrieved Stripe session against the local checkout row / offer catalog.
 */
export function assertReconcileSession(session, { offerId, orgId, expectedAmount }) {
  if (!session || session.object !== "checkout.session") {
    throw Object.assign(new Error("invalid_checkout_session"), { status: 400, expose: true });
  }
  if (session.livemode === true) {
    throw Object.assign(new Error("live_stripe_blocked"), { status: 403, expose: true });
  }
  if (!String(session.id || "").startsWith("cs_test_")) {
    throw Object.assign(new Error("invalid_test_checkout_session_id"), { status: 400, expose: true });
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
  if (!Number.isFinite(expected) || Number(session.amount_total) !== expected) {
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
  };
}
