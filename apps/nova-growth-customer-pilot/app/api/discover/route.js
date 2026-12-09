import { readJson, withIdentity } from "../../../lib/http.js";
import { discoverLead } from "../../../lib/pilot-store.js";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return discoverLead(identity, {
      name: body.name,
      email: body.email,
      company: body.company,
      consent: body.consent === true,
      source: body.source || "pilot_discovery",
      isSynthetic: body.is_synthetic_demo === true,
    });
  });
}
