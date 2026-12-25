"""Consolidated acceptance checks for webhook isolation, dashboards, and owner pages."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.nova.moneymaker.payments import (
    stripe_signature_header,
    verify_webhook_signature,
    webhook_secret,
)

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "static" / "modules" / "health_isf" / "health-isf.js"
GROWTH_PAGE = ROOT.parent / "apps" / "nova-growth-customer-pilot" / "app" / "page.js"
ROUTES = ROOT / "app" / "modules" / "health_isf" / "routes.py"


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


def test_both_enterprise_dashboards_use_four_divisions() -> None:
    dashboard = DASHBOARD.read_text(encoding="utf-8")
    growth = GROWTH_PAGE.read_text(encoding="utf-8")
    routes = ROUTES.read_text(encoding="utf-8")
    for title in (
        "Revenue",
        "Enterprise Management",
        "Software and Engineering",
        "Financial Intelligence",
    ):
        assert title in dashboard
        assert title in growth
    assert "enterprise_divisions" in routes
    assert "renderEnterpriseDivisions" in dashboard
    assert "software_and_engineering" in routes
    commercial = (ROOT / "static" / "nova-commercial-revenue" / "index.html").read_text(encoding="utf-8")
    moneymaker = (ROOT / "static" / "nova-moneymaker" / "index.html").read_text(encoding="utf-8")
    for page in (commercial, moneymaker):
        assert "amicor_token" not in page
        assert "AmiCorOwnerSession.accessToken" in page
        assert "/workspace" in page
    factory = (ROOT / "static" / "nova-software-factory" / "index.html").read_text(encoding="utf-8")
    assert "amicor_token" not in factory
    assert "AmiCorOwnerSession.accessToken" in factory
    assert "pricing is authorized for LIVE checkout when safeguards pass" not in growth
    assert "Stripe LIVE stays off until owner authorization" in growth
    assert "dash?.stripe_live_authorized" in growth
