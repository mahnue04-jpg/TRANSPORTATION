import assert from "node:assert/strict";
import test from "node:test";
import { gateToken, pilotOrigin } from "../lib/forward.js";

test("pilot origin defaults to private growth pilot host", () => {
  const prev = process.env.NOVA_GROWTH_PILOT_ORIGIN;
  delete process.env.NOVA_GROWTH_PILOT_ORIGIN;
  try {
    assert.equal(pilotOrigin(), "https://nova-growth-pilot.apps.grok.bot");
  } finally {
    if (prev !== undefined) process.env.NOVA_GROWTH_PILOT_ORIGIN = prev;
  }
});

test("gate token is empty until bound", () => {
  const prev = process.env.NOVA_GROWTH_APP_GATE_TOKEN;
  delete process.env.NOVA_GROWTH_APP_GATE_TOKEN;
  try {
    assert.equal(gateToken(), "");
  } finally {
    if (prev !== undefined) process.env.NOVA_GROWTH_APP_GATE_TOKEN = prev;
  }
});

test("unconfigured relay fails closed without contacting upstream", async () => {
  const previous = process.env.NOVA_GROWTH_APP_GATE_TOKEN;
  delete process.env.NOVA_GROWTH_APP_GATE_TOKEN;
  try {
    const { forwardToPilot } = await import("../lib/forward.js");
    const response = await forwardToPilot(new Request("https://example.invalid/webhook", {method:"POST", body:"{}"}), "/api/checkout/webhook");
    assert.equal(response.status, 503);
    assert.equal((await response.json()).error, "gate_token_not_configured");
  } finally {
    if (previous !== undefined) process.env.NOVA_GROWTH_APP_GATE_TOKEN = previous;
  }
});

test("relay preserves raw Stripe body, signature and upstream status; rejects oversized payloads", async () => {
  const previous = process.env.NOVA_GROWTH_APP_GATE_TOKEN;
  const originalFetch = globalThis.fetch;
  process.env.NOVA_GROWTH_APP_GATE_TOKEN = "synthetic-test-token";
  let calls = 0;
  const raw = '{ "id": "evt_test", "data": {"object": {}} }\n';
  try {
    const { forwardToPilot } = await import("../lib/forward.js");
    globalThis.fetch = async (url, options) => {
      calls++;
      assert.equal(url, pilotOrigin() + "/api/checkout/webhook");
      assert.equal(options.method, "POST");
      assert.equal(options.headers["stripe-signature"], "t=123,v1=synthetic");
      assert.equal(options.headers["x-cursor-app-token"], "synthetic-test-token");
      assert.equal(options.body.toString(), raw);
      assert.equal(options.redirect, "manual");
      return new Response('{"error":"invalid_signature"}', {status:400, headers:{"content-type":"application/json"}});
    };
    const response = await forwardToPilot(new Request("https://example.invalid/webhook", {method:"POST", body:raw, headers:{"Stripe-Signature":"t=123,v1=synthetic"}}), "/api/checkout/webhook");
    assert.equal(response.status, 400);
    assert.equal(response.headers.get("cache-control"), "no-store");
    assert.equal((await response.json()).error, "invalid_signature");
    const oversized = await forwardToPilot(new Request("https://example.invalid/webhook", {method:"POST", body:"x".repeat(16385)}), "/api/checkout/webhook");
    assert.equal(oversized.status, 413);
    assert.equal(calls, 1);
  } finally {
    globalThis.fetch = originalFetch;
    if (previous === undefined) delete process.env.NOVA_GROWTH_APP_GATE_TOKEN;
    else process.env.NOVA_GROWTH_APP_GATE_TOKEN = previous;
  }
});
