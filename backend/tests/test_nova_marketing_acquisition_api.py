"""Authenticated Marketing Acquisition API — must return HTTP 200, never leak secrets."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_CI_OWNER_HEADER_REQUIRED"] = "true"
os.environ.setdefault("TESTING", "true")

from app.auth import UserContext
from app.core.nova.central_intelligence.router import require_ci_owner
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.db.session import get_db
from app.main import app

OWNER_ORG = "org-mkt-api"
OWNER_USER = UserContext(
    user_id="owner-mkt-1",
    email="admin@amicor.local",
    role="admin",
    organization_id=OWNER_ORG,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    ensure_growth_agent_schema(bind=engine)
    session = sessionmaker(bind=engine)()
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


def test_marketing_acquisition_get_returns_200(client: TestClient):
    res = client.get("/api/nova/central-intelligence/marketing-acquisition")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["available"] is True
    assert body["live_email"] is False
    assert body["charge"] is False
    assert body["external_publishing_enabled"] is False
    assert body["organization_id"] == OWNER_ORG
    assert "connected_social_accounts" in body
    assert "google_ecosystem" in body
    assert "owner_authorization_workflow" in body
    assert body.get("maps_enabled") is False
    controls = body.get("owner_connection_controls") or {}
    assert "Metricool" in str((controls.get("metricool") or {}).get("service") or "Metricool")
    assert "METRICOOL_API_TOKEN" in ((controls.get("metricool") or {}).get("exact_credentials") or {}).get("required", [])
    assert (controls.get("google") or {}).get("maps_enabled") is False
    assert "successfully_connected requires" in str(controls.get("connection_status_rule") or "").lower()
    setup = body.get("connection_setup") or {}
    assert set(setup.get("states") or []) >= {
        "unconfigured",
        "authorized",
        "successfully_connected",
        "failed",
        "expired",
    }
    for row in (body.get("connected_social_accounts") or []) + (body.get("google_ecosystem") or []):
        assert "connection_state" in row
        if row.get("connection_state") == "unconfigured":
            assert row.get("operational") is not True
    blob = res.text
    assert "ya29." not in blob
    assert "-----BEGIN" not in blob
    assert "Bearer ya29" not in blob
    assert '"access_token": "' not in blob
    assert '"refresh_token": "' not in blob


def test_marketing_acquisition_requires_auth():
    bare = TestClient(app)
    app.dependency_overrides.pop(require_ci_owner, None)
    res = bare.get("/api/nova/central-intelligence/marketing-acquisition")
    assert res.status_code in {401, 403, 422}
