import { forwardToPilot } from "../../../../lib/forward.js";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

/** Public machine cron ingress → private pilot cron (CRON_SECRET verified upstream). */
export async function GET(request) {
  return forwardToPilot(request, "/api/schedules/cron");
}

export async function POST(request) {
  return forwardToPilot(request, "/api/schedules/cron");
}
