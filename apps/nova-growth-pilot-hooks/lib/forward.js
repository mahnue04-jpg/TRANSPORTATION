const DEFAULT_ORIGIN = "https://nova-growth-pilot.apps.grok.bot";
const MAX_BYTES = 16_384;

export function pilotOrigin() {
  return (process.env.NOVA_GROWTH_PILOT_ORIGIN || DEFAULT_ORIGIN).replace(/\/+$/, "");
}

export function gateToken() {
  return (process.env.NOVA_GROWTH_APP_GATE_TOKEN || "").trim();
}

/**
 * Forward a machine request into the private pilot app.
 * Auth to the private host is x-cursor-app-token (Cursor API key).
 * Stripe signature / cron secret headers are preserved for in-app verification.
 */
export async function forwardToPilot(request, path) {
  const token = gateToken();
  if (!token) {
    return Response.json(
      { error: "gate_token_not_configured", hint: "Bind NOVA_GROWTH_APP_GATE_TOKEN (Cursor API key)" },
      { status: 503 },
    );
  }

  const contentLength = Number(request.headers.get("content-length") || 0);
  if (Number.isFinite(contentLength) && contentLength > MAX_BYTES) {
    return Response.json({ error: "request_body_too_large" }, { status: 413 });
  }

  const method = request.method.toUpperCase();
  let body;
  if (method !== "GET" && method !== "HEAD") {
    const buf = Buffer.from(await request.arrayBuffer());
    if (buf.byteLength > MAX_BYTES) {
      return Response.json({ error: "request_body_too_large" }, { status: 413 });
    }
    body = buf;
  }

  const headers = {
    "x-cursor-app-token": token,
  };
  const contentType = request.headers.get("content-type");
  if (contentType) headers["content-type"] = contentType;
  const stripeSig = request.headers.get("stripe-signature");
  if (stripeSig) headers["stripe-signature"] = stripeSig;
  const cronSecret = request.headers.get("x-cron-secret");
  if (cronSecret) headers["x-cron-secret"] = cronSecret;
  const authorization = request.headers.get("authorization");
  if (authorization) headers.authorization = authorization;
  const vercelCron = request.headers.get("x-vercel-cron");
  if (vercelCron) headers["x-vercel-cron"] = vercelCron;

  const upstream = await fetch(`${pilotOrigin()}${path}`, {
    method,
    headers,
    body: body && body.byteLength ? body : undefined,
    redirect: "manual",
  });

  const responseHeaders = {
    "cache-control": "no-store",
  };
  const upstreamType = upstream.headers.get("content-type");
  if (upstreamType) responseHeaders["content-type"] = upstreamType;

  const payload = Buffer.from(await upstream.arrayBuffer());
  return new Response(payload, { status: upstream.status, headers: responseHeaders });
}
