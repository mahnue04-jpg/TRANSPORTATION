import { destroyOwnerSession, sessionCookieHeader } from "../../../../lib/owner-session.js";

export const dynamic = "force-dynamic";

function logoutOriginAllowed(request) {
  const site = String(request.headers.get("sec-fetch-site") || "").toLowerCase();
  if (site === "same-origin" || site === "none") return true;
  if (site) return false;
  const origin = request.headers.get("origin");
  if (!origin) return false;
  try {
    return new URL(origin).host === new URL(request.url).host;
  } catch {
    return false;
  }
}

export async function POST(request) {
  if (!logoutOriginAllowed(request)) {
    return Response.json(
      { error: "csrf_rejected" },
      { status: 403, headers: { "cache-control": "private, no-store" } },
    );
  }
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
