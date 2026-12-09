import { withIdentity } from "../../../../lib/http.js";
import { verifyUnattendedSubscriptionLifecycle } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

/** Verify unattended cron commerce + subscription lifecycle without new purchases. */
export async function POST(request) {
  return withIdentity(request, async (identity) => verifyUnattendedSubscriptionLifecycle(identity));
}
