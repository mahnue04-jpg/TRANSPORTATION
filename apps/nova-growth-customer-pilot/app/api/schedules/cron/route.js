import { toClientError } from "../../../../lib/errors.js";
import { tickDueSchedulesAllOrgs } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

/**
 * Machine-authenticated schedule tick. No Cursor person session.
 * Requires CRON_SECRET / NOVA_GROWTH_CRON_SECRET via Bearer or x-cron-secret.
 * Host must allow this path in cursor-app.json public_paths.
 */
function cronAuthorized(request) {
  const expected = (process.env.CRON_SECRET || process.env.NOVA_GROWTH_CRON_SECRET || "").trim();
  const auth = request.headers.get("authorization") || "";
  const bearer = auth.startsWith("Bearer ") ? auth.slice(7).trim() : "";
  const headerSecret = request.headers.get("x-cron-secret") || "";
  const vercelCron = request.headers.get("x-vercel-cron") === "1";
  if (expected && (bearer === expected || headerSecret === expected)) return true;
  // Vercel Cron invocations include x-vercel-cron when platform-scheduled.
  if (vercelCron && expected && bearer === expected) return true;
  if (vercelCron && !expected) return false;
  return false;
}

export async function GET(request) {
  if (!cronAuthorized(request)) {
    return Response.json({ error: "cron_unauthorized" }, { status: 401 });
  }
  try {
    const result = await tickDueSchedulesAllOrgs({ force: false });
    return Response.json(result, { headers: { "cache-control": "no-store" } });
  } catch (error) {
    const { status, error: message } = toClientError(error);
    return Response.json({ error: message }, { status });
  }
}

export async function POST(request) {
  return GET(request);
}
