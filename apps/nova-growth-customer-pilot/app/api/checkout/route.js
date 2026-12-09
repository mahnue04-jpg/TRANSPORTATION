import { resolveCheckoutReturnUrl } from "../../../lib/checkout-urls.js";
import { readJson, withIdentity } from "../../../lib/http.js";
import { createCheckout } from "../../../lib/pilot-store.js";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return createCheckout(identity, {
      offerId: body.offer_id,
      successUrl: resolveCheckoutReturnUrl(body.success_url, "checkout=success"),
      cancelUrl: resolveCheckoutReturnUrl(body.cancel_url, "checkout=cancel"),
    });
  });
}
