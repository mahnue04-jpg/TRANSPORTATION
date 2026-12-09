import { json, requirePerson } from "../../../../lib/http.js";
import { verifyUnattendedSubscriptionLifecycle } from "../../../../lib/pilot-store.js";

/** Verify unattended cron commerce + subscription lifecycle without new purchases. */
export async function POST(request) {
  try {
    const identity = await requirePerson(request);
    const out = await verifyUnattendedSubscriptionLifecycle(identity);
    return json(out);
  } catch (error) {
    return json(
      { error: error?.expose ? error.message : "unattended_verify_failed" },
      { status: error?.status || 500 },
    );
  }
}