import { readJson, withIdentity } from "../../../../lib/http.js";
import { discoverPublicProspects } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

/** List or qualify permitted public-directory prospects (consent required to qualify). */
export async function GET(request) {
  return withIdentity(request, async (identity) =>
    discoverPublicProspects(identity, { consent: false, qualify: false }),
  );
}

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return discoverPublicProspects(identity, {
      consent: body?.consent === true,
      prospectIds: Array.isArray(body?.prospect_ids) ? body.prospect_ids : null,
      qualify: body?.qualify === true,
    });
  });
}
