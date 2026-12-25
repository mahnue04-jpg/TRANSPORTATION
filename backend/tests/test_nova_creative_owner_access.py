"""Internal Creative Studio access and enterprise strip contracts."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.nova.creative_studio.router import _require_owner
from app.core.nova.creative_studio.studio_checkout import studio_live_stripe_enabled

ROOT = Path(__file__).resolve().parents[1]
STRIP = (ROOT / "static" / "modules" / "health_isf" / "health-isf.js").read_text(encoding="utf-8")


def test_signed_in_customer_cannot_open_production_tools(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("NOVA_V3_OWNER_EMAILS", raising=False)
    with pytest.raises(HTTPException) as exc:
        _require_owner(SimpleNamespace(email="customer@example.invalid", user_id="customer-1"))
    assert exc.value.status_code == 403


def test_owner_email_keeps_production_access(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("NOVA_V3_OWNER_EMAILS", "owner@amicor.test")
    _require_owner(SimpleNamespace(email="owner@amicor.test", user_id="owner-1"))


def test_direct_api_rejects_anonymous_and_signed_in_customers(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("NOVA_V3_OWNER_EMAILS", "owner@amicor.test")
    from fastapi.testclient import TestClient

    from app.auth import SEED_PASSWORD, ensure_auth_schema, seed_default_users
    from app.main import app

    ensure_auth_schema()
    seed_default_users()
    client = TestClient(app)
    anonymous = client.get("/api/nova/creative/projects")
    assert anonymous.status_code == 401
    login = client.post(
        "/api/auth/login",
        json={"email": "dispatcher@amicor.local", "password": SEED_PASSWORD},
    )
    assert login.status_code == 200, login.text
    customer = client.get(
        "/api/nova/creative/projects",
        headers={"Authorization": "Bearer " + login.json()["access_token"]},
    )
    assert customer.status_code == 403


def test_live_billing_stays_disabled_without_an_explicit_flag(monkeypatch):
    monkeypatch.delenv("NOVA_CREATIVE_STRIPE_LIVE_ENABLED", raising=False)
    assert studio_live_stripe_enabled() is False


def test_enterprise_strip_keeps_creative_status_when_dispatch_snapshot_is_stale():
    assert "renderNovaCreativeEnterpriseStrip(enterpriseReady ? enterprise : {})" not in STRIP
    assert "state.enterpriseDashboard && !state.hydration.enterpriseDashboardError ? enterprise : {}" in STRIP
    assert "paidMotion === 'owner_approval_required' ? 'ok' : 'warn'" in STRIP
    assert 'href="/api/nova/commercial-products"' not in STRIP
