import { withIdentity } from "../../../../lib/http.js";
import { correctFictionalLeadRecords } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

/** Correct Jordan Demo / fictional leads mislabeled as genuine. */
export async function POST(request) {
  return withIdentity(request, async (identity) => correctFictionalLeadRecords(identity));
}
