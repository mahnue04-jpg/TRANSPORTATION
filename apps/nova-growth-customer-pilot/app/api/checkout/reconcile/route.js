import { readJson, withBuyerIdentity } from "../../../../lib/http.js";
import { reconcileCheckout, reconcilePendingCheckouts } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

/**
 * Person-gated Stripe TEST reconciliation. Replaces unreachable private-host webhooks
 * for supervised fulfillment: retrieve session with sk_test_, validate, durably mark paid.
 */
export async function POST(request) {
  return withBuyerIdentity(request, async (identity) => {
    const body = await readJson(request);
    if (body?.session_id) {
      return reconcileCheckout(identity, { sessionId: body.session_id });
    }
    if (Array.isArray(body?.session_ids)) {
      return reconcilePendingCheckouts(identity, { sessionIds: body.session_ids });
    }
    return reconcilePendingCheckouts(identity);
  });
}
