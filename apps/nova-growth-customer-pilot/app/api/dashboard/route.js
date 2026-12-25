import { withIdentity } from "../../../lib/http.js";
import { dashboard } from "../../../lib/pilot-store.js";

export async function GET(request) {
  return withIdentity(request, (identity) => dashboard(identity));
}
