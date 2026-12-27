import { requireIdentity } from "../../../../cursor/identity.js";
import {
  enforceAuthRateLimit,
  sessionCookieHeader,
  setupOwnerGrowthAccount,
} from "../../../../lib/customer-auth.js";
import { toClientError } from "../../../../lib/errors.js";
import { readJson } from "../../../../lib/http.js";

export const dynamic = "force-dynamic";

export async function POST(request) {
  try {
    enforceAuthRateLimit(request);
    const grokIdentity = await requireIdentity(request);
    if (grokIdentity instanceof Response) return grokIdentity;
    const body = await readJson(request);
    const result = await setupOwnerGrowthAccount({
      email: body.email,
      password: body.password,
      grokIdentity,
    });
    return Response.json(
      {
        authenticated: true,
        role: result.role,
        email: result.email,
        organization_id: result.organization_id,
        stripe_live_authorized: result.stripe_live_authorized,
      },
      {
        headers: {
          "cache-control": "private, no-store",
          "set-cookie": sessionCookieHeader(result.session.token),
        },
      },
    );
  } catch (error) {
    const { status, error: message } = toClientError(error);
    return Response.json({ error: message }, { status, headers: { "cache-control": "private, no-store" } });
  }
}
