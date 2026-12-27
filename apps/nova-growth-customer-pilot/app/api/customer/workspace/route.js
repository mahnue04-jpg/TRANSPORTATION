import { customerWorkspace } from "../../../../lib/customer-auth.js";
import { withBuyerIdentity } from "../../../../lib/http.js";

export const dynamic = "force-dynamic";

export async function GET(request) {
  return withBuyerIdentity(request, (identity) => customerWorkspace(identity));
}
