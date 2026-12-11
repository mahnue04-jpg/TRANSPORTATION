import { withIdentity } from "../../../../lib/http.js";
import { verifyProspectsAgainstPublicSources } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

/** Verify genuine prospects against their original permitted public sources. */
export async function POST(request) {
  return withIdentity(request, async (identity) => verifyProspectsAgainstPublicSources(identity));
}
