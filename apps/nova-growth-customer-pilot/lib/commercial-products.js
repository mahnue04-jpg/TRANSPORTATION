import { liveBillingAuthorized, OFFER_LIVE_PRICE_IDS, OFFER_LIVE_PRODUCT_IDS } from "./stripe.js";

/** Read-only AMICOR Growth commercial product catalog for enterprise dashboard. */
export function buildCommercialProducts() {
  const live = liveBillingAuthorized();
  const priceStatus = live ? "authorized" : "test_catalog";
  return Object.freeze([
    Object.freeze({
      id: "growth_website_audit_49",
      product_id: "growth_website_audit_49",
      slug: "website-audit",
      name: "Website audit",
      price_minor: 4900,
      // Compat alias — commercial $49 is authorized when LIVE billing is on.
      proposed_price_minor: 4900,
      price_status: priceStatus,
      currency: "usd",
      billing: "one_time",
      stripe_mode: live ? "LIVE" : "TEST",
      stripe_live_authorized: live,
      stripe_live_price_id: OFFER_LIVE_PRICE_IDS.growth_website_audit_49,
      stripe_live_product_id: OFFER_LIVE_PRODUCT_IDS.growth_website_audit_49,
      tax_code: "txcd_20060048",
      nci_lane: "growth.customer_pilot",
    }),
    Object.freeze({
      id: "growth_monthly_marketing_99",
      product_id: "growth_monthly_marketing_99",
      slug: "monthly-marketing",
      name: "Monthly marketing",
      price_minor: 9900,
      proposed_price_minor: 9900,
      price_status: priceStatus,
      currency: "usd",
      billing: "subscription_month",
      stripe_mode: live ? "LIVE" : "TEST",
      stripe_live_authorized: live,
      stripe_live_price_id: OFFER_LIVE_PRICE_IDS.growth_monthly_marketing_99,
      stripe_live_product_id: OFFER_LIVE_PRODUCT_IDS.growth_monthly_marketing_99,
      tax_code: "txcd_20060002",
      nci_lane: "growth.customer_pilot",
    }),
  ]);
}

export const COMMERCIAL_PRODUCTS = buildCommercialProducts();

export function listCommercialProducts({ limit = 50 } = {}) {
  const products = buildCommercialProducts();
  const n = Math.max(1, Math.min(100, Number(limit) || 50));
  const live = liveBillingAuthorized();
  return {
    nci_lane: "growth.customer_pilot",
    products: products.slice(0, n),
    count: Math.min(products.length, n),
    stripe_live_authorized: live,
    billing_authorized: live,
  };
}
