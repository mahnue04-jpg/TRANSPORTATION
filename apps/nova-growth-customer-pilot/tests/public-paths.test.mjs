import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { isPublicMachinePath, PUBLIC_MACHINE_PATHS } from "../lib/public-paths.js";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

test("cursor-app.json public_paths match machine allowlist", () => {
  const cfg = JSON.parse(readFileSync(join(root, "cursor-app.json"), "utf8"));
  assert.deepEqual(cfg.public_paths, [...PUBLIC_MACHINE_PATHS]);
  assert.deepEqual(cfg.machine_paths, [...PUBLIC_MACHINE_PATHS]);
  assert.ok(cfg.public_paths.includes("/api/checkout/webhook"));
  assert.ok(cfg.public_paths.includes("/api/schedules/cron"));
  assert.ok(cfg.public_paths.includes("/api/schedules/enterprise-sync"));
});

test("isPublicMachinePath only allows exact machine routes", () => {
  assert.equal(isPublicMachinePath("/api/checkout/webhook"), true);
  assert.equal(isPublicMachinePath("/api/schedules/cron"), true);
  assert.equal(isPublicMachinePath("/api/schedules/enterprise-sync"), true);
  assert.equal(isPublicMachinePath("/api/checkout/webhook/"), true);
  assert.equal(isPublicMachinePath("/api/dashboard"), false);
  assert.equal(isPublicMachinePath("/api/checkout"), false);
  assert.equal(isPublicMachinePath("/"), false);
});
