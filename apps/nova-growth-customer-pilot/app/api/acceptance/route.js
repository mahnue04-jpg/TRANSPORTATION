import { readJson, withIdentity } from "../../../lib/http.js";
import { storeAcceptance } from "../../../lib/pilot-store.js";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return storeAcceptance(identity, {
      offerId: body.offer_id,
      evidenceKey: body.evidence_key,
      scorecard: body.scorecard || {},
    });
  });
}
