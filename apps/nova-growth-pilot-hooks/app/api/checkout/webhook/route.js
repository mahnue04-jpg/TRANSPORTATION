import { forwardToPilot } from "../../../../lib/forward.js";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

/** Public Stripe ingress → private pilot webhook (signature verified upstream). */
export async function POST(request) {
  return forwardToPilot(request, "/api/checkout/webhook");
}
