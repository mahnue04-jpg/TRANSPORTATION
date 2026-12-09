import { DEPLOY_BUILT_AT, DEPLOY_SHA, DEPLOY_SHA_SHORT } from "../../../lib/deploy-meta.js";
import { withIdentity } from "../../../lib/http.js";

export async function GET(request) {
  return withIdentity(request, async () => ({
    slug: "nova-growth-pilot",
    deploy_sha: DEPLOY_SHA,
    deploy_sha_short: DEPLOY_SHA_SHORT,
    deploy_built_at: DEPLOY_BUILT_AT,
    storage: process.env.DATABASE_URL?.trim() ? "postgres" : "pglite_local_sample",
    stripe_live_authorized: false,
    live_outreach_authorized: false,
  }));
}
