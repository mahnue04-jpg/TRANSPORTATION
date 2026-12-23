import { publicSession } from "../../../../lib/customer-auth.js";

export const dynamic = "force-dynamic";

export async function GET(request) {
  const session = await publicSession(request);
  return Response.json(session, { headers: { "cache-control": "private, no-store" } });
}
