import { logoutGrowthAccount, sessionCookieHeader } from "../../../../lib/customer-auth.js";

export const dynamic = "force-dynamic";

export async function POST(request) {
  await logoutGrowthAccount(request);
  return Response.json(
    { authenticated: false },
    {
      headers: {
        "cache-control": "private, no-store",
        "set-cookie": sessionCookieHeader("", { clear: true }),
      },
    },
  );
}
