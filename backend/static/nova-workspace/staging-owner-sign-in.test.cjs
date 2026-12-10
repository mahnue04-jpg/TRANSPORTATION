const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const script = fs.readFileSync(path.join(__dirname, "staging-owner-sign-in.js"), "utf8");

function harness({ fetchImpl }) {
  const handlers = {};
  const status = { textContent: "" };
  const password = { value: "secret" };
  const email = { value: "owner@example.com" };
  const submit = { disabled: false };
  const form = {
    querySelector(sel) {
      if (sel === 'button[type="submit"]' || sel === "button") return submit;
      return null;
    },
    addEventListener(event, fn) {
      handlers[event] = fn;
    }
  };
  const document = {
    querySelector(sel) {
      if (sel === "#signin") return form;
      if (sel === "#status") return status;
      if (sel === "#password") return password;
      if (sel === "#email") return email;
      return null;
    }
  };
  const started = [];
  const assigned = [];
  vm.runInNewContext(script, {
    document,
    window: {
      AmiCorSession: {
        start(payload) { started.push(payload); }
      }
    },
    fetch: fetchImpl,
    AbortController,
    setTimeout(fn, ms) { return setTimeout(fn, Math.min(ms, 5)); },
    clearTimeout,
    location: { assign(url) { assigned.push(url); } }
  });
  return {
    status,
    submit,
    password,
    started,
    assigned,
    submitForm() {
      return handlers.submit({ preventDefault() {} });
    }
  };
}

test("invalid credentials surface status and re-enable button", async () => {
  const h = harness({
    fetchImpl: async () => ({
      ok: false,
      status: 401,
      json: async () => ({ detail: "Invalid email or password" })
    })
  });
  await h.submitForm();
  assert.match(h.status.textContent, /Sign-in rejected/);
  assert.equal(h.submit.disabled, false);
  assert.equal(h.started.length, 0);
});

test("non-JSON success body does not leave button disabled", async () => {
  const h = harness({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => { throw new Error("no json"); }
    })
  });
  await h.submitForm();
  assert.match(h.status.textContent, /incomplete|Unable/i);
  assert.equal(h.submit.disabled, false);
});

test("timeout aborts hung login and restores the button", async () => {
  const h = harness({
    fetchImpl: (_url, opts) => new Promise((_resolve, reject) => {
      opts.signal.addEventListener("abort", () => {
        const err = new Error("aborted");
        err.name = "AbortError";
        reject(err);
      });
    })
  });
  const pending = h.submitForm();
  await pending;
  assert.match(h.status.textContent, /timed out/i);
  assert.equal(h.submit.disabled, false);
});

test("valid session starts AmiCorSession and opens workspace", async () => {
  const h = harness({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => ({
        user_id: "u1",
        email: "owner@example.com",
        display_name: "Owner",
        role: "admin",
        access_token: "tok",
        refresh_token: "ref",
        organization_id: "org",
        authorized_roles: ["admin"]
      })
    })
  });
  await h.submitForm();
  assert.equal(h.started.length, 1);
  assert.equal(h.started[0].accessToken, "tok");
  assert.deepEqual(h.assigned, ["/nova/workspace"]);
  assert.equal(h.password.value, "");
  assert.equal(h.submit.disabled, false);
});
