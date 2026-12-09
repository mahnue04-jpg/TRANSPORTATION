import { requireIdentity } from "../cursor/identity.js";
import { toClientError } from "./errors.js";

export async function withIdentity(request, handler) {
  const identity = await requireIdentity(request);
  if (identity instanceof Response) return identity;
  if (identity.kind === "key") {
    return Response.json({ error: "person_required" }, { status: 403 });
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

export async function readJson(request) {
  try {
    return await request.json();
  } catch {
    return {};
  }
}
