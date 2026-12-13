/**
 * Best-effort per-instance rate limit for machine (public_paths) routes.
 * Uses in-process state only — no new infrastructure. Survives warm instances;
 * cold starts reset counters (acceptable for abuse dampening).
 */

const buckets = new Map();

const DEFAULTS = Object.freeze({
  webhook: { limit: 120, windowMs: 60_000 },
  cron: { limit: 30, windowMs: 60_000 },
  "enterprise-sync": { limit: 30, windowMs: 60_000 },
});

export function clientIp(request) {
  const xf = String(request.headers.get("x-forwarded-for") || "")
    .split(",")[0]
    .trim();
  if (xf) return xf.slice(0, 128);
  const real = String(request.headers.get("x-real-ip") || "").trim();
  if (real) return real.slice(0, 128);
  return "unknown";
}

function prune(now) {
  for (const [key, bucket] of buckets) {
    if (!bucket || bucket.resetAt <= now) buckets.delete(key);
  }
  // Hard cap map size under sustained unique-IP flood.
  if (buckets.size > 8_000) {
    const drop = [...buckets.keys()].slice(0, buckets.size - 4_000);
    for (const key of drop) buckets.delete(key);
  }
}

/**
 * @returns {Response|null} 429 Response when limited; null when allowed.
 */
export function enforceMachineRateLimit(request, routeKind) {
  const cfg = DEFAULTS[routeKind] || { limit: 60, windowMs: 60_000 };
  const ip = clientIp(request);
  const key = `${routeKind}:${ip}`;
  const now = Date.now();
  let bucket = buckets.get(key);
  if (!bucket || bucket.resetAt <= now) {
    bucket = { count: 0, resetAt: now + cfg.windowMs };
    buckets.set(key, bucket);
  }
  bucket.count += 1;
  if (buckets.size > 2_000 && bucket.count === 1) prune(now);
  if (bucket.count > cfg.limit) {
    const retryAfter = Math.max(1, Math.ceil((bucket.resetAt - now) / 1000));
    return Response.json(
      {
        error: "rate_limited",
        route: routeKind,
        retry_after_seconds: retryAfter,
      },
      {
        status: 429,
        headers: {
          "cache-control": "no-store",
          "retry-after": String(retryAfter),
        },
      },
    );
  }
  return null;
}

/** Test helper — clear in-process buckets. */
export function resetMachineRateLimitForTests() {
  buckets.clear();
}
