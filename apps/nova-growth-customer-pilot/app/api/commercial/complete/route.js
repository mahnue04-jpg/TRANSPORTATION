import { withIdentity } from "../../../../lib/http.js";
import { completeCommercialVerification } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

/** One-click commercial verification pack (no new purchases). */
export async function POST(request) {
  return withIdentity(request, async (identity) => completeCommercialVerification(identity));
}
