const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const script = fs.readFileSync(path.join(__dirname, "owner-account-status.js"), "utf8");

function harness({ token = null, meStatus = 200, hqStatus = 200, meBody = null, hqBody = null } = {}) {
  const elements = {};
  const ids = [
    "owner-account-status",
    "owner-account-state-label",
    "owner-account-identity",
    "owner-account-detail",
    "owner-account-sign-in",
    "owner-account-sign-out",
    "owner-account-renew",
    "enterprise-nav-sign-in",
    "enterprise-hq-ensure",
    "enterprise-hq-refresh",
    "enterprise-ops-cycle"
  ];
  for (const id of ids) {
    elements[id] = {
      id,
      tagName: id.includes("form") ? "FORM" : (id.includes("sign-in") && id !== "owner-account-sign-out" ? "A" : "BUTTON"),
      classList: {
        _hidden: false,
        toggle(name, on) { if (name === "hidden") this._hidden = !!on; },
        add(name) { if (name === "hidden") this._hidden = true; },
        remove(name) { if (name === "hidden") this._hidden = false; },
        contains(name) { return name === "hidden" ? this._hidden : false; }
      },
      dataset: {},
      textContent: "",
      disabled: false,
      href: "#",
      attributes: {},
      setAttribute(k, v) { this.attributes[k] = v; if (k === "href") this.href = v; },
      getAttribute(k) { return this.attributes[k]; },
      addEventListener() {},
      querySelectorAll() { return []; }
    };
  }
  elements["owner-account-sign-in"].tagName = "A";
  elements["enterprise-nav-sign-in"].tagName = "A";
  elements["owner-account-status"].tagName = "ASIDE";
  const calls = [];
  const listeners = {};
  const context = {
    document: {
      readyState: "complete",
      getElementById: (id) => elements[id] || null,
      addEventListener() {}
    },
    window: {
      AmiCorSession: {
        restore() {},
        getSessionProfile() {
          if (!token) return { active: false, accessTokenPresent: false };
          return {
            active: true,
            accessTokenPresent: true,
            email: "owner@amicor.test",
            displayName: "Owner",
            userId: "user-1",
            organizationId: "org-1"
          };
        },
        getAuthHeaders() { return token ? { Authorization: token } : {}; },
        refreshAccessToken: async () => true,
        logout: async () => { token = null; }
      },
      NovaOwnerAccount: undefined,
      addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
      dispatchEvent() { return true; },
      CustomEvent: function CustomEvent(type, init) { this.type = type; this.detail = init && init.detail; }
    },
    fetch: async (url) => {
      calls.push(url);
      if (url === "/api/auth/me") {
        return {
          status: meStatus,
          ok: meStatus >= 200 && meStatus < 300,
          json: async () => meBody || { email: "owner@amicor.test", display_name: "Owner", organization_id: "org-1", user_id: "user-1" }
        };
      }
      if (url === "/api/nova/work/enterprise/headquarters") {
        return {
          status: hqStatus,
          ok: hqStatus >= 200 && hqStatus < 300,
          json: async () => hqBody || { owner_authentication_performed: true, fabricated: false, mode: "enterprise_headquarters" }
        };
      }
      return { status: 404, ok: false, json: async () => ({}) };
    },
    console
  };
  vm.runInNewContext(script, context);
  return {
    elements,
    calls,
    api: context.window.NovaOwnerAccount,
    async settle() {
      await new Promise((resolve) => setImmediate(resolve));
      await new Promise((resolve) => setImmediate(resolve));
    }
  };
}

test("signed-out state disables headquarters controls and points sign-in to auth page", async () => {
  const h = harness({ token: null });
  await h.settle();
  assert.equal(h.api.getState().status, "signed-out");
  assert.equal(h.api.isOwnerAuthorized(), false);
  assert.equal(h.elements["enterprise-hq-ensure"].disabled, true);
  assert.equal(h.elements["enterprise-nav-sign-in"].href, "/nova/workspace/sign-in");
  assert.equal(h.elements["owner-account-sign-in"].href, "/nova/workspace/sign-in");
  assert.match(h.elements["owner-account-state-label"].textContent, /Signed Out/);
});

test("authorized owner unlocks controls after server verification", async () => {
  const h = harness({ token: "Bearer ok" });
  await h.api.refresh();
  assert.equal(h.api.getState().status, "signed-in");
  assert.equal(h.api.isOwnerAuthorized(), true);
  assert.equal(h.elements["enterprise-hq-ensure"].disabled, false);
  assert.match(h.elements["owner-account-identity"].textContent, /owner@amicor\.test/);
  assert.match(h.elements["owner-account-state-label"].textContent, /Signed In/);
  assert.ok(h.calls.includes("/api/auth/me"));
  assert.ok(h.calls.includes("/api/nova/work/enterprise/headquarters"));
});

test("403 owner gate stays locked with clear unauthorized message", async () => {
  const h = harness({ token: "Bearer other", hqStatus: 403 });
  await h.api.refresh();
  assert.equal(h.api.getState().status, "owner-denied");
  assert.equal(h.api.isOwnerAuthorized(), false);
  assert.equal(h.elements["enterprise-ops-cycle"].disabled, true);
  assert.match(h.elements["owner-account-detail"].textContent, /not the authorized Central Intelligence owner/);
});

test("401 during verification marks session expired", async () => {
  const h = harness({ token: "Bearer stale", meStatus: 401 });
  await h.api.refresh();
  assert.equal(h.api.getState().status, "session-expired");
  assert.equal(h.api.isOwnerAuthorized(), false);
  assert.match(h.elements["owner-account-state-label"].textContent, /Session Expired/);
});
