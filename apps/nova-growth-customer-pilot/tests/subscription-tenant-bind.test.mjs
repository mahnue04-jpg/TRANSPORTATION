import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

test("subscription webhook refuses metadata-only cross-tenant orphan inserts", () => {
  const src = readFileSync(join(root, "lib/pilot-store.js"), "utf8");
  assert.match(src, /subscription_tenant_unproven/);
  assert.match(src, /Refuse metadata-only org binding/);
  // Must prove ownership via an existing checkout for that org + session.
  assert.match(
    src,
    /select id, org_id, offer_id from pilot_checkouts\s+where org_id=\$1 and session_id=\$2/,
  );
});

test("enterprise-sync defaults pushOps off without explicit push=1", () => {
  const src = readFileSync(
    join(root, "app/api/schedules/enterprise-sync/route.js"),
    "utf8",
  );
  assert.match(src, /get\("push"\) === "1"/);
  assert.doesNotMatch(src, /get\("push"\) !== "0"/);
});

test("lead state updates include org_id scope", () => {
  const src = readFileSync(join(root, "lib/pilot-store.js"), "utf8");
  assert.match(
    src,
    /update pilot_leads set lead_state='booked' where org_id=\$1 and id=\$2/,
  );
  assert.match(
    src,
    /where org_id=\$1 and id=\$2 and lead_state in \('new','qualified'\)/,
  );
});
