"""Corrective release checks for Workspace session auth and MoneyMaker webhook isolation."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.nova.moneymaker.payments import (
    stripe_signature_header,
    verify_webhook_signature,
    webhook_secret,
)
from app.core.nova.moneymaker.router import webhook_router

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static"
SESSION_JS = STATIC / "nova-owner-session.js"
SESSION_MANAGER_JS = STATIC / "ux" / "sessionManager.js"
COMMERCIAL_PAGE = STATIC / "nova-commercial-revenue" / "index.html"
MONEYMAKER_PAGE = STATIC / "nova-moneymaker" / "index.html"
FACTORY_PAGE = STATIC / "nova-software-factory" / "index.html"


def _jwt(exp: int) -> str:
    import base64

    def part(payload: dict) -> str:
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return f"{part({'alg': 'none'})}.{part({'sub': 'user-1', 'exp': exp})}.sig"


def test_owner_pages_use_workspace_session_reader() -> None:
    helper = SESSION_JS.read_text(encoding="utf-8")
    manager = SESSION_MANAGER_JS.read_text(encoding="utf-8")
    assert "amicor_session" in helper
    assert "amicor_identity" in helper
    assert "identity_without_session" in helper
    assert "runtimeCompatible" in helper
    assert "AmiCorSession" in helper
    assert ".getAccessToken" not in helper
    assert "runtimeCompatible" in manager
    assert "_sessionGeneration" in manager
    for page in (COMMERCIAL_PAGE, MONEYMAKER_PAGE, FACTORY_PAGE):
        html = page.read_text(encoding="utf-8")
        assert "/static/ux/sessionManager.js" in html
        assert "/static/nova-owner-session.js" in html
        assert html.index("/static/ux/sessionManager.js") < html.index("/static/nova-owner-session.js")
        assert "amicor_token" not in html
        assert "localStorage.getItem(\"access_token\")" not in html
        assert "Sign in through Workspace" in html
        assert "/workspace" in html


def test_workspace_session_reader_rejects_identity_alone_and_expiry() -> None:
    script = r"""
require(process.argv[4]);
const session = require(process.argv[1]);
function store(map) {
  return {
    getItem(key) { return Object.prototype.hasOwnProperty.call(map, key) ? map[key] : null; },
    setItem(key, value) { map[key] = String(value); },
    removeItem(key) { delete map[key]; },
  };
}
const now = 1_700_000_000_000;
const token = process.argv[2];
const expired = process.argv[3];
const validSession = JSON.stringify({ id: "sess_1", expiresAt: now + 60_000, runtimeHost: "example.test" });
const expiredSession = JSON.stringify({ id: "sess_1", expiresAt: now - 1, runtimeHost: "example.test" });
const identity = JSON.stringify({ email: "owner@example.test", role: "admin", accessToken: token });
const identityOnly = session.readWorkspaceSession(store({ amicor_identity: identity }), now);
const sessionOnly = session.readWorkspaceSession(store({ amicor_session: validSession }), now);
const expiredRecord = session.readWorkspaceSession(store({ amicor_session: expiredSession, amicor_identity: identity }), now);
const expiredToken = session.readWorkspaceSession(store({
  amicor_session: validSession,
  amicor_identity: JSON.stringify({ email: "owner@example.test", accessToken: expired }),
}), now);
const valid = session.readWorkspaceSession(store({ amicor_session: validSession, amicor_identity: identity }), now);
const noToken = session.readWorkspaceSession(store({
  amicor_session: validSession,
  amicor_identity: JSON.stringify({ email: "owner@example.test", role: "admin" }),
}), now);
console.log(JSON.stringify({ identityOnly, sessionOnly, expiredRecord, expiredToken, valid, noToken }));
"""
    now = 1_700_000_000
    result = subprocess.run(
        ["node", "-e", script, str(SESSION_JS), _jwt(now + 3600), _jwt(now - 10), str(SESSION_MANAGER_JS)],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)
    assert payload["identityOnly"]["authenticated"] is False
    assert payload["identityOnly"]["reason"] == "identity_without_session"
    assert payload["identityOnly"]["token"] == ""
    assert payload["sessionOnly"]["reason"] == "missing_identity"
    assert payload["expiredRecord"]["reason"] == "session_expired"
    assert payload["expiredToken"]["reason"] == "token_expired"
    assert payload["expiredToken"]["authenticated"] is False
    assert payload["noToken"]["reason"] == "identity_without_token"
    assert payload["valid"]["authenticated"] is True
    assert payload["valid"]["token"]


def _run_owner_session_script(script: str, *args: str) -> dict:
    result = subprocess.run(
        ["node", "-e", script, str(SESSION_JS), str(SESSION_MANAGER_JS), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def test_owner_session_reuses_workspace_runtime_host_validation() -> None:
    script = r"""
const memory = {};
global.localStorage = {
  getItem(key) { return Object.prototype.hasOwnProperty.call(memory, key) ? memory[key] : null; },
  setItem(key, value) { memory[key] = String(value); },
  removeItem(key) { delete memory[key]; },
};
global.sessionStorage = global.localStorage;
global.window = global;
global.location = { host: "amicor-health-isf.onrender.com" };
require(process.argv[2]);
const session = require(process.argv[1]);
const now = Date.now();
const token = process.argv[3];
function write(host) {
  memory.amicor_session = JSON.stringify({ id: "sess_host", expiresAt: now + 60_000, runtimeHost: host });
  memory.amicor_identity = JSON.stringify({ email: "owner@example.test", accessToken: token, runtimeHost: host });
  memory.amicor_runtime_marker = JSON.stringify({ runtimeHost: host });
}
write("amicor-health-isf.onrender.com");
const sameHost = session.readWorkspaceSession(localStorage, now);
write("amicor-health-isf-py.onrender.com");
const otherHost = session.readWorkspaceSession(localStorage, now);
memory.amicor_session = JSON.stringify({ id: "sess_host", expiresAt: now + 60_000, runtimeHost: "amicor-health-isf.onrender.com" });
memory.amicor_identity = JSON.stringify({ email: "owner@example.test", accessToken: token, runtimeHost: "amicor-health-isf-py.onrender.com" });
memory.amicor_runtime_marker = JSON.stringify({ runtimeHost: "amicor-health-isf.onrender.com" });
const identityHost = session.readWorkspaceSession(localStorage, now);
console.log(JSON.stringify({ sameHost, otherHost, identityHost }));
"""
    now = int(__import__("time").time())
    payload = _run_owner_session_script(script, _jwt(now + 3600))
    assert payload["sameHost"]["authenticated"] is True
    assert payload["otherHost"]["authenticated"] is False
    assert payload["otherHost"]["reason"] == "runtime_mismatch"
    assert payload["identityHost"]["authenticated"] is False
    assert payload["identityHost"]["reason"] == "runtime_mismatch"


def test_refresh_persists_replacement_token_and_shares_one_request() -> None:
    script = r"""
const memory = {};
global.localStorage = {
  getItem(key) { return Object.prototype.hasOwnProperty.call(memory, key) ? memory[key] : null; },
  setItem(key, value) { memory[key] = String(value); },
  removeItem(key) { delete memory[key]; },
};
global.sessionStorage = {
  getItem() { return null; },
  setItem() {},
  removeItem() {},
};
global.window = global;
global.location = { host: "amicor-health-isf.onrender.com" };
let refreshCalls = 0;
const nextAccess = process.argv[3];
global.fetch = async function () {
  refreshCalls += 1;
  await new Promise((resolve) => setTimeout(resolve, 40));
  return {
    ok: true,
    status: 200,
    json: async () => ({
      access_token: nextAccess,
      refresh_token: "refresh-replaced",
      expires_in: 3600,
    }),
  };
};
const manager = require(process.argv[2]);
const session = require(process.argv[1]);
const expired = process.argv[4];
memory.amicor_session = JSON.stringify({
  id: "sess_refresh",
  expiresAt: Date.now() + 60_000,
  runtimeHost: "amicor-health-isf.onrender.com",
});
memory.amicor_identity = JSON.stringify({
  email: "owner@example.test",
  accessToken: expired,
  refreshToken: "refresh-original",
  runtimeHost: "amicor-health-isf.onrender.com",
});
Promise.all([session.accessToken(), session.accessToken()]).then((tokens) => {
  const identity = JSON.parse(memory.amicor_identity);
  console.log(JSON.stringify({
    refreshCalls,
    tokensMatch: tokens[0] === nextAccess && tokens[1] === nextAccess,
    refreshToken: identity.refreshToken,
    accessToken: identity.accessToken,
    restored: manager.restore() && manager.restore().sessionId,
  }));
}).catch((error) => {
  console.error(error);
  process.exit(1);
});
"""
    now = int(__import__("time").time())
    payload = _run_owner_session_script(script, _jwt(now + 3600), _jwt(now - 30))
    assert payload["refreshCalls"] == 1
    assert payload["tokensMatch"] is True
    assert payload["refreshToken"] == "refresh-replaced"
    assert payload["accessToken"]
    assert payload["restored"] == "sess_refresh"


def test_in_flight_refresh_cannot_restore_logged_out_session() -> None:
    script = r"""
const memory = {};
global.localStorage = {
  getItem(key) { return Object.prototype.hasOwnProperty.call(memory, key) ? memory[key] : null; },
  setItem(key, value) { memory[key] = String(value); },
  removeItem(key) { delete memory[key]; },
};
global.sessionStorage = {
  getItem() { return null; },
  setItem() {},
  removeItem() {},
};
global.window = global;
global.location = { host: "amicor-health-isf.onrender.com" };
let releaseRefresh;
const refreshStarted = new Promise((resolve) => { releaseRefresh = resolve; });
let finishRefresh;
const refreshGate = new Promise((resolve) => { finishRefresh = resolve; });
global.fetch = async function (url) {
  if (String(url).indexOf("/api/auth/refresh") !== -1) {
    releaseRefresh();
    await refreshGate;
    return {
      ok: true,
      status: 200,
      json: async () => ({
        access_token: process.argv[3],
        refresh_token: "refresh-after-logout",
        expires_in: 3600,
      }),
    };
  }
  return { ok: true, status: 200, json: async () => ({ status: "logged out" }) };
};
require(process.argv[2]);
const session = require(process.argv[1]);
memory.amicor_session = JSON.stringify({
  id: "sess_logout",
  expiresAt: Date.now() + 60_000,
  runtimeHost: "amicor-health-isf.onrender.com",
});
memory.amicor_identity = JSON.stringify({
  email: "owner@example.test",
  accessToken: process.argv[4],
  refreshToken: "refresh-original",
  runtimeHost: "amicor-health-isf.onrender.com",
});
const pending = session.accessToken();
refreshStarted.then(async () => {
  await session.logout();
  finishRefresh();
  const token = await pending;
  console.log(JSON.stringify({
    token,
    session: memory.amicor_session || null,
    identity: memory.amicor_identity || null,
    marker: memory.amicor_runtime_marker || null,
  }));
}).catch((error) => {
  console.error(error);
  process.exit(1);
});
"""
    now = int(__import__("time").time())
    payload = _run_owner_session_script(script, _jwt(now + 3600), _jwt(now - 30))
    assert payload["token"] == ""
    assert payload["session"] is None
    assert payload["identity"] is None
    assert payload["marker"] is None


def test_moneymaker_webhook_secret_ignores_connect_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STRIPE_MONEYMAKER_WEBHOOK_SECRET", raising=False)
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_connect_only")
    assert webhook_secret() == ""
    payload = b'{"id":"evt_connect"}'
    header = stripe_signature_header(payload, "whsec_connect_only")
    checked = verify_webhook_signature(payload, header)
    assert checked["ok"] is False
    assert checked["error"] == "webhook_not_configured"

    monkeypatch.setenv("STRIPE_MONEYMAKER_WEBHOOK_SECRET", "whsec_moneymaker_only")
    assert webhook_secret() == "whsec_moneymaker_only"
    dedicated = stripe_signature_header(payload, "whsec_moneymaker_only")
    assert verify_webhook_signature(payload, dedicated)["ok"] is True
    assert verify_webhook_signature(payload, header)["ok"] is False


def test_moneymaker_webhook_http_rejects_connect_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STRIPE_MONEYMAKER_WEBHOOK_SECRET", raising=False)
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_connect_only")
    app = FastAPI()
    app.include_router(webhook_router)
    client = TestClient(app)
    payload = b'{"id":"evt_http","type":"checkout.session.completed","livemode":false}'
    response = client.post(
        "/api/nova/moneymaker/webhook",
        content=payload,
        headers={"stripe-signature": stripe_signature_header(payload, "whsec_connect_only")},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "webhook_not_configured"
