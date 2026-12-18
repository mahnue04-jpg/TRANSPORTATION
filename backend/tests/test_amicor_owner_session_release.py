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
COMMERCIAL_PAGE = STATIC / "nova-commercial-revenue" / "index.html"
MONEYMAKER_PAGE = STATIC / "nova-moneymaker" / "index.html"


def _jwt(exp: int) -> str:
    import base64

    def part(payload: dict) -> str:
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return f"{part({'alg': 'none'})}.{part({'sub': 'user-1', 'exp': exp})}.sig"


def test_owner_pages_use_workspace_session_reader() -> None:
    helper = SESSION_JS.read_text(encoding="utf-8")
    assert "amicor_session" in helper
    assert "amicor_identity" in helper
    assert "identity_without_session" in helper
    for page in (COMMERCIAL_PAGE, MONEYMAKER_PAGE):
        html = page.read_text(encoding="utf-8")
        assert "/static/nova-owner-session.js" in html
        assert "amicor_token" not in html
        assert "localStorage.getItem(\"access_token\")" not in html
        assert "Sign in through Workspace" in html
        assert "/workspace" in html


def test_workspace_session_reader_rejects_identity_alone_and_expiry() -> None:
    script = r"""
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
        ["node", "-e", script, str(SESSION_JS), _jwt(now + 3600), _jwt(now - 10)],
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
