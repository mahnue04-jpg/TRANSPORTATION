import { readJson, withIdentity } from "../../../../lib/http.js";
import { verifyExistingSubscriptionLifecycle } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

/** Verify existing $99 TEST subscription lifecycle without another purchase. */
export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return verifyExistingSubscriptionLifecycle(identity, {
      sessionId: body?.session_id || null,
      subscriptionId: body?.subscription_id || null,
    });
  });
}
