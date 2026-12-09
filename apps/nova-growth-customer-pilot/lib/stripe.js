import crypto from "node:crypto";

export const OFFER_PRICES = Object.freeze({
  growth_website_audit_49: 4900,
  growth_monthly_marketing_99: 9900,
});

const cache = globalThis;

function fakeStore() {
  cache.growthFakeSessions ??= new Map();
  return cache.growthFakeSessions;
}

export function isKnownOffer(offerId) {
  return Object.prototype.hasOwnProperty.call(OFFER_PRICES, offerId);
}

export function stripeSecretConfigured() {
  const secret = (process.env.STRIPE_SECRET_KEY || process.env.NOVA_GROWTH_STRIPE_SECRET_KEY || "").trim();
  if (!secret) return { mode: "fake", ready: true };
  if (secret.startsWith("sk_live_") || secret.startsWith("rk_live_")) {
    return { mode: "live_blocked", ready: false };
  }
  if (secret.startsWith("sk_test_")) {
    return { mode: "test_env_bound", ready: true, usesFakeTransport: true };
  }
  return { mode: "unknown", ready: false };
}

/** Fail closed: no hardcoded webhook secret ships with the app. */
export function webhookSecret() {
  return (process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET || process.env.STRIPE_WEBHOOK_SECRET || "").trim();
}

export function webhookConfigured() {
  return webhookSecret().length > 0;
}

export function createTestCheckoutSession({ offerId, orgId, requestId, successUrl, cancelUrl }) {
  const gate = stripeSecretConfigured();
  if (!gate.ready || gate.mode === "live_blocked") {
    throw new Error("Stripe LIVE keys are hard-disabled for Growth pilot");
  }
  if (!isKnownOffer(offerId)) throw new Error("Unknown offer");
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
