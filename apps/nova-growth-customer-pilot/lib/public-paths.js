/**
 * Host machine-auth paths for the private Cursor/Grok Build app gate.
 * Kept in sync with cursor-app.json `machine_paths` and `public_paths`.
 *
 * Stripe cannot interactive-login or set x-cursor-app-token, so checkout
 * webhooks must be reachable without a person session. Cron is secret-gated
 * in-route (`x-cron-secret` / Bearer), not by Cursor identity.
 */
export const PUBLIC_MACHINE_PATHS = Object.freeze([
  "/api/checkout/webhook",
  "/api/schedules/cron",
  "/api/schedules/enterprise-sync",
]);

export function isPublicMachinePath(pathname) {
  const path = String(pathname || "").split("?")[0].replace(/\/+$/, "") || "/";
  return PUBLIC_MACHINE_PATHS.some((allowed) => path === allowed);
}
