/** Approved checkout return destinations (open redirects blocked). */
export const APPROVED_CHECKOUT_ORIGINS = Object.freeze([
  "https://nova-growth-pilot.apps.grok.bot",
  "http://127.0.0.1:4310",
  "http://localhost:4310",
]);

const DEFAULT_ORIGIN = APPROVED_CHECKOUT_ORIGINS[0];

function clientError(message) {
  const err = new Error(message);
  err.status = 400;
  err.expose = true;
  return err;
}

/**
 * Resolve a checkout success/cancel URL against the approved origin allowlist.
 * Missing values fall back to the hosted pilot origin; unapproved origins are rejected.
 */
export function resolveCheckoutReturnUrl(candidate, fallbackQuery) {
  const fallback = `${DEFAULT_ORIGIN}/?${fallbackQuery}`;
  const raw = typeof candidate === "string" ? candidate.trim() : "";
  if (!raw) return withCheckoutSessionPlaceholder(fallback);

  let url;
  try {
    url = new URL(raw);
  } catch {
    throw clientError("invalid_checkout_return_url");
  }

  if (url.protocol !== "https:" && url.protocol !== "http:") {
    throw clientError("checkout_return_url_not_allowed");
  }
  if (url.username || url.password) {
    throw clientError("checkout_return_url_not_allowed");
  }
  if (!APPROVED_CHECKOUT_ORIGINS.includes(url.origin)) {
    throw clientError("checkout_return_url_not_allowed");
  }
  return withCheckoutSessionPlaceholder(url.toString());
}

/** Stripe replaces {CHECKOUT_SESSION_ID} on redirect so the private app can reconcile. */
export function withCheckoutSessionPlaceholder(rawUrl) {
  if (String(rawUrl).includes("{CHECKOUT_SESSION_ID}") || String(rawUrl).includes("session_id=")) {
    return rawUrl;
  }
  const join = rawUrl.includes("?") ? "&" : "?";
  // Keep braces unencoded — Stripe substitutes the literal template token.
  return `${rawUrl}${join}session_id={CHECKOUT_SESSION_ID}`;
}
