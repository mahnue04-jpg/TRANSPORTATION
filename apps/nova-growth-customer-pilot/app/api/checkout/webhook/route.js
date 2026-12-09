import { applyWebhook } from "../../../../lib/pilot-store.js";
import { verifyTestWebhook, webhookConfigured } from "../../../../lib/stripe.js";

export async function POST(request) {
  if (!webhookConfigured()) {
    return Response.json(
      { error: "webhook_not_configured", detail: "NOVA_GROWTH_STRIPE_WEBHOOK_SECRET required" },
      { status: 503 },
    );
  }
  const payload = Buffer.from(await request.arrayBuffer());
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
  const obj = event?.data?.object || {};
  try {
    const result = await applyWebhook(null, {
      sessionId: obj.id,
      eventId: event.id || `evt_${Date.now()}`,
      status: obj.status || "complete",
      paymentStatus: obj.payment_status || "paid",
    });
    return Response.json(result, { headers: { "cache-control": "no-store" } });
  } catch (error) {
    return Response.json(
      { error: error?.message || "webhook_failed" },
      { status: Number(error?.status) || 500 },
    );
  }
}
