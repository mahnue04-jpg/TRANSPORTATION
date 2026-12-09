/** Read-only Nova Growth commercial product catalog for enterprise dashboard. */
export const COMMERCIAL_PRODUCTS = Object.freeze([
  Object.freeze({
    id: "growth_website_audit_49",
    product_id: "growth_website_audit_49",
    slug: "website-audit",
    name: "Website audit",
    proposed_price_minor: 4900,
    currency: "usd",
    billing: "one_time",
    stripe_mode: "TEST",
    stripe_live_authorized: false,
    nci_lane: "growth.customer_pilot",
  }),
  Object.freeze({
    id: "growth_monthly_marketing_99",
    product_id: "growth_monthly_marketing_99",
    slug: "monthly-marketing",
    name: "Monthly marketing",
    proposed_price_minor: 9900,
    currency: "usd",
    billing: "subscription_month",
    stripe_mode: "TEST",
    stripe_live_authorized: false,
    nci_lane: "growth.customer_pilot",
  }),
]);

export function listCommercialProducts({ limit = 50 } = {}) {
  const n = Math.max(1, Math.min(100, Number(limit) || 50));
  return {
    nci_lane: "growth.customer_pilot",
    products: COMMERCIAL_PRODUCTS.slice(0, n),
    count: Math.min(COMMERCIAL_PRODUCTS.length, n),
    stripe_live_authorized: false,
    billing_authorized: false,
  };
}
