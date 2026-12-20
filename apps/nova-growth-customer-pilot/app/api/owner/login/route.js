import { readJson } from "../../../../lib/http.js";
import { loginOwner, sessionCookieHeader } from "../../../../lib/owner-session.js";
import { toClientError } from "../../../../lib/errors.js";

export const dynamic = "force-dynamic";

export async function POST(request) {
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
