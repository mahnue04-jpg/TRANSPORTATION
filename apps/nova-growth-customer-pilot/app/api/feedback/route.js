import { readJson, withIdentity } from "../../../lib/http.js";
import { saveFeedback } from "../../../lib/pilot-store.js";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return saveFeedback(identity, {
      contactId: body.contact_id,
      score: body.score,
      comment: body.comment,
      repeatIntent: body.repeat_service_intent === true,
    });
  });
}
