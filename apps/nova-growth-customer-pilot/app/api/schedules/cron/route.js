import { toClientError } from "../../../../lib/errors.js";
import { enforceMachineRateLimit } from "../../../../lib/machine-rate-limit.js";
import {
  diagnoseEnterpriseLink,
  runUnattendedCommerceMaintenance,
  tickDueSchedulesAllOrgs,
} from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

/**
 * Machine-authenticated schedule tick. No Cursor person session.
 * Requires CRON_SECRET / NOVA_GROWTH_CRON_SECRET via Bearer or x-cron-secret.
 * Host must allow this path in cursor-app.json public_paths.
 * Also expires abandoned TEST checkouts and reconciles paid sessions unattended.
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
  const limited = enforceMachineRateLimit(request, "cron");
  if (limited) return limited;
  if (!cronAuthorized(request)) {
    return Response.json({ error: "cron_unauthorized" }, { status: 401 });
  }
  try {
    const schedules = await tickDueSchedulesAllOrgs({ force: false });
    const commerce = await runUnattendedCommerceMaintenance();
    // Push ops + diagnose so Enterprise/Central stay bidirectional without an open browser.
    const enterprise = await diagnoseEnterpriseLink({ pushOps: true }).catch((err) => ({
      error: String(err?.message || "enterprise_diagnose_failed").slice(0, 160),
    }));
    return Response.json(
      {
        ...schedules,
        commerce,
        enterprise_link: enterprise,
        token_reentry_required: false,
        auth_source: "cursor_app_secrets",
        automatic_outreach_authorized: false,
        stripe_live_authorized: false,
        customer_charged: false,
        simulated_results_as_live: false,
      },
      { headers: { "cache-control": "no-store" } },
    );
  } catch (error) {
    const { status, error: message } = toClientError(error);
    return Response.json({ error: message }, { status });
  }
}

export async function POST(request) {
  return GET(request);
}
