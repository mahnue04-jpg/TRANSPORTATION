import { requireIdentity } from "../cursor/identity.js";
import { toClientError } from "./errors.js";

export async function withIdentity(request, handler) {
  const identity = await requireIdentity(request);
  if (identity instanceof Response) return identity;
  // Admit Cursor/Grok Build API keys (x-cursor-app-token). The host gate
  // already checked the key; rejecting kind=key blocked Grok Bot and scripts.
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
