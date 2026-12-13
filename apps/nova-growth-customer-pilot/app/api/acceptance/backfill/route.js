import { readJson, withIdentity } from "../../../../lib/http.js";
import { backfillVerifiedAcceptance } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

/** Backfill verified acceptance for paid TEST sessions — no new purchase. */
export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return backfillVerifiedAcceptance(identity, {
      sessionIds: Array.isArray(body?.session_ids) ? body.session_ids : null,
    });
  });
}
