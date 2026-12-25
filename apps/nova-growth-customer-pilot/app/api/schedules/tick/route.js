import { readJson, withIdentity } from "../../../../lib/http.js";
import { tickSchedules } from "../../../../lib/pilot-store.js";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return tickSchedules(identity, { force: body.force === true });
  });
}
