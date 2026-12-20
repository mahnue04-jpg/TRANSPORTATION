import { destroyOwnerSession, sessionCookieHeader } from "../../../../lib/owner-session.js";

export const dynamic = "force-dynamic";

export async function POST(request) {
  await destroyOwnerSession(request).catch(() => undefined);
  return Response.json(
    { ok: true },
    {
      headers: {
        "cache-control": "private, no-store",
        "set-cookie": sessionCookieHeader("", request, { clear: true }),
      },
    },
  );
}
