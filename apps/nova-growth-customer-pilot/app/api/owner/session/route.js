import { ownerIdentityFromRequest } from "../../../../lib/owner-session.js";
import { getIdentity } from "../../../../cursor/identity.js";

export const dynamic = "force-dynamic";

export async function GET(request) {
  const cursorIdentity = await getIdentity(request);
  if (cursorIdentity?.verified) {
    return Response.json(
      {
        authenticated: true,
        auth_source: "cursor_identity",
        email: cursorIdentity.email || null,
        cursor_identity_required: false,
      },
      { headers: { "cache-control": "private, no-store" } },
    );
  }
  const owner = await ownerIdentityFromRequest(request).catch(() => null);
  if (owner) {
    return Response.json(
      {
        authenticated: true,
        auth_source: owner.auth_source,
        email: owner.email,
        cursor_identity_required: false,
      },
      { headers: { "cache-control": "private, no-store" } },
    );
  }
  return Response.json(
    {
      authenticated: false,
      auth_source: null,
      cursor_identity_required: false,
      owner_login: "health_isf_email_password",
    },
    { status: 401, headers: { "cache-control": "private, no-store" } },
  );
}
