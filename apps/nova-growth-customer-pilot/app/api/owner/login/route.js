import { readJson } from "../../../../lib/http.js";
import { loginOwner, sessionCookieHeader } from "../../../../lib/owner-session.js";
import { toClientError } from "../../../../lib/errors.js";

export const dynamic = "force-dynamic";

function loginOriginAllowed(request) {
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
  if (!loginOriginAllowed(request)) {
    return Response.json(
      { error: "csrf_rejected" },
      { status: 403, headers: { "cache-control": "private, no-store" } },
    );
  }
  try {
    const body = await readJson(request);
    const ip = request.headers.get("x-forwarded-for") || "anon";
    const result = await loginOwner({
      email: body.email,
      password: body.password,
      clientKey: ip,
    });
    const { token, ...safe } = result;
    return Response.json(safe, {
      headers: {
        "cache-control": "private, no-store",
        "set-cookie": sessionCookieHeader(token, request),
      },
    });
  } catch (error) {
    const { status, error: message } = toClientError(error);
    return Response.json({ error: message }, { status, headers: { "cache-control": "private, no-store" } });
  }
}
