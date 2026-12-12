import assert from "node:assert/strict";
import test from "node:test";
import {
  enforceMachineRateLimit,
  resetMachineRateLimitForTests,
} from "../lib/machine-rate-limit.js";
import { enrollmentAuthorizedForNewTenant } from "../lib/pilot-store.js";
import { GET as cronGet } from "../app/api/schedules/cron/route.js";
import { POST as webhookPost } from "../app/api/checkout/webhook/route.js";

test("machine rate limit returns 429 after burst without host gate", async () => {
  resetMachineRateLimitForTests();
  const headers = { "x-forwarded-for": "203.0.113.50" };
  let limited = null;
  for (let i = 0; i < 35; i += 1) {
    limited = enforceMachineRateLimit(
      new Request("http://127.0.0.1/api/schedules/cron", { headers }),
      "cron",
    );
  }
  assert.ok(limited);
  assert.equal(limited.status, 429);
  const body = await limited.json();
  assert.equal(body.error, "rate_limited");
  assert.equal(body.route, "cron");
});

test("cron handler rejects missing secret independent of Cursor host gate", async () => {
  resetMachineRateLimitForTests();
  const prev = process.env.CRON_SECRET;
  process.env.CRON_SECRET = "unit_rate_limit_cron_secret";
  try {
    const res = await cronGet(
      new Request("http://127.0.0.1/api/schedules/cron", {
        headers: { "x-forwarded-for": "203.0.113.51" },
      }),
    );
    assert.equal(res.status, 401);
    const body = await res.json();
    assert.equal(body.error, "cron_unauthorized");
  } finally {
    if (prev !== undefined) process.env.CRON_SECRET = prev;
    else delete process.env.CRON_SECRET;
  }
});

test("webhook handler rejects when not configured independent of host gate", async () => {
  resetMachineRateLimitForTests();
  const prevNova = process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET;
  const prevStripe = process.env.STRIPE_WEBHOOK_SECRET;
  delete process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET;
  delete process.env.STRIPE_WEBHOOK_SECRET;
  try {
    const res = await webhookPost(
      new Request("http://127.0.0.1/api/checkout/webhook", {
        method: "POST",
        headers: { "content-type": "application/json", "x-forwarded-for": "203.0.113.52" },
        body: "{}",
      }),
    );
    assert.equal(res.status, 503);
    const body = await res.json();
    assert.equal(body.error, "webhook_not_configured");
  } finally {
    if (prevNova !== undefined) process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET = prevNova;
    else delete process.env.NOVA_GROWTH_STRIPE_WEBHOOK_SECRET;
    if (prevStripe !== undefined) process.env.STRIPE_WEBHOOK_SECRET = prevStripe;
    else delete process.env.STRIPE_WEBHOOK_SECRET;
  }
});

test("production locks new tenant enrollment without allowlist", () => {
  const prevNode = process.env.NODE_ENV;
  const prevAllow = process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  const prevOpen = process.env.NOVA_GROWTH_ALLOW_OPEN_ENROLLMENT;
  process.env.NODE_ENV = "production";
  delete process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  delete process.env.NOVA_GROWTH_ALLOWED_OWNER_EMAILS;
  delete process.env.NOVA_GROWTH_ALLOW_OPEN_ENROLLMENT;
  try {
    assert.equal(
      enrollmentAuthorizedForNewTenant({ email: "stranger@example.com" }),
      false,
    );
    process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = "owner@amicor.example,ops@amicor.example";
    assert.equal(
      enrollmentAuthorizedForNewTenant({ email: "owner@amicor.example" }),
      true,
    );
    assert.equal(
      enrollmentAuthorizedForNewTenant({ email: "stranger@example.com" }),
      false,
    );
  } finally {
    if (prevNode !== undefined) process.env.NODE_ENV = prevNode;
    else delete process.env.NODE_ENV;
    if (prevAllow !== undefined) process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = prevAllow;
    else delete process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
    if (prevOpen !== undefined) process.env.NOVA_GROWTH_ALLOW_OPEN_ENROLLMENT = prevOpen;
    else delete process.env.NOVA_GROWTH_ALLOW_OPEN_ENROLLMENT;
  }
});
