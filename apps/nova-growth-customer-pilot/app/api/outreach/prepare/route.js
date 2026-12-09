import { readJson, withIdentity } from "../../../../lib/http.js";
import { prepareOutreachDraft } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return prepareOutreachDraft(identity, {
      contactId: body?.contact_id,
      subject: body?.subject,
      body: body?.body,
    });
  });
}
