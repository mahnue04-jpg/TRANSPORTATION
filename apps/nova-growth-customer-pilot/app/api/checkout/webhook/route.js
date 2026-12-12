import { toClientError } from "../../../../lib/errors.js";
import { enforceMachineRateLimit } from "../../../../lib/machine-rate-limit.js";
import {
  applySubscriptionWebhook,
  applyWebhook,
} from "../../../../lib/pilot-store.js";
import {
  liveBillingAuthorized,
  verifyIncomingWebhook,
  webhookConfigured,
} from "../../../../lib/stripe.js";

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
const PAYMENT_EVENT_TYPES = new Set([
  "invoice.payment_failed",
  "charge.refunded",
]);

/**
 * Intentionally unauthenticated at the app layer: Stripe POSTs have no Cursor
 * session. Auth is Stripe-Signature + event allowlist. LIVE events require
 * NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED. TEST and LIVE records stay isolated via
 * session id prefix / livemode.
 */
export async function POST(request) {
  const limited = enforceMachineRateLimit(request, "webhook");
  if (limited) return limited;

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

  let preview;
  try {
    preview = JSON.parse(payload.toString("utf8"));
  } catch {
    return Response.json({ error: "invalid_json" }, { status: 400 });
  }

  const livemode = preview?.livemode === true;
  if (livemode && !liveBillingAuthorized()) {
    return Response.json({ error: "live_stripe_blocked" }, { status: 403 });
  }

  const sig = request.headers.get("stripe-signature") || "";
  const verified = verifyIncomingWebhook(payload, sig, { livemode });
  if (!verified.ok) {
    return Response.json({ error: "invalid_signature" }, { status: 400 });
  }

  const event = preview;
  const eventType = String(event?.type || "");
  const obj = event?.data?.object || {};
  const stripeMode = livemode ? "LIVE" : "TEST";

  try {
    if (CHECKOUT_EVENT_TYPES.has(eventType)) {
      if (!obj.id || obj.object !== "checkout.session") {
        return Response.json({ error: "invalid_checkout_session" }, { status: 400 });
      }
      if (livemode && !String(obj.id).startsWith("cs_live_")) {
        return Response.json({ error: "live_session_id_required" }, { status: 400 });
      }
      if (!livemode && !String(obj.id).startsWith("cs_test_")) {
        return Response.json({ error: "test_session_id_required" }, { status: 400 });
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
      return Response.json(
        { ...result, stripe_mode: stripeMode },
        { headers: { "cache-control": "no-store" } },
      );
    }

    if (SUBSCRIPTION_EVENT_TYPES.has(eventType)) {
      if (!obj.id || obj.object !== "subscription") {
        return Response.json({ error: "invalid_subscription" }, { status: 400 });
      }
      const result = await applySubscriptionWebhook({
        subscriptionId: obj.id,
        status: obj.status || (eventType.endsWith("deleted") ? "canceled" : "unknown"),
        eventId: event.id || `evt_${Date.now()}`,
        metadata: { ...(obj.metadata || {}), stripe_mode: stripeMode },
      });
      return Response.json(
        { ...result, stripe_mode: stripeMode },
        { headers: { "cache-control": "no-store" } },
      );
    }

    if (PAYMENT_EVENT_TYPES.has(eventType)) {
      return Response.json(
        {
          status: "recorded",
          type: eventType,
          stripe_mode: stripeMode,
          object_id: obj.id || null,
          note:
            eventType === "invoice.payment_failed"
              ? "Failed payment noted; service access follows subscription status webhooks"
              : "Refund event acknowledged; fulfillment access revoked via subscription/checkout state",
        },
        { status: 200, headers: { "cache-control": "no-store" } },
      );
    }

    return Response.json(
      { status: "ignored", reason: "event_type_not_allowed", type: eventType, stripe_mode: stripeMode },
      { status: 200, headers: { "cache-control": "no-store" } },
    );
  } catch (error) {
    const { status, error: message } = toClientError(error);
    return Response.json({ error: message }, { status });
  }
}
