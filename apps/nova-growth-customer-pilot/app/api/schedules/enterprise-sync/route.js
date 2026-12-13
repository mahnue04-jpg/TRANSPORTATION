import { toClientError } from "../../../../lib/errors.js";
import { enforceMachineRateLimit } from "../../../../lib/machine-rate-limit.js";
import { diagnoseEnterpriseLink } from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

/**
 * Machine-authenticated Enterprise link diagnostic + optional ops push.
 * No Cursor person session / browser / ChatGPT required.
 * Requires CRON_SECRET / NOVA_GROWTH_CRON_SECRET via Bearer or x-cron-secret.
 * Host must allow this path in cursor-app.json public_paths (or x-cursor-app-token).
 * Never enables automatic outreach or customer charges.
 */
function cronAuthorized(request) {
  const expected = (process.env.CRON_SECRET || process.env.NOVA_GROWTH_CRON_SECRET || "").trim();
  const auth = request.headers.get("authorization") || "";
  const bearer = auth.startsWith("Bearer ") ? auth.slice(7).trim() : "";
  const headerSecret = request.headers.get("x-cron-secret") || "";
  const vercelCron = request.headers.get("x-vercel-cron") === "1";
  if (expected && (bearer === expected || headerSecret === expected)) return true;
  if (vercelCron && expected && bearer === expected) return true;
  if (vercelCron && !expected) return false;
  return false;
}

async function handle(request) {
  const limited = enforceMachineRateLimit(request, "enterprise-sync");
  if (limited) return limited;
  if (!cronAuthorized(request)) {
    return Response.json({ error: "cron_unauthorized" }, { status: 401 });
  }
  try {
    const url = new URL(request.url);
    // Default pushOps=false: require explicit ?push=1 so a leaked cron secret
    // does not automatically POST ops snapshots to Enterprise.
    const pushOps = url.searchParams.get("push") === "1";
    const report = await diagnoseEnterpriseLink({ pushOps });
    return Response.json(
      {
        ...report,
        automatic_outreach_authorized: false,
        customer_charged: false,
        unattended: true,
      },
      { headers: { "cache-control": "no-store" } },
    );
  } catch (error) {
    const { status, error: message } = toClientError(error);
    return Response.json({ error: message }, { status });
  }
}

export async function GET(request) {
  return handle(request);
}

export async function POST(request) {
  return handle(request);
}
