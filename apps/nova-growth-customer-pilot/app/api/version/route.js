import { DEPLOY_BUILT_AT, DEPLOY_SHA, DEPLOY_SHA_SHORT } from "../../../lib/deploy-meta.js";
import { withIdentity } from "../../../lib/http.js";
import {
  killSwitchEngaged,
  outreachDeliveryAuthorized,
  outreachDeliveryConfigured,
} from "../../../lib/outreach-delivery.js";
import {
  liveBillingAuthorized,
  liveStripeConfigured,
  stripeSecretConfigured,
  webhookConfigured,
} from "../../../lib/stripe.js";

export async function GET(request) {
  return withIdentity(request, async () => {
    const stripe = stripeSecretConfigured();
    const liveAuth = liveBillingAuthorized();
    const outreachAuth = outreachDeliveryAuthorized() && !killSwitchEngaged();
    return {
      slug: "nova-growth-pilot",
      deploy_sha: DEPLOY_SHA,
      deploy_sha_short: DEPLOY_SHA_SHORT,
      deploy_built_at: DEPLOY_BUILT_AT,
      storage: process.env.DATABASE_URL?.trim() ? "postgres" : "pglite_local_sample",
      stripe_mode: stripe.mode,
      stripe_test_ready: stripe.ready && stripe.mode !== "live_blocked",
      stripe_uses_fake_transport: stripe.usesFakeTransport,
      stripe_webhook_configured: webhookConfigured(),
      cron_secret_configured: Boolean(
        (process.env.CRON_SECRET || process.env.NOVA_GROWTH_CRON_SECRET || "").trim(),
      ),
      stripe_live_authorized: liveAuth,
      live_secret_configured: liveStripeConfigured(),
      live_outreach_authorized: outreachAuth,
      outreach_delivery_configured: outreachDeliveryConfigured(),
      automatic_outreach_authorized: false,
      customer_contact_authorized: outreachAuth,
      billing_authorized: liveAuth,
      kill_switch: killSwitchEngaged(),
      // Enrollment: existing tenants always OK; new tenants need allowlist in production.
      owner_email_allowlist_configured: Boolean(
        (
          process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST ||
          process.env.NOVA_GROWTH_ALLOWED_OWNER_EMAILS ||
          ""
        ).trim(),
      ),
      open_enrollment_explicit: process.env.NOVA_GROWTH_ALLOW_OPEN_ENROLLMENT === "1",
      new_tenant_enrollment_locked_in_production: process.env.NODE_ENV === "production",
    };
  });
}
