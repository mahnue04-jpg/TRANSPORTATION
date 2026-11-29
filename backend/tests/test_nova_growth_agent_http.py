"""HTTP smoke: page route, flag gate, authenticated synthetic demo path."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ["NOVA_GROWTH_AGENT_DEMO_MODE"] = "true"
os.environ["NOVA_GROWTH_AGENT_WIDGET_ENABLED"] = "true"
os.environ.setdefault("TESTING", "true")

from app.auth import SEED_PASSWORD, ensure_auth_schema, seed_default_users
from app.main import app


@pytest.fixture()
def client() -> TestClient:
    ensure_auth_schema()
    seed_default_users()
    return TestClient(app)


def _headers(client: TestClient, email: str = "admin@amicor.local") -> dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": SEED_PASSWORD})
    assert res.status_code == 200, res.text
    token = res.json().get("access_token") or res.json().get("token")
    assert token
    return {"Authorization": f"Bearer {token}"}


def test_growth_page_served(client: TestClient) -> None:
    res = client.get("/nova/growth")
    assert res.status_code == 200
    assert "Growth Agent" in res.text
    assert "Synthetic" in res.text or "synthetic" in res.text.lower()
    assert "Website inquiries" in res.text
    assert "Supervised package" in res.text


def test_customer_workspace_is_closed_and_tenant_scoped(client: TestClient) -> None:
    headers = _headers(client)
    workspace = client.get("/api/nova/growth-agent/customer/workspace", headers=headers)
    assert workspace.status_code == 200, workspace.text
    body = workspace.json()
    assert body["package"] == "supervised_intake"
    assert body["entitled"] is False
    assert body["charge"] is False
    assert body["sales_enabled"] is False
    assert body["external_messaging"] is False
    denied = client.get(
        "/api/nova/growth-agent/customer/workspace",
        headers=headers,
        params={"organization_id": "other-tenant"},
    )
    assert denied.status_code == 403
    checkout = client.post("/api/nova/growth-agent/customer/checkout", headers=headers, json={})
    assert checkout.status_code == 200, checkout.text
    prepared = checkout.json()
    assert prepared["charge"] is False
    assert prepared["stripe_called"] is False
    assert prepared["paid"] is False
    assert prepared["amount_cents"] == 7900
    assert prepared["pricing_status"] == "approved_test"
    assert prepared["trial_days"] == 0
    assert prepared["url"] is None
    activated = client.post("/api/nova/growth-agent/customer/subscription/activate", headers=headers, json={})
    assert activated.status_code == 409
    assert activated.json()["detail"]["error"] == "PAYMENT_REQUIRED"
    open_workspace = client.get("/api/nova/growth-agent/customer/workspace", headers=headers)
    assert open_workspace.status_code == 200
    assert open_workspace.json()["entitled"] is False
    assert open_workspace.json()["paid"] is False
    assert open_workspace.json()["monthly_price_usd"] == 79
    assert open_workspace.json()["sales_enabled"] is False
    canceled = client.post("/api/nova/growth-agent/customer/subscription/cancel", headers=headers, json={})
    assert canceled.status_code == 200, canceled.text
    closed = client.get("/api/nova/growth-agent/customer/workspace", headers=headers)
    assert closed.json()["entitled"] is False
    assert closed.json()["entitlement_reason"] == "subscription_canceled"
    webhook = client.post("/api/nova/growth-agent/billing/webhook", content=b"{}", headers={"stripe-signature": "invalid"})
    assert webhook.status_code == 400
    customer = _headers(client, email="dispatcher@amicor.local")
    customer_workspace = client.get("/api/nova/growth-agent/customer/workspace", headers=customer)
    assert customer_workspace.status_code in {200, 403}
    if customer_workspace.status_code == 200:
        assert customer_workspace.json()["charge"] is False
        assert customer_workspace.json()["entitled"] is False
    customer_checkout = client.post(
        "/api/nova/growth-agent/customer/checkout",
        headers=customer,
        json={},
    )
    assert customer_checkout.status_code in {200, 403}
    if customer_checkout.status_code == 200:
        assert customer_checkout.json()["stripe_called"] is False
        assert customer_checkout.json()["charge"] is False


def test_flags_and_plans_authenticated(client: TestClient) -> None:
    headers = _headers(client)
    flags = client.get("/api/nova/growth-agent/flags", headers=headers)
    assert flags.status_code == 200
    body = flags.json()["flags"]
    assert body["REAL_SMS_SEND"] is False
    assert body["GROWTH_AGENT_ENABLED"] is True
    plans = client.get("/api/nova/growth-agent/plans", headers=headers)
    assert plans.status_code == 200
    assert plans.json()["subscriptions_enabled"] is False


@pytest.mark.parametrize("email", [
    "dispatcher@amicor.local",
    "driver@amicor.local",
])
def test_non_admin_cannot_read_growth_records(client: TestClient, email: str) -> None:
    headers = _headers(client, email=email)
    for route in ("/api/nova/growth-agent/health", "/api/nova/growth-agent/leads"):
        res = client.get(route, headers=headers)
        assert res.status_code == 403, (email, route, res.text)


def test_non_admin_cannot_mutate_growth_records(client: TestClient) -> None:
    headers = _headers(client, email="dispatcher@amicor.local")
    res = client.post("/api/nova/growth-agent/agent", headers=headers,
                      json={"paused": True})
    assert res.status_code == 403


def test_unauthenticated_api_rejected(client: TestClient) -> None:
    res = client.get("/api/nova/growth-agent/leads")
    assert res.status_code in {401, 403}


def test_disabled_flag_returns_404(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    monkeypatch.setenv("NOVA_GROWTH_AGENT_ENABLED", "false")
    # flags module reads env at call time for growth_agent_enabled
    from app.core.nova.growth_agent import flags as ga_flags

    monkeypatch.setattr(ga_flags, "growth_agent_enabled", lambda: False)
    headers = _headers(client)
    res = client.get("/api/nova/growth-agent/health", headers=headers)
    assert res.status_code == 404


def test_widget_chat_requires_widget_flag(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    monkeypatch.setenv("NOVA_GROWTH_AGENT_WIDGET_ENABLED", "false")
    res = client.post(
        "/api/nova/growth-agent/widget/chat",
        json={"token": "not-a-real-token", "message": "hi"},
    )
    assert res.status_code == 404
    detail = res.json()["detail"]
    assert "widget" in (detail if isinstance(detail, str) else str(detail)).lower()


def test_synthetic_demo_requires_demo_mode(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    from app.core.nova.growth_agent import flags as ga_flags

    monkeypatch.setattr(ga_flags, "demo_mode_enabled", lambda: False)
    headers = _headers(client)
    res = client.post("/api/nova/growth-agent/demo/synthetic", headers=headers, json={})
    assert res.status_code == 404
    assert "demo" in str(res.json().get("detail", "")).lower()


def test_http_journey_smoke_authenticated(client: TestClient) -> None:
    headers = _headers(client)
    profile = client.post(
        "/api/nova/growth-agent/profile",
        headers=headers,
        json={
            "business_name": "HTTP Journey Biz",
            "website": "https://journey.example",
            "timezone": "America/Chicago",
            "operating_hours": {"mon_fri": "09:00-17:00"},
            "services": [{"code": "consult", "name": "Consult", "duration_minutes": 30}],
            "faqs": [
                {
                    "id": "faq_hours",
                    "question": "Hours?",
                    "keywords": ["hours"],
                    "answer": "Mon–Fri 9–5.",
                }
            ],
            "contact_email": "owner@journey.example",
            "handoff_phone": "+15555550111",
            "escalation_settings": {"handoff_on_unknown": True},
            "activate": True,
        },
    )
    assert profile.status_code == 200, profile.text
    widget = client.post(
        "/api/nova/growth-agent/widget/installations",
        headers=headers,
        json={"domain": "journey.example"},
    )
    assert widget.status_code == 200, widget.text
    token = widget.json()["token"]
    chat = client.post(
        "/api/nova/growth-agent/widget/chat",
        headers={**headers, "Origin": "https://journey.example"},
        json={
            "token": token,
            "message": "What are your hours?",
            "visitor_name": "Pat Journey",
            "visitor_email": "pat.journey@example.com",
            "consent_transactional": True,
            "consent_marketing": True,
        },
    )
    assert chat.status_code == 200, chat.text
    body = chat.json()
    assert body["grounded"] is True
    contact_id = body["contact_id"]
    assert contact_id
    lead = client.patch(
        f"/api/nova/growth-agent/leads/{contact_id}",
        headers=headers,
        json={"lead_state": "contacted", "notes": "HTTP journey"},
    )
    assert lead.status_code == 200, lead.text
    analytics = client.get("/api/nova/growth-agent/analytics?days=30", headers=headers)
    assert analytics.status_code == 200
    assert analytics.json()["inquiries"] >= 1
    health = client.get("/api/nova/growth-agent/health", headers=headers)
    assert health.status_code == 200
    assert health.json()["live_flags"]["sms"] is False


def test_counts_endpoint_owner_only_and_pii_free(client: TestClient) -> None:
    path = "/api/nova/growth-agent/counts"
    assert client.get(path).status_code in {401, 403}
    denied = client.get(path, headers=_headers(client, "dispatcher@amicor.local"))
    assert denied.status_code == 403
    response = client.get(path, headers=_headers(client))
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"counts"}
    assert set(body["counts"]) == {"leads", "conversations", "appointments"}
    assert all(type(value) is int and value >= 0 for value in body["counts"].values())
    assert "email" not in response.text.lower()
    assert "display_name" not in response.text


def test_counts_get_does_not_initialize_growth_service(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    from app.core.nova.growth_agent.service import GrowthAgentService

    def forbidden_init(*args, **kwargs):
        raise AssertionError("Count summary must not initialize GrowthAgentService or change schema")

    monkeypatch.setattr(GrowthAgentService, "__init__", forbidden_init)
    response = client.get("/api/nova/growth-agent/counts", headers=_headers(client))
    assert response.status_code == 200, response.text
    assert set(response.json()["counts"]) == {"leads", "conversations", "appointments"}
