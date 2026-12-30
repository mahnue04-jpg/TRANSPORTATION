const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const js = fs.readFileSync(path.join(__dirname, "director-v2.js"), "utf8");
const css = fs.readFileSync(path.join(__dirname, "creative.css"), "utf8");
const creative = fs.readFileSync(path.join(__dirname, "creative.js"), "utf8");

function element(id) {
  return {
    id: id,
    textContent: "",
    hidden: id === "director-v2-panel" || id === "director-v2-next" || id === "director-v2-retry" || id === "director-v2-download-help",
    files: id === "director-v2-library-file" ? [] : undefined,
    disabled: false,
    value: "",
    innerHTML: "",
    className: "",
    attributes: id === "director-v2-panel" ? { hidden: "" } : {},
    children: [],
    style: {},
    dataset: {},
    classList: { add: function () {}, remove: function () {}, toggle: function () {} },
    setAttribute: function (name, value) {
      this.attributes[name] = String(value);
      if (name === "hidden") this.hidden = true;
      if (name === "aria-disabled") this.disabled = String(value) === "true";
    },
    getAttribute: function (name) { return this.attributes[name]; },
    hasAttribute: function (name) { return Object.prototype.hasOwnProperty.call(this.attributes, name); },
    removeAttribute: function (name) {
      delete this.attributes[name];
      if (name === "hidden") this.hidden = false;
    },
    toggleAttribute: function (name) {
      if (this.hasAttribute(name)) this.removeAttribute(name);
      else this.setAttribute(name, "");
    },
    listeners: [],
    addEventListener: function (name, fn) { this.listeners.push({ name: name, fn: fn }); },
    appendChild: function (child) { this.children.push(child); return child; },
    remove: function () {
      this.removed = true;
    },
    focus: function () {},
    click: function () {
      this.listeners.forEach(function (row) { if (row.name === "click") row.fn(); });
    },
    querySelectorAll: function () { return []; },
    querySelector: function (sel) {
      if (sel === "video") {
        return this.children.find(function (child) {
          return String(child.tagName || "").toLowerCase() === "video";
        }) || null;
      }
      if (sel === "[data-director-files]") {
        return this.children.find(function (child) {
          return child.attributes && Object.prototype.hasOwnProperty.call(child.attributes, "data-director-files");
        }) || null;
      }
      return null;
    },
    insertBefore: function (node) {
      this.children.unshift(node);
      return node;
    },
  };
}

function loadDirector(fetchImpl) {
  const nodes = {};
  const ids = [
    "director-v2-panel", "director-v2-toggle", "director-v2-body", "director-v2-status",
    "director-v2-next-action", "director-v2-guidance", "director-v2-download-help",
    "director-v2-missing", "director-v2-input", "director-v2-next", "director-v2-back",
    "director-v2-retry", "director-v2-cancel", "director-v2-start", "director-v2-demo",
    "director-v2-form", "director-v2-mode", "director-v2-category-list", "director-v2-stages",
    "director-v2-artifacts", "active-project-label", "director-v2-speak",
    "director-v2-library", "director-v2-library-form", "director-v2-library-file",
    "director-v2-library-role", "director-v2-library-authorized", "director-v2-library-upload",
    "director-v2-library-list", "director-v2-quality",
  ];
  ids.forEach(function (id) { nodes[id] = element(id); });
  const listeners = {};
  const store = {};
  const windowObj = {
    addEventListener: function (name, fn) {
      listeners[name] = listeners[name] || [];
      listeners[name].push(fn);
    },
    dispatchEvent: function (event) {
      (listeners[event.type] || []).forEach(function (fn) { fn(event); });
      return true;
    },
    CustomEvent: function (type, init) {
      this.type = type;
      this.detail = init && init.detail;
    },
  };
  const documentObj = {
    readyState: "complete",
    getElementById: function (id) { return nodes[id] || null; },
    querySelectorAll: function () { return []; },
    querySelector: function () { return null; },
    addEventListener: function () {},
    createElement: function (tag) {
      return Object.assign(element(tag), { tagName: String(tag).toUpperCase() });
    },
    body: { appendChild: function () {}, contains: function () { return true; } },
  };
  const context = {
    window: windowObj,
    document: documentObj,
    localStorage: {
      getItem: function (key) { return Object.prototype.hasOwnProperty.call(store, key) ? store[key] : null; },
      setItem: function (key, value) { store[key] = String(value); },
      removeItem: function (key) { delete store[key]; },
    },
    fetch: fetchImpl,
    FormData: function () { this.append = function () {}; },
    AbortController: function () {
      this.signal = { aborted: false };
      this.abort = function () { this.signal.aborted = true; };
    },
    URL: { createObjectURL: function () { return "blob:test"; }, revokeObjectURL: function () {} },
    setTimeout: function (fn) { return 0; },
    clearTimeout: function () {},
    console: console,
  };
  context.global = context;
  context.window.window = windowObj;
  context.window.document = documentObj;
  context.window.localStorage = context.localStorage;
  vm.createContext(context);
  vm.runInContext(js, context);
  return { context: context, nodes: nodes, listeners: listeners, store: store, window: windowObj };
}

test("sticky Director panel no longer covers the header", () => {
  assert.doesNotMatch(css, /position:\s*sticky;\s*bottom:\s*0/);
  assert.doesNotMatch(css, /\.studio-header\s*\{[^}]*position:\s*sticky/);
  assert.match(css, /min-height:\s*44px/);
});

test("Director uses session authFetch and does not rewind the same category", () => {
  const js = require("node:fs").readFileSync(require("node:path").join(__dirname, "director-v2.js"), "utf8");
  assert.match(js, /AmiCorSession/);
  assert.match(js, /authFetch/);
  assert.match(js, /lastState && lastState\.category === category/);
  assert.match(js, /data-director-files/);
  assert.match(js, /function renderArtifacts[\s\S]*list\.innerHTML = ""/);
  assert.doesNotMatch(js, /function renderArtifacts[\s\S]*host\.innerHTML = ""/);
  assert.match(js, /reason === "forced_refresh"/);
  assert.match(js, /stage === "rendering" && state\.status === "in_progress"/);
});

test("studio login remounts Director and skips repeat 403 guardrails", () => {
  assert.match(creative, /AmiCorDirectorV2\.boot/);
  assert.match(creative, /AmiCorDirectorV2\.teardown/);
  assert.match(creative, /studioOwnerDenied/);
  assert.match(creative, /isOwnerDeniedError/);
  assert.match(creative, /clearBanner/);
});

test("idle restored session keeps Cancel off, skips nameless artifacts, and 401 tears down", async () => {
  let calls = 0;
  const loaded = loadDirector(async function (url) {
    calls += 1;
    const path = String(url);
    if (path.includes("/status") && calls === 1) {
      return {
        ok: true,
        json: async function () {
          return {
            enabled: true,
            categories: [{ id: "social_media_video", label: "Social video" }],
          };
        },
      };
    }
    if (path.includes("/sessions/") && !path.includes("/actions")) {
      return {
        ok: true,
        json: async function () {
          return {
            id: "cdir_1",
            stage: "plan",
            status: "active",
            category: "social_media_video",
            stage_board: [{ id: "idea", status: "completed" }, { id: "plan", status: "in_progress" }],
            jobs: [{ kind: "retry", status: "ERROR" }],
            artifacts: [{ kind: "script", title: "Script" }],
            guidance: { next_action: "update_plan", next_action_label: "Review the production plan." },
          };
        },
      };
    }
    return {
      ok: false,
      status: 401,
      json: async function () { return { detail: "expired" }; },
    };
  });
  loaded.window.SpeechRecognition = function () {
    this.lang = "";
    this.start = function () {};
  };
  loaded.store.amicor_identity = JSON.stringify({ accessToken: "tenant-a" });
  loaded.store.amicor_nova_creative_director_v2_session = "cdir_1";
  const api = loaded.context.window.AmiCorDirectorV2;
  await api.boot();
  assert.equal(loaded.nodes["director-v2-panel"].hidden, false);
  assert.equal(loaded.nodes["director-v2-cancel"].disabled, true);
  assert.equal(loaded.nodes["director-v2-retry"].hidden, true);
  const files = loaded.nodes["director-v2-artifacts"].querySelector("[data-director-files]");
  assert.ok(files);
  assert.equal(files.children.length, 0);
  assert.equal(loaded.nodes["director-v2-speak"].hidden, false);
  loaded.store.amicor_nova_creative_director_v2_session = "cdir_1";
  await api.boot();
  assert.equal(loaded.nodes["director-v2-panel"].hidden, true);
  assert.equal(loaded.nodes["director-v2-cancel"].disabled, true);
});

test("generation bump drops stale Director responses", async () => {
  const calls = [];
  const loaded = loadDirector(async function (url) {
    calls.push(String(url));
    return {
      ok: false,
      status: 403,
      json: async function () { return { detail: "stale forbidden" }; },
    };
  });
  const api = loaded.context.window.AmiCorDirectorV2;
  assert.ok(api);
  const first = api.bumpGeneration();
  assert.equal(api.isCurrentGeneration(first), true);
  const second = api.bumpGeneration();
  assert.equal(api.isCurrentGeneration(first), false);
  assert.equal(api.isCurrentGeneration(second), true);
  loaded.store.amicor_identity = JSON.stringify({ accessToken: "tenant-a" });
  await api.boot();
  delete loaded.store.amicor_identity;
  loaded.window.dispatchEvent(new loaded.window.CustomEvent("amicor:session-invalid", { detail: { reason: "creative_studio_signout" } }));
  assert.equal(loaded.nodes["director-v2-panel"].hidden, true);
  assert.match(loaded.nodes["active-project-label"].textContent, /Sign in/i);
  assert.equal(loaded.store.amicor_nova_creative_director_v2_session, undefined);
});
