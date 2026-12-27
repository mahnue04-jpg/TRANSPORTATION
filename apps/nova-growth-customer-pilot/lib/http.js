import { getIdentity, requireIdentity } from "../cursor/identity.js";
import { toClientError } from "./errors.js";
import { ownerIdentityFromRequest } from "./owner-session.js";

function requestIsSameOriginOrNone(request) {
  const site = String(request.headers.get("sec-fetch-site") || "").toLowerCase();
  if (site === "same-origin" || site === "none") return true;
  if (site) return false;
  const origin = request.headers.get("origin");
  if (!origin) return request.method === "GET" || request.method === "HEAD";
  try {
    return new URL(origin).host === new URL(request.url).host;
  } catch {
    return false;
  }
}

export async function resolveRequestIdentity(request) {
  const cursorIdentity = await getIdentity(request);
  if (cursorIdentity?.verified) return cursorIdentity;
  const owner = await ownerIdentityFromRequest(request);
  if (owner) return owner;
  return cursorIdentity;
}

export async function withIdentity(request, handler) {
  const identity = await resolveRequestIdentity(request);
  if (!identity?.verified) {
    const denied = await requireIdentity(request);
    if (denied instanceof Response) return denied;
  }
  if (identity?.auth_source === "health_isf_owner_session" && request.method !== "GET" && request.method !== "HEAD") {
    if (!requestIsSameOriginOrNone(request)) {
      return Response.json(
        { error: "csrf_rejected" },
        { status: 403, headers: { "cache-control": "private, no-store" } },
      );
    }
  }
  try {
    const result = await handler(identity, request);
    if (result instanceof Response) return result;
    return Response.json(result, { headers: { "cache-control": "private, no-store" } });
  } catch (error) {
    const { status, error: message } = toClientError(error);
    return Response.json(
      { error: message },
      { status, headers: { "cache-control": "private, no-store" } },
    );
  }
}

const MAX_JSON_BYTES = 16_384;

export async function readJson(request) {
  try {
    const raw = Buffer.from(await request.arrayBuffer());
    if (raw.byteLength > MAX_JSON_BYTES) {
      const { exposeError } = await import("./errors.js");
      throw exposeError("request_body_too_large", 413);
    }
    if (!raw.byteLength) return {};
    return JSON.parse(raw.toString("utf8"));
  } catch (error) {
    if (error?.expose) throw error;
    return {};
  }
}
