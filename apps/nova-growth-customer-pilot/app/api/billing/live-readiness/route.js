import { withIdentity } from "../../../../lib/http.js";
import {
  liveBillingAuthorized,
  liveStripeConfigured,
  liveWebhookSecret,
  OFFER_LIVE_PRICE_IDS,
  OFFER_LIVE_PRODUCT_IDS,
  stripeSecretConfigured,
  verifyLiveOfferPrices,
  webhookConfigured,
} from "../../../../lib/stripe.js";
import {
  killSwitchEngaged,
  outreachDeliveryAuthorized,
  outreachDeliveryConfigured,
} from "../../../../lib/outreach-delivery.js";

export const dynamic = "force-dynamic";

export async function GET(request) {
  return withIdentity(request, async () => {
    const gate = stripeSecretConfigured();
    let priceVerify = { ok: false, reason: "skipped", prices: [] };
    if (liveStripeConfigured()) {
      try {
        priceVerify = await verifyLiveOfferPrices();
      } catch (error) {
        priceVerify = {
          ok: false,
          reason: String(error?.message || error).slice(0, 160),
          prices: [],
        };
      }
    }
    const liveWebhookReady = Boolean(liveWebhookSecret());
    const liveReady =
      liveBillingAuthorized() &&
      liveStripeConfigured() &&
      liveWebhookReady &&
      priceVerify.ok === true;

    return {
      stripe_live_authorized: liveBillingAuthorized(),
      live_secret_configured: liveStripeConfigured(),
      live_webhook_secret_configured: liveWebhookReady,
      test_or_fake_gate: gate.mode,
      webhook_configured: webhookConfigured(),
      live_prices: OFFER_LIVE_PRICE_IDS,
      live_products: OFFER_LIVE_PRODUCT_IDS,
      price_verification: priceVerify,
      checkout_open_for_customers: liveReady,
      customer_charged_during_verification: false,
      outreach_delivery_authorized: outreachDeliveryAuthorized() && !killSwitchEngaged(),
      outreach_delivery_configured: outreachDeliveryConfigured(),
      sendgrid_configured: Boolean(
        (process.env.NOVA_GROWTH_SENDGRID_API_KEY || process.env.SENDGRID_API_KEY || "").trim(),
      ),
      outreach_from_email_configured: Boolean(
        (process.env.NOVA_GROWTH_OUTREACH_FROM_EMAIL || process.env.SENDGRID_FROM_EMAIL || "").trim(),
      ),
      automatic_outreach_authorized: false,
      kill_switch: killSwitchEngaged(),
      production_safeguards_pass: liveReady,
    };
  });
}
