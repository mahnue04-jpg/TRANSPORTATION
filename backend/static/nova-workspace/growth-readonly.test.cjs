"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");
const root = __dirname;
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const js = fs.readFileSync(path.join(root, "growth-readonly.js"), "utf8");

test("Growth status is explicitly read-only, manual and discoverable", () => {
  assert.match(html, /id="growth-readonly-refresh"/);
  assert.match(html, /id="growth-readonly-result"/);
  assert.match(html, /growth-readonly\.js/);
  assert.match(js, /addEventListener\("click"/);
  assert.match(js, /method: "GET"/);
  assert.doesNotMatch(js, /method:\s*"(POST|PATCH|DELETE|PUT)"/);
});

test("UI surfaces verified handoffs/readiness and refuses synthetic-only claims", () => {
  assert.match(js, /Verified handoffs \(durable\)/);
  assert.match(js, /Commercial readiness \(verified\)/);
  assert.match(js, /CI commercial-products \(verified, not billed\)/);
  assert.match(js, /Authorized Growth NCI events \(verified, not synthetic rehearsal\)/);
  assert.match(js, /not proof of live delivery/);
  assert.match(js, /Synthetic Central Intelligence handoff rehearsal is a separate panel/);
  assert.match(js, /Unexpected counts API format/);
  assert.match(js, /Access denied/);
  assert.match(js, /Total leads/);
  assert.match(js, /Total conversations/);
  assert.match(js, /Total appointments/);
  assert.doesNotMatch(js, /Owner approvals and Operations handoff: not connected/);
  assert.doesNotMatch(js, /fetchReadOnly\("(leads|conversations|appointments)"/);
});

function harness({ token = "test-token", responseByPath = {}, failFetch = false } = {}) {
  let click;
  const requests = [];
  const trigger = {
    disabled: false,
    addEventListener(name, handler) { if (name === "click") click = handler; }
  };
  const result = { textContent: "" };
  const session = {
    getAccessToken() { return token; },
    getAuthHeaders() { return { Authorization: "Bearer " + token }; }
  };
  const document = {
    getElementById(id) {
      return id === "growth-readonly-refresh" ? trigger :
        id === "growth-readonly-result" ? result : null;
    }
  };
  const fetch = async (url, options) => {
    requests.push({ url, options });
    if (failFetch) throw new Error("offline");
    const pathOnly = url.split("?")[0];
    const suffix = pathOnly.split("/").at(-1);
    const item = responseByPath[suffix] || {};
    const status = item.status || 200;
    return {
      status, ok: status >= 200 && status < 300,
      json: async () => item.body || {}
    };
  };
  vm.runInNewContext(js, { document, window: { AmiCorSession: session }, fetch });
  return { trigger, result, requests, click: () => click() };
}

const okBodies = {
  health: { body: { status: "ok", agent_paused: false, agent_disabled: false } },
  counts: { body: { counts: { leads: 205, conversations: 103, appointments: 52 } } },
  handoffs: {
    body: {
      handoffs: [
        { id: "ho-11111111", status: "open", reason: "owner review" },
        { id: "ho-22222222", status: "acknowledged", reason: "follow-up" }
      ]
    }
  },
  "commercial-readiness": {
    body: {
      commercial_sale: "BLOCKED",
      live_payments: false,
      open_handoffs: 2,
      voice: { live_telephony: false },
      nci: { readiness_published: 1, revenue_signal_published: 1 }
    }
  },
  "commercial-products": {
    body: {
      commercial_sale: "BLOCKED",
      products: {
        growth_agent: {
          counts: { activity: 3, readiness: 1, revenue_signals: 1, voice: 0 },
          durable_customer_records: {
            assignments: {
              open_handoffs: 2,
              workflow_runs_awaiting_approval: 0,
              leads_with_owner_notes: 4
            }
          }
        },
        voiceledger_pro: { counts: { events: 0 } }
      }
    }
  },
  live: {
    body: {
      events: [
        { event_type: "growth.activity", timestamp: "2026-12-06T12:00:00+00:00" },
        { event_type: "ops.dispatch", timestamp: "2026-12-06T11:00:00+00:00" }
      ]
    }
  }
};

test("unsigned session causes no network calls", async () => {
  const h = harness({ token: "" });
  await h.click();
  assert.equal(h.requests.length, 0);
  assert.match(h.result.textContent, /Sign in/);
});

test("successful click uses authenticated GETs and verified commercial progress", async () => {
  const h = harness({ responseByPath: okBodies });
  await h.click();
  assert.equal(h.requests.length, 6);
  for (const request of h.requests) {
    assert.equal(request.options.method, "GET");
    assert.equal(request.options.headers.Authorization, "Bearer test-token");
  }
  assert.ok(h.requests.some((r) => r.url.includes("/api/nova/growth-agent/health")));
  assert.ok(h.requests.some((r) => r.url.includes("/api/nova/growth-agent/counts")));
  assert.ok(h.requests.some((r) => r.url.includes("/api/nova/growth-agent/handoffs")));
  assert.ok(h.requests.some((r) => r.url.includes("/api/nova/growth-agent/commercial-readiness")));
  assert.ok(h.requests.some((r) => r.url.includes("/api/nova/commercial-products")));
  assert.ok(h.requests.some((r) => r.url.includes("/api/nova/events/live")));
  assert.match(h.result.textContent, /Total leads: 205/);
  assert.match(h.result.textContent, /Verified handoffs \(durable\): total=2/);
  assert.match(h.result.textContent, /Commercial readiness \(verified\): sale=BLOCKED/);
  assert.match(h.result.textContent, /open_handoffs=2/);
  assert.match(h.result.textContent, /CI commercial-products \(verified, not billed\)/);
  assert.match(h.result.textContent, /Authorized Growth NCI events \(verified, not synthetic rehearsal\): 1 of 2/);
  assert.doesNotMatch(h.result.textContent, /Owner approvals and Operations handoff: not connected/);
  assert.doesNotMatch(h.result.textContent, /private@example.invalid/);
  assert.equal(h.trigger.disabled, false);
});

test("permission denial and malformed API responses fail closed", async () => {
  for (const responseByPath of [
    { health: { body: { status: "ok" } }, counts: { status: 403 } },
    {
      health: { body: { status: "ok" } },
      counts: { body: { counts: { leads: null, conversations: 0, appointments: 0 } } }
    }
  ]) {
    const h = harness({ responseByPath });
    await h.click();
    assert.match(h.result.textContent, /unavailable for this review/i);
    assert.doesNotMatch(h.result.textContent, /Total leads/);
    assert.equal(h.trigger.disabled, false);
  }
});

test("network failure is displayed without claiming an action", async () => {
  const h = harness({ failFetch: true });
  await h.click();
  assert.match(h.result.textContent, /No actions were taken/);
  assert.equal(h.trigger.disabled, false);
});

test("expired session, missing endpoint, and server error show distinct safe messages", async () => {
  for (const [status, expected] of [
    [401, /Session expired/],
    [404, /Endpoint unavailable/],
    [503, /Request failed \(503\)/]
  ]) {
    const h = harness({ responseByPath: { health: { status } } });
    await h.click();
    assert.match(h.result.textContent, expected);
    assert.doesNotMatch(h.result.textContent, /Leads returned/);
    assert.equal(h.trigger.disabled, false);
  }
});

test("optional commercial endpoints can fail without blocking counts", async () => {
  const h = harness({
    responseByPath: {
      health: okBodies.health,
      counts: { body: { counts: { leads: 1, conversations: 0, appointments: 0 } } },
      handoffs: { status: 404 },
      "commercial-readiness": { status: 503 },
      "commercial-products": { status: 404 },
      live: { status: 404 }
    }
  });
  await h.click();
  assert.match(h.result.textContent, /Total leads: 1/);
  assert.match(h.result.textContent, /Handoffs:/);
  assert.match(h.result.textContent, /Commercial readiness:/);
  assert.match(h.result.textContent, /CI commercial-products:/);
  assert.equal(h.trigger.disabled, false);
});

test("repeated manual refresh remains read-only and available", async () => {
  const h = harness({ responseByPath: okBodies });
  await h.click();
  assert.match(h.result.textContent, /Total leads: 205/);
  await h.click();
  assert.equal(h.requests.length, 12);
  assert.equal(h.trigger.disabled, false);
});
