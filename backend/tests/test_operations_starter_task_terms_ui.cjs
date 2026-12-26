"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname, "../static/nova-operations/customer.js"), "utf8");
const version = "starter-task-2026-12-25-v1";

async function setup(key, overrides = {}) {
  const elements = new Map();
  const posts = [];
  function element() {
    return {
      checked: false, disabled: false, hidden: true, textContent: "", dataset: {}, children: [], listeners: {},
      addEventListener(event, handler) { this.listeners[event] = handler; },
      appendChild(child) { this.children.push(child); },
      replaceChildren() { this.children = []; },
      focus() {},
    };
  }
  const document = {
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, element());
      return elements.get(id);
    },
    createElement: element,
  };
  const intent = Object.assign({
    label: "Starter Task", sales_enabled: true, acceptance_checkout: false,
    fulfillment_available: true, executes_work: false, terms_required: true,
    terms: {version, sections: [{title: "Service", paragraphs: ["One task with private delivery."]}]},
  }, overrides);
  const response = (body, status = 200) => ({status, ok: status < 400, json: async () => body});
  const window = {
    location: {search: "?operations_package=" + key, assign() { assert.fail("Must never redirect to Stripe"); }},
    AmiCorSession: {
      ensureReady: async () => {}, getAccessToken: () => "synthetic-only",
      getSessionProfile: () => ({email: "review@example.invalid"}),
      authFetch: async (url, options) => {
        if (options.method === "POST") {
          assert.equal(url, "/api/nova/operations/checkout");
          posts.push(JSON.parse(options.body));
          return response({detail: "Current terms changed"}, 409);
        }
        if (url.startsWith("/api/nova/operations/checkout?")) return response(intent);
        if (url.endsWith("/deliveries")) return response({deliveries: []});
        assert.fail("Unexpected request");
      },
    },
  };
  vm.runInNewContext(source, {document, window, URLSearchParams, fetch() { assert.fail("No network"); }});
  await new Promise(resolve => setImmediate(resolve));
  return {el: document.getElementById, posts};
}

test("new terms consent gates the button and refusal resets it without payment", async () => {
  const {el, posts} = await setup("starter_49");
  const button = el("continue-payment");
  const checkbox = el("terms-acceptance");
  assert.equal(el("starter-task-terms").hidden, false);
  assert.equal(el("terms-version").textContent, "Terms version: " + version);
  assert.equal(checkbox.checked, false);
  assert.equal(button.disabled, true);
  await button.listeners.click();
  assert.deepEqual(posts, []);
  checkbox.checked = true;
  checkbox.listeners.change();
  assert.equal(button.disabled, false);
  checkbox.checked = false;
  checkbox.listeners.change();
  assert.equal(button.disabled, true);
  checkbox.checked = true;
  checkbox.listeners.change();
  await button.listeners.click();
  assert.deepEqual(posts, [{package: "starter_49", terms_accepted: true, terms_version: version}]);
  assert.equal(checkbox.checked, false);
  assert.equal(button.disabled, true);
});

test("new terms UI fails closed when terms missing or checkout gate closed", async () => {
  for (const override of [{terms: null}, {sales_enabled: false}, {fulfillment_available: false}]) {
    const {el, posts} = await setup("starter_49", override);
    el("terms-acceptance").checked = true;
    el("terms-acceptance").listeners.change();
    assert.equal(el("continue-payment").disabled, true);
    await el("continue-payment").listeners.click();
    assert.deepEqual(posts, []);
  }
});
