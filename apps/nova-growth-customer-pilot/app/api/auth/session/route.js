import { publicSession } from "../../../../lib/customer-auth.js";
import { toClientError } from "../../../../lib/errors.js";

export const dynamic = "force-dynamic";

export async function GET(request) {
  try {
    const session = await publicSession(request);
    return Response.json(session, { headers: { "cache-control": "private, no-store" } });
  } catch (error) {
    const { status, error: message } = toClientError(error);
    return Response.json({ error: message }, { status, headers: { "cache-control": "private, no-store" } });
  }
}
