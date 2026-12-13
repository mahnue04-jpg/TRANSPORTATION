import { withIdentity } from "../../../lib/http.js";
import { killSwitch } from "../../../lib/pilot-store.js";

export async function POST(request) {
  return withIdentity(request, (identity) => killSwitch(identity));
}
