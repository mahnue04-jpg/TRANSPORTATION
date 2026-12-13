import { withIdentity } from "../../../../lib/http.js";
import {
  probeEnterpriseReadback,
  resolveEnterpriseApiBase,
} from "../../../../lib/pilot-store.js";

export const dynamic = "force-dynamic";

/**
 * Permanent Enterprise auth status for the signed-in owner.
 * Uses App Secrets only — never asks for token paste / re-entry.
 */
export async function GET(request) {
  return withIdentity(request, async () => {
    const enterprise = await probeEnterpriseReadback();
    return {
      schema_version: 1,
      token_reentry_required: false,
      auth_source: "cursor_app_secrets",
      enterprise_api_base: resolveEnterpriseApiBase(),
      service_auth_configured: Boolean(enterprise.service_auth_configured),
      service_auth_header_valid: Boolean(enterprise.service_auth_header_valid),
      fingerprint_match: enterprise.fingerprint_match,
      connected: Boolean(enterprise.connected),
      bidirectional: Boolean(enterprise.nova_growth?.bidirectional),
      operations_linked: Boolean(enterprise.nova_growth?.operations_linked),
      stripe_live_authorized: false,
      automatic_outreach_authorized: false,
      owner_action:
        enterprise.fingerprint_match === false
          ? "Align App Secret fingerprint via Apps → App Secrets (no chat paste)."
          : enterprise.service_auth_configured
            ? null
            : "Bind NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN in Apps → App Secrets.",
      probe: {
        source: enterprise.source,
        status: enterprise.probe_status,
        error: enterprise.probe_error || null,
      },
    };
  });
}
