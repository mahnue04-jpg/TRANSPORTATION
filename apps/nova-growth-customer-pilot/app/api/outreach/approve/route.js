import { readJson, withIdentity } from "../../../../lib/http.js";
import { approveOutreachDraft } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return approveOutreachDraft(identity, { draftId: body?.draft_id });
  });
}
