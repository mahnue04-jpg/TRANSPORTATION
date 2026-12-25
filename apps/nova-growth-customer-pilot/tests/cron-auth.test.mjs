import test from "node:test";
import assert from "node:assert/strict";

test("cron route module rejects missing authorization shape", async () => {
  // Lightweight contract: cron is secret-gated and never opens outreach.
  const { GET } = await import("../app/api/schedules/cron/route.js");
  const prevCron = process.env.CRON_SECRET;
  const prevNova = process.env.NOVA_GROWTH_CRON_SECRET;
  process.env.CRON_SECRET = "unit_cron_secret_value";
  delete process.env.NOVA_GROWTH_CRON_SECRET;
  try {
    const unauthorized = await GET(new Request("http://127.0.0.1/api/schedules/cron"));
    assert.equal(unauthorized.status, 401);
    const body = await unauthorized.json();
    assert.equal(body.error, "cron_unauthorized");
    assert.equal(body.customer_contact_authorized, undefined);
  } finally {
    if (prevCron !== undefined) process.env.CRON_SECRET = prevCron;
    else delete process.env.CRON_SECRET;
    if (prevNova !== undefined) process.env.NOVA_GROWTH_CRON_SECRET = prevNova;
    else delete process.env.NOVA_GROWTH_CRON_SECRET;
  }
});
