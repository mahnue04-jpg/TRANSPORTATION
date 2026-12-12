import { NextResponse } from "next/server";
import { isPublicMachinePath } from "./lib/public-paths.js";

/**
 * Defense-in-depth once the host admits a request:
 * - Machine paths (webhook/cron) never require Cursor identity.
 * - Everything else stays private; API handlers still call withIdentity.
 *
 * The Cursor private-app gate must also allow these paths via
 * cursor-app.json `public_paths` (or the request never reaches this file).
 */
export function middleware(request) {
  const { pathname } = request.nextUrl;
  if (isPublicMachinePath(pathname)) {
    const requestHeaders = new Headers(request.headers);
    requestHeaders.set("x-nova-machine-path", "1");
    return NextResponse.next({
      request: { headers: requestHeaders },
    });
  }
  return NextResponse.next();
}

export const config = {
  matcher: [
    "/api/checkout/webhook",
    "/api/schedules/cron",
    "/api/schedules/enterprise-sync",
    "/api/:path*",
  ],
};
