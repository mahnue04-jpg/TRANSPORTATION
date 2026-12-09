import { json, requirePerson } from "../../../../lib/http.js";
import { verifyProspectsAgainstPublicSources } from "../../../../lib/pilot-store.js";

/** Verify genuine prospects against their original permitted public sources. */
export async function POST(request) {
  try {
    const identity = await requirePerson(request);
    const out = await verifyProspectsAgainstPublicSources(identity);
    return json(out);
  } catch (error) {
    return json(
      { error: error?.expose ? error.message : "verify_sources_failed" },
      { status: error?.status || 500 },
    );
  }
}
