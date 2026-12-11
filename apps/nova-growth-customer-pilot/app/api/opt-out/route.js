import { readJson, withIdentity } from "../../../lib/http.js";
import { optOut } from "../../../lib/pilot-store.js";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return optOut(identity, body.contact_id);
  });
}
