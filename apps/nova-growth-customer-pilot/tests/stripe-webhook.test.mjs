import test from "node:test";
import assert from "node:assert/strict";
import { createTestCheckoutSession, signTestWebhook, verifyTestWebhook, OFFER_PRICES } from "../lib/stripe.js";

test("offer prices are separated", () => {
  assert.equal(OFFER_PRICES.growth_website_audit_49, 4900);
  assert.equal(OFFER_PRICES.growth_monthly_marketing_99, 9900);
});

test("test webhook signature roundtrip", () => {
  const payload = Buffer.from(JSON.stringify({ id: "evt_1", livemode: false }));
  const sig = signTestWebhook(payload, "whsec_test_growth_pilot_fake");
  assert.equal(verifyTestWebhook(payload, sig, "whsec_test_growth_pilot_fake"), true);
  assert.equal(verifyTestWebhook(payload, "t=1,v1=deadbeef", "whsec_test_growth_pilot_fake"), false);
  const ts = Math.floor(Date.now() / 1000);
  assert.equal(verifyTestWebhook(payload, `t=${ts},v1=deadbeef`, "whsec_test_growth_pilot_fake"), false);
  assert.equal(
    verifyTestWebhook(payload, `t=${ts},v1=${"ab".repeat(80)}`, "whsec_test_growth_pilot_fake"),
    false,
  );
  assert.equal(
    verifyTestWebhook(payload, `t=${ts},v1=${"00".repeat(32)}`, "whsec_test_growth_pilot_fake"),
    false,
  );
});

test("checkout session is TEST simulation only", () => {
  const session = createTestCheckoutSession({
    offerId: "growth_website_audit_49",
    orgId: "org_test",
    requestId: "req_1",
    successUrl: "https://example.invalid/ok",
    cancelUrl: "https://example.invalid/cancel",
  });
  assert.equal(session.livemode, false);
  assert.equal(session.simulation_only, true);
  assert.equal(session.amount_total, 4900);
  assert.match(session.id, /^cs_test_/);
});
