import { readJson, withIdentity } from "../../../lib/http.js";
import { runWindow } from "../../../lib/pilot-store.js";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return runWindow(identity, body.window_kind || "prospecting");
  });
}
