import { readJson, withIdentity } from "../../../lib/http.js";
import { createCheckout } from "../../../lib/pilot-store.js";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return createCheckout(identity, {
      offerId: body.offer_id,
      successUrl: body.success_url || "https://nova-growth-pilot.apps.grok.bot/?checkout=success",
      cancelUrl: body.cancel_url || "https://nova-growth-pilot.apps.grok.bot/?checkout=cancel",
    });
  });
}
