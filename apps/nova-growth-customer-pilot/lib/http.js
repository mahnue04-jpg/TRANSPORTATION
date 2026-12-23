import { requireIdentity } from "../cursor/identity.js";
import { identityFromGrowthSession } from "./customer-auth.js";
import { toClientError } from "./errors.js";

async function resolveGrowthIdentity(request) {
  let sessionIdentity = null;
  try {
    sessionIdentity = await identityFromGrowthSession(request);
  } catch {
    sessionIdentity = null;
  }
  const grok = await requireIdentity(request);
  // A verified Grok Build person/key wins on private or team hosts.
  // Simulated local viewers must not override a real Growth session cookie.
  if (!(grok instanceof Response) && !grok.simulated) {
    return {
      ...grok,
      growth_role: grok.growth_role || "owner",
      auth_source: grok.auth_source || "grok",
    };
  }
  if (sessionIdentity) return sessionIdentity;
  if (!(grok instanceof Response)) {
    return {
      ...grok,
      growth_role: grok.growth_role || "owner",
      auth_source: grok.simulated ? "dev" : grok.auth_source || "grok",
    };
  }
  return grok;
}

async function runHandler(handler, identity, request) {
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

export async function withIdentity(request, handler) {
  const identity = await resolveGrowthIdentity(request);
  if (identity instanceof Response) return identity;
  // Admit Cursor/Grok Build API keys (x-cursor-app-token). The host gate
  // already checked the key; rejecting kind=key blocked Grok Bot and scripts.
  if (identity.growth_role === "customer") {
    return Response.json(
      { error: "owner_workspace_required" },
      { status: 403, headers: { "cache-control": "private, no-store" } },
    );
  }
  return runHandler(handler, identity, request);
}

export async function withBuyerIdentity(request, handler) {
  const identity = await resolveGrowthIdentity(request);
  if (identity instanceof Response) return identity;
  if (identity.growth_role !== "owner" && identity.growth_role !== "customer") {
    return Response.json(
      { error: "unauthorized" },
      { status: 401, headers: { "cache-control": "private, no-store" } },
    );
  }
  return runHandler(handler, identity, request);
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
