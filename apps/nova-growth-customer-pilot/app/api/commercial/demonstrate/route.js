import { withIdentity } from "../../../../lib/http.js";
import { demonstrateCommercialReadiness } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

/** Demonstrate public discovery → qualify → dedupe → outreach prep + enterprise link. */
export async function POST(request) {
  return withIdentity(request, async (identity) => demonstrateCommercialReadiness(identity));
}
