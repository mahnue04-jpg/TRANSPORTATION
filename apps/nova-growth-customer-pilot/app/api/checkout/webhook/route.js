import { toClientError } from "../../../../lib/errors.js";
import {
  applySubscriptionWebhook,
  applyWebhook,
} from "../../../../lib/pilot-store.js";
import { verifyTestWebhook, webhookConfigured } from "../../../../lib/stripe.js";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const MAX_WEBHOOK_BYTES = 16_384;
const CHECKOUT_EVENT_TYPES = new Set([
  "checkout.session.completed",
  "checkout.session.async_payment_succeeded",
  "checkout.session.expired",
]);
const SUBSCRIPTION_EVENT_TYPES = new Set([
  "customer.subscription.updated",
  "customer.subscription.deleted",
]);

/**
 * Intentionally unauthenticated at the app layer: Stripe POSTs have no Cursor
 * session. Auth is Stripe-Signature + TEST-only + event allowlist. The private
 * app host must list this path in cursor-app.json public_paths.
 */
export async function POST(request) {
  if (!webhookConfigured()) {
    return Response.json({ error: "webhook_not_configured" }, { status: 503 });
  }

  const contentLength = Number(request.headers.get("content-length") || 0);
  if (Number.isFinite(contentLength) && contentLength > MAX_WEBHOOK_BYTES) {
    return Response.json({ error: "request_body_too_large" }, { status: 413 });
  }

  const payload = Buffer.from(await request.arrayBuffer());
  if (payload.byteLength > MAX_WEBHOOK_BYTES) {
    return Response.json({ error: "request_body_too_large" }, { status: 413 });
  }

  const sig = request.headers.get("stripe-signature") || "";
  if (!verifyTestWebhook(payload, sig)) {
    return Response.json({ error: "invalid_signature" }, { status: 400 });
  }

  let event;
  try {
    event = JSON.parse(payload.toString("utf8"));
  } catch {
    return Response.json({ error: "invalid_json" }, { status: 400 });
  }

  if (event?.livemode === true) {
    return Response.json({ error: "live_stripe_blocked" }, { status: 403 });
  }

  const eventType = String(event?.type || "");
  const obj = event?.data?.object || {};

  try {
    if (CHECKOUT_EVENT_TYPES.has(eventType)) {
      if (!obj.id || obj.object !== "checkout.session") {
        return Response.json({ error: "invalid_checkout_session" }, { status: 400 });
      }
      const status =
        eventType === "checkout.session.expired" ? "expired" : obj.status || "complete";
      const paymentStatus =
        eventType === "checkout.session.expired" ? "unpaid" : obj.payment_status || "paid";
      const result = await applyWebhook(null, {
        sessionId: obj.id,
        eventId: event.id || `evt_${Date.now()}`,
        status,
        paymentStatus,
      });
      return Response.json(result, { headers: { "cache-control": "no-store" } });
    }

    if (SUBSCRIPTION_EVENT_TYPES.has(eventType)) {
      if (!obj.id || obj.object !== "subscription") {
        return Response.json({ error: "invalid_subscription" }, { status: 400 });
      }
      const result = await applySubscriptionWebhook({
        subscriptionId: obj.id,
        status: obj.status || (eventType.endsWith("deleted") ? "canceled" : "unknown"),
        eventId: event.id || `evt_${Date.now()}`,
        metadata: obj.metadata || {},
      });
      return Response.json(result, { headers: { "cache-control": "no-store" } });
    }

    return Response.json(
      { status: "ignored", reason: "event_type_not_allowed", type: eventType },
      { status: 200, headers: { "cache-control": "no-store" } },
    );
  } catch (error) {
    const { status, error: message } = toClientError(error);
    return Response.json({ error: message }, { status });
  }
}
