"""Security and regression coverage for CI Google OAuth (read-only, org-bound)."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_CI_OWNER_HEADER_REQUIRED"] = "true"
os.environ.setdefault("TESTING", "true")
os.environ["GOOGLE_CLIENT_ID"] = "test-google-client-id.apps.googleusercontent.com"
os.environ["GOOGLE_CLIENT_SECRET"] = "test-google-client-secret"
os.environ["NOVA_CI_GOOGLE_BOUND_ORG_ID"] = "org-oauth-1"
os.environ["NOVA_CI_GOOGLE_OAUTH_PUBLISHING_STATUS"] = "testing"
os.environ["RENDER_EXTERNAL_URL"] = "https://nova-growth-validation-490.onrender.com"
os.environ["GOOGLE_MAPS_READ_ENABLED"] = "false"

from app.auth import UserContext
from app.core.nova.central_intelligence.marketing_acquisition import google_oauth as goauth
from app.core.nova.central_intelligence.router import require_ci_owner
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.db.models import Base, IntegrationAccount, User
from app.db.session import get_db
from app.main import app

OWNER_ORG = "org-oauth-1"
OTHER_ORG = "org-oauth-other"
OWNER_USER = UserContext(
    user_id="owner-oauth-1",
    email="admin@amicor.local",
    role="admin",
    organization_id=OWNER_ORG,
)
OTHER_USER = UserContext(
    user_id="owner-oauth-2",
    email="other@amicor.local",
    role="admin",
    organization_id=OTHER_ORG,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    ensure_growth_agent_schema(bind=engine)
    # Ensure integrations table exists even if Base subset differs.
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS platform_integrations (
                  id VARCHAR(36) PRIMARY KEY,
                  user_id VARCHAR(36) NOT NULL,
                  service VARCHAR(32) NOT NULL,
                  provider VARCHAR(32) NOT NULL,
                  account_email VARCHAR(320),
                  access_token TEXT,
                  refresh_token TEXT,
                  token_expires_at DATETIME,
                  scopes TEXT,
                  meta_json TEXT,
                  created_at DATETIME,
                  updated_at DATETIME
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS platform_users (
                  id VARCHAR(36) PRIMARY KEY,
                  email VARCHAR(320),
                  role VARCHAR(64),
                  organization_id VARCHAR(36),
                  is_active BOOLEAN,
                  is_verified BOOLEAN,
                  created_at DATETIME,
                  last_login DATETIME,
                  password_hash VARCHAR(256)
                )
                """
            )
        )
    session = sessionmaker(bind=engine)()
    session.add(
        User(
            id=OWNER_USER.user_id,
            email=OWNER_USER.email,
            hashed_password="test-hash",
            role="admin",
            organization_id=OWNER_ORG,
            is_active=True,
            is_verified=True,
        )
    )
    session.add(
        User(
            id=OTHER_USER.user_id,
            email=OTHER_USER.email,
            hashed_password="test-hash",
            role="admin",
            organization_id=OTHER_ORG,
            is_active=True,
            is_verified=True,
        )
    )
    session.commit()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db):
    def _override_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[require_ci_owner] = lambda: OWNER_USER
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(require_ci_owner, None)


def test_exact_redirect_uri():
    uri = goauth.exact_authorized_redirect_uri()
    assert uri == "https://nova-growth-validation-490.onrender.com/api/ecosystem/oauth/callback"


def test_scopes_are_readonly_only():
    scopes = goauth.scopes_for_connectors(["gmail", "drive", "calendar", "ga4", "search_console"])
    blob = " ".join(scopes).lower()
    assert "gmail.readonly" in blob
    assert "drive.readonly" in blob
    assert "calendar.readonly" in blob
    assert "analytics.readonly" in blob
    assert "webmasters.readonly" in blob
    assert "gmail.send" not in blob
    assert "calendar.events" not in blob
    assert "/auth/drive " not in (blob + " ")
    assert "maps" not in blob


def test_start_requires_matching_bound_org(db):
    os.environ["NOVA_CI_GOOGLE_BOUND_ORG_ID"] = OTHER_ORG
    try:
        result = goauth.start_google_oauth(
            db,
            organization_id=OWNER_ORG,
            user_id=OWNER_USER.user_id,
        )
        assert result["ok"] is False
        assert result["error"] == "organization_not_bound"
    finally:
        os.environ["NOVA_CI_GOOGLE_BOUND_ORG_ID"] = OWNER_ORG


def test_start_and_callback_roundtrip(client: TestClient, db, monkeypatch):
    started = client.post(
        "/api/nova/central-intelligence/google-oauth/start",
        json={"connectors": ["gmail", "drive", "calendar", "ga4", "search_console"]},
    )
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["ok"] is True
    assert body["authorized_redirect_uri"].endswith("/api/ecosystem/oauth/callback")
    assert "authorization_url" in body
    assert body["publishing"]["testing_mode"] is True
    assert body["publishing"]["permanent_autonomous_operation"] is False
    parsed = urlparse(body["authorization_url"])
    qs = parse_qs(parsed.query)
    assert qs["access_type"] == ["offline"]
    assert qs["prompt"] == ["consent"]
    assert qs["code_challenge_method"] == ["S256"]
    state = qs["state"][0]
    scope = qs["scope"][0]
    assert "gmail.send" not in scope
    assert "drive.readonly" in scope

    def _fake_exchange(**kwargs):
        return {
            "ok": True,
            "access_token": "ya29.fake-access",
            "refresh_token": "1//fake-refresh",
            "expires_in": 3600,
            "scope": scope,
        }

    monkeypatch.setattr(goauth, "_exchange_code", _fake_exchange)
    monkeypatch.setattr(goauth, "_fetch_account_email", lambda _t: "business@amicor.example")

    # SessionLocal inside ecosystem callback uses a different session — complete via module API.
    completed = goauth.complete_google_oauth_callback(db, code="auth-code", state=state)
    assert completed["ok"] is True, completed
    assert completed["refresh_token_stored"] is True
    assert "ya29." not in str(completed)
    assert "1//fake-refresh" not in str(completed)

    status = client.get("/api/nova/central-intelligence/google-oauth/status")
    assert status.status_code == 200
    st = status.json()
    assert st["connected"] is True
    assert st["refresh_token_present"] is True
    assert st["account_email_present"] is True
    assert "access_token" not in st
    assert "refresh_token" not in st
    assert st["publishing"]["testing_mode"] is True

    # Tenant isolation: other org must not see this connection.
    other = goauth.google_oauth_status(db, organization_id=OTHER_ORG, user_id=OTHER_USER.user_id)
    assert other["connected"] is False

    # Org-bound refresh available for schedule adapters.
    refresh = goauth.org_bound_refresh_token(db, organization_id=OWNER_ORG, actor_user_id=OWNER_USER.user_id)
    assert refresh == "1//fake-refresh"
    assert goauth.org_bound_refresh_token(db, organization_id=OTHER_ORG) is None

    # Idempotent replay of the same completed code succeeds without re-storing secrets in response.
    replay = goauth.complete_google_oauth_callback(db, code="auth-code", state=state)
    assert replay["ok"] is True
    assert replay.get("idempotent") is True
    assert "1//fake-refresh" not in str(replay)

    # Disconnect clears tokens.
    disconnected = client.post("/api/nova/central-intelligence/google-oauth/disconnect")
    assert disconnected.status_code == 200
    assert disconnected.json()["ok"] is True
    assert goauth.org_bound_refresh_token(db, organization_id=OWNER_ORG, actor_user_id=OWNER_USER.user_id) is None


def test_failed_exchange_allows_fresh_start(db, monkeypatch):
    started = goauth.start_google_oauth(
        db,
        organization_id=OWNER_ORG,
        user_id=OWNER_USER.user_id,
        connectors=["gmail", "drive"],
    )
    assert started["ok"] is True
    import json
    from app.db.models import IntegrationAccount

    pending = (
        db.query(IntegrationAccount)
        .filter(IntegrationAccount.service == "ci_google_oauth_pending")
        .first()
    )
    state = json.loads(pending.meta_json)["oauth_state"]

    monkeypatch.setattr(
        goauth,
        "_exchange_code",
        lambda **kwargs: {"ok": False, "error": "token_exchange_http_400", "detail": "invalid_grant"},
    )
    failed = goauth.complete_google_oauth_callback(db, code="bad-code", state=state)
    assert failed["ok"] is False
    assert failed.get("recovery") == "start_fresh_connect"
    assert failed.get("diagnostic", {}).get("tokens_stored") is False
    assert "invalid_grant" in str(failed.get("detail") or failed.get("error") or "") or failed.get("error")

    # Fresh start must recover — owner does not recreate Google Cloud credentials.
    restarted = goauth.start_google_oauth(
        db,
        organization_id=OWNER_ORG,
        user_id=OWNER_USER.user_id,
        connectors=["gmail", "drive"],
    )
    assert restarted["ok"] is True
    assert restarted.get("authorization_url")
    pending2 = (
        db.query(IntegrationAccount)
        .filter(IntegrationAccount.service == "ci_google_oauth_pending")
        .first()
    )
    meta2 = json.loads(pending2.meta_json)
    assert meta2.get("consumed") is False
    assert meta2.get("code_verifier")
    assert meta2.get("oauth_state") != state


def test_callback_http_endpoint_never_leaks_secrets(client: TestClient, db, monkeypatch):
    started = goauth.start_google_oauth(
        db,
        organization_id=OWNER_ORG,
        user_id=OWNER_USER.user_id,
        connectors=["gmail", "drive"],
    )
    state = None
    # Recover state from pending row.
    pending = (
        db.query(IntegrationAccount)
        .filter(IntegrationAccount.service == "ci_google_oauth_pending")
        .first()
    )
    import json

    meta = json.loads(pending.meta_json)
    state = meta["oauth_state"]

    monkeypatch.setattr(
        goauth,
        "_exchange_code",
        lambda **kwargs: {
            "ok": True,
            "access_token": "ya29.http-access",
            "refresh_token": "1//http-refresh",
            "expires_in": 3600,
            "scope": "https://www.googleapis.com/auth/gmail.readonly",
        },
    )
    monkeypatch.setattr(goauth, "_fetch_account_email", lambda _t: "biz@amicor.example")

    # Ecosystem callback uses SessionLocal — patch SessionLocal to our test session factory.
    from app import ecosystem as ecosystem_mod

    class _Ctx:
        def __enter__(self):
            return db

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(ecosystem_mod, "SessionLocal", lambda: _Ctx())
    res = client.get(f"/api/ecosystem/oauth/callback?code=abc&state={state}")
    assert res.status_code == 200
    assert "ya29." not in res.text
    assert "1//http-refresh" not in res.text
    assert "Google account connected" in res.text


def test_marketing_payload_includes_oauth_controls(client: TestClient):
    res = client.get("/api/nova/central-intelligence/marketing-acquisition")
    assert res.status_code == 200
    body = res.json()
    go = body.get("google_oauth") or {}
    assert go.get("authorized_redirect_uri", "").endswith("/api/ecosystem/oauth/callback")
    assert "google-oauth/start" in str(go.get("start_endpoint") or "")
    assert (go.get("publishing") or {}).get("testing_mode") is True
    controls = body.get("owner_connection_controls") or {}
    assert (controls.get("google") or {}).get("authorized_redirect_uri")
    assert "ya29." not in res.text
    assert "test-google-client-secret" not in res.text


def test_invalid_state_rejected(db):
    bad = goauth.complete_google_oauth_callback(db, code="x", state="not.valid")
    assert bad["ok"] is False
    assert bad["error"] == "invalid_or_expired_state"


def test_expired_state_rejected(db):
    payload = {
        "uid": OWNER_USER.user_id,
        "org": OWNER_ORG,
        "nonce": "n",
        "connectors": ["gmail"],
        "redirect_uri": goauth.exact_authorized_redirect_uri(),
        "exp": int((datetime.now(timezone.utc) - timedelta(minutes=1)).timestamp()),
        "v": 1,
    }
    state = goauth._sign_state(payload)
    result = goauth.complete_google_oauth_callback(db, code="x", state=state)
    assert result["ok"] is False


def test_concurrent_callback_blocked_by_atomic_lease(db):
    """Second concurrent callback cannot exchange the same authorization code."""
    import json

    started = goauth.start_google_oauth(
        db,
        organization_id=OWNER_ORG,
        user_id=OWNER_USER.user_id,
        connectors=["gmail", "drive"],
    )
    assert started["ok"] is True
    pending = (
        db.query(IntegrationAccount)
        .filter(IntegrationAccount.service == "ci_google_oauth_pending")
        .first()
    )
    meta = json.loads(pending.meta_json)
    state = meta["oauth_state"]
    nonce = meta["oauth_nonce"]
    code = "same-auth-code"
    code_fp = goauth._code_fingerprint(code)
    state_fp = goauth._state_fingerprint(state)

    claimed, early, verifier = goauth._claim_exchange_lease_atomic(
        db,
        user_id=OWNER_USER.user_id,
        organization_id=OWNER_ORG,
        state=state,
        nonce=nonce,
        code_fp=code_fp,
        state_fp=state_fp,
    )
    assert early is None
    assert verifier
    assert claimed is not None
    lease_meta = json.loads(claimed.meta_json)
    assert lease_meta.get("exchange_in_progress") is True
    assert code_fp in (lease_meta.get("claimed_code_fps") or [])
    assert lease_meta.get("atomic_lease") is True

    # Concurrent callback while lease is active must not exchange the same code.
    second = goauth.complete_google_oauth_callback(db, code=code, state=state)
    assert second["ok"] is False
    assert second["error"] == "exchange_in_progress"
    assert (second.get("diagnostic") or {}).get("atomic_lease") is True

    # After lease expiry, the same claimed code still cannot be re-exchanged.
    lease_meta["exchange_lease_until_utc"] = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    claimed.meta_json = json.dumps(lease_meta)
    db.commit()
    third = goauth.complete_google_oauth_callback(db, code=code, state=state)
    assert third["ok"] is False
    assert third["error"] == "authorization_code_already_claimed"


def test_idempotent_success_requires_stored_credentials(db, monkeypatch):
    import json

    started = goauth.start_google_oauth(
        db,
        organization_id=OWNER_ORG,
        user_id=OWNER_USER.user_id,
        connectors=["gmail"],
    )
    assert started["ok"] is True
    pending = (
        db.query(IntegrationAccount)
        .filter(IntegrationAccount.service == "ci_google_oauth_pending")
        .first()
    )
    meta = json.loads(pending.meta_json)
    state = meta["oauth_state"]
    code = "cred-required-code"
    code_fp = goauth._code_fingerprint(code)
    state_fp = goauth._state_fingerprint(state)
    meta["completed"] = True
    meta["consumed"] = True
    meta["completed_code_fp"] = code_fp
    meta["completed_state_fp"] = state_fp
    meta["oauth_state"] = None
    pending.meta_json = json.dumps(meta)
    db.commit()

    # Fingerprints match but no org-bound credentials → must not report success.
    denied = goauth.complete_google_oauth_callback(db, code=code, state=state)
    assert denied["ok"] is False
    assert denied["error"] == "completed_without_stored_credentials"

    # Store credentials, then same fingerprints succeed idempotently.
    goauth._upsert_account(
        db,
        user_id=OWNER_USER.user_id,
        service="ci_google",
        provider="google",
        account_email="stored@amicor.example",
        access_token="ya29.stored",
        refresh_token="1//stored-refresh",
        token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        scopes="https://www.googleapis.com/auth/gmail.readonly",
        meta={"organization_id": OWNER_ORG, "connectors": ["gmail"]},
    )
    ok = goauth.complete_google_oauth_callback(db, code=code, state=state)
    assert ok["ok"] is True
    assert ok.get("idempotent") is True
    assert ok.get("refresh_token_stored") is True
    assert "1//stored-refresh" not in str(ok)


def test_failed_exchange_then_same_code_cannot_reclaim(db, monkeypatch):
    import json

    started = goauth.start_google_oauth(
        db,
        organization_id=OWNER_ORG,
        user_id=OWNER_USER.user_id,
        connectors=["gmail"],
    )
    pending = (
        db.query(IntegrationAccount)
        .filter(IntegrationAccount.service == "ci_google_oauth_pending")
        .first()
    )
    state = json.loads(pending.meta_json)["oauth_state"]
    monkeypatch.setattr(
        goauth,
        "_exchange_code",
        lambda **kwargs: {"ok": False, "error": "token_exchange_http_400", "detail": "invalid_grant"},
    )
    failed = goauth.complete_google_oauth_callback(db, code="spent-code", state=state)
    assert failed["ok"] is False

    # Same code cannot be exchanged again — claim fingerprint retained after failure.
    meta = json.loads(pending.meta_json)
    spent_fp = goauth._code_fingerprint("spent-code")
    assert spent_fp in (meta.get("claimed_code_fps") or []) or meta.get("exchange_attempt_code_fp") == spent_fp
    assert meta.get("consumed_reason") == "exchange_failed_code_spent"

    # Fresh authorization recovers a new PKCE session.
    restarted = goauth.start_google_oauth(
        db,
        organization_id=OWNER_ORG,
        user_id=OWNER_USER.user_id,
        connectors=["gmail"],
    )
    assert restarted["ok"] is True
    pending2 = (
        db.query(IntegrationAccount)
        .filter(IntegrationAccount.service == "ci_google_oauth_pending")
        .first()
    )
    meta2 = json.loads(pending2.meta_json)
    assert meta2.get("consumed") is False
    assert meta2.get("code_verifier")
    assert meta2.get("atomic_lease") is True
    assert meta2.get("claimed_code_fps") == []
