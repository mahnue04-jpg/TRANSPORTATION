"""Production-equivalent checks for the Growth commercial release.

Uses a local sqlite database only. Does not call Stripe or connect to
production or staging.
"""
from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient

from app.auth import SEED_PASSWORD, ensure_auth_schema, seed_default_users
from app.core.nova.growth_agent.live_release import live_price_creation_allowed
from app.core.nova.growth_agent.models import GaCustomerSubscription, GaWebsiteInquiry
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.supervised_billing import test_checkout_allowed as checkout_is_allowed
from app.core.nova.growth_agent.website_inquiries import inquiry_kind
from app.db.models import User as UserModel
from app.db.session import SessionLocal
from app.helpers import uuid4
from app.main import app

COMMERCIAL = Path(__file__).resolve().parents[1] / "migrations/versions/20261129_nova_growth_commercial.py"


def _load():
    spec = importlib.util.spec_from_file_location("growth_commercial_migration", COMMERCIAL)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _run(connection, module):
    operations = Operations(MigrationContext.configure(connection))
    original = module.op
    module.op = operations
    try:
        module.upgrade()
    finally:
        module.op = original


def test_commercial_migration_preserves_existing_rows_and_is_idempotent(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "production")
    monkeypatch.setenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED", "true")
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(sa.text(
            "CREATE TABLE nova_ops_subscriptions (id TEXT PRIMARY KEY, status TEXT)"
        ))
        connection.execute(sa.text(
            "INSERT INTO nova_ops_subscriptions (id, status) VALUES ('ops-1', 'live')"
        ))
        connection.execute(sa.text(
            """
            CREATE TABLE nova_ga_customer_subscriptions (
              id VARCHAR(36) PRIMARY KEY,
              organization_id VARCHAR(36) NOT NULL,
              actor_user_id VARCHAR(36) NOT NULL,
              package VARCHAR(40) NOT NULL,
              product VARCHAR(80) NOT NULL,
              status VARCHAR(20) NOT NULL,
              amount_cents INTEGER NOT NULL,
              currency VARCHAR(3) NOT NULL,
              pricing_status VARCHAR(40) NOT NULL,
              stripe_price_id VARCHAR(128),
              stripe_called BOOLEAN NOT NULL,
              charge BOOLEAN NOT NULL,
              paid BOOLEAN NOT NULL,
              livemode BOOLEAN NOT NULL,
              payload_json JSON NOT NULL,
              created_at DATETIME NOT NULL,
              updated_at DATETIME NOT NULL
            )
            """
        ))
        connection.execute(sa.text(
            """
            INSERT INTO nova_ga_customer_subscriptions (
              id, organization_id, actor_user_id, package, product, status,
              amount_cents, currency, pricing_status, stripe_called, charge,
              paid, livemode, payload_json, created_at, updated_at
            ) VALUES (
              'sub-1', 'org-1', 'user-1', 'supervised_intake',
              'nova_growth_supervised_intake', 'active', 7900, 'usd',
              'approved_test', 1, 0, 1, 0, '{}', '2026-11-29', '2026-11-29'
            )
            """
        ))
        module = _load()
        _run(connection, module)
        _run(connection, module)
        assert connection.execute(sa.text(
            "SELECT status FROM nova_ops_subscriptions WHERE id='ops-1'"
        )).scalar() == "live"
        paid, status = connection.execute(sa.text(
            "SELECT paid, status FROM nova_ga_customer_subscriptions WHERE id='sub-1'"
        )).one()
        assert paid in (1, True)
        assert status == "active"
        columns = {row[1] for row in connection.execute(sa.text(
            "PRAGMA table_info(nova_ga_customer_subscriptions)"
        ))}
        assert {"stripe_customer_id", "stripe_subscription_id", "stripe_checkout_session_id"} <= columns
        assert connection.execute(sa.text(
            "SELECT name FROM sqlite_master WHERE name='nova_ga_growth_payment_events'"
        )).scalar() == "nova_ga_growth_payment_events"
        inquiry_columns = {row[1] for row in connection.execute(sa.text(
            "PRAGMA table_info(nova_ga_website_inquiries)"
        ))}
        assert {"email", "company", "product", "message", "source"} <= inquiry_columns
    with pytest.raises(RuntimeError, match="downgrade is disabled"):
        module.downgrade()


def _client() -> TestClient:
    ensure_auth_schema()
    seed_default_users()
    return TestClient(app)


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _intake(client: TestClient, **overrides):
    body = {
        "receivedAt": datetime.now(timezone.utc).isoformat(),
        "name": "Ada Owner",
        "company": "North Works",
        "email": "ada@northworks.example",
        "phone": "6515550100",
        "industry": "Services",
        "companySize": "1-10",
        "product": "Nova Growth Agent",
        "message": "Please review supervised intake for one organization.",
        "consent": True,
        "source": "amicor-public-website-w8",
        "marketingSource": "",
        "middle_name_confirm": "",
    }
    body.update(overrides)
    return client.post(
        "/api/nova/growth-agent/website-inquiries/intake",
        json=body,
        headers={"Authorization": "Bearer growth-intake-token-test"},
    )


def test_website_intake_requires_consent_and_rejects_duplicates(monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_ENABLED", "true")
    monkeypatch.delenv("NOVA_GROWTH_WEBSITE_INTAKE_TOKEN", raising=False)
    monkeypatch.delenv("NOVA_GA_WEBSITE_INTAKE_ORG_ID", raising=False)
    client = _client()
    closed = _intake(client)
    assert closed.status_code == 503
    assert closed.json()["detail"]["error"] == "lead_delivery_disabled"

    with SessionLocal() as db:
        admin = db.query(UserModel).filter(UserModel.email == "admin@amicor.local").one()
        organization = admin.organization_id
    monkeypatch.setenv("NOVA_GROWTH_WEBSITE_INTAKE_TOKEN", "growth-intake-token-test")
    monkeypatch.setenv("NOVA_GA_WEBSITE_INTAKE_ORG_ID", organization)
    denied = client.post(
        "/api/nova/growth-agent/website-inquiries/intake",
        json={
            "receivedAt": datetime.now(timezone.utc).isoformat(),
            "name": "Ada Owner",
            "email": "ada@northworks.example",
            "product": "Nova Growth Agent",
            "message": "Please review supervised intake for one organization.",
            "consent": True,
        },
        headers={"Authorization": "Bearer wrong-token-value"},
    )
    assert denied.status_code == 401

    missing = _intake(client, consent=False)
    assert missing.status_code == 400
    assert missing.json()["detail"]["error"] == "consent_required"

    honeypot = _intake(client, middle_name_confirm="filled")
    assert honeypot.status_code == 204
    assert honeypot.content == b""

    first = _intake(client)
    assert first.status_code == 202, first.text
    assert first.json() == {"ok": True, "stored": True, "duplicate": False, "notified": False}
    second = _intake(client)
    assert second.status_code == 202
    assert second.json()["duplicate"] is True

    with SessionLocal() as db:
        rows = db.query(GaWebsiteInquiry).filter_by(organization_id=organization, source="getamicor.com").all()
        assert len(rows) == 1
        assert rows[0].consent is True
        assert rows[0].is_synthetic is False
        assert rows[0].email == "ada@northworks.example"
        assert db.query(GaWebsiteInquiry).filter(
            GaWebsiteInquiry.source_key == rows[0].source_key,
            GaWebsiteInquiry.organization_id != organization,
        ).count() == 0

    inbox = client.get(
        "/api/nova/growth-agent/website-inquiries",
        headers=_login(client, "admin@amicor.local", SEED_PASSWORD),
    )
    assert inbox.status_code == 200, inbox.text
    body = inbox.json()
    assert body["state"] == "available"
    match = [row for row in body["inquiries"] if row["email"] == "ada@northworks.example"]
    assert len(match) == 1
    assert match[0]["source_system"] == "getamicor_website"
    assert match[0]["product"] == "Nova Growth Agent"
    assert match[0]["company"] == "North Works"
    assert match[0]["consent"] is True
    assert match[0]["is_synthetic"] is False
    assert match[0]["inquiry_kind"] == "customer"
    assert "Please review supervised intake" in match[0]["message"]


def test_customer_registration_isolates_tenants_and_entitlement(monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_ENABLED", "true")
    monkeypatch.delenv("NOVA_GROWTH_CUSTOMER_SALES_ENABLED", raising=False)
    client = _client()
    password = "NorthWorks123"
    stamp = uuid4()[:8]
    email_a = f"growth-a-{stamp}@northworks.example"
    email_b = f"growth-b-{stamp}@northworks.example"
    created_a = client.post("/api/auth/register", json={
        "email": email_a,
        "password": password,
        "display_name": "Growth A",
        "organization_name": f"Growth Org A {stamp}",
    })
    created_b = client.post("/api/auth/register", json={
        "email": email_b,
        "password": password,
        "display_name": "Growth B",
        "organization_name": f"Growth Org B {stamp}",
    })
    assert created_a.status_code == 201, created_a.text
    assert created_b.status_code == 201, created_b.text
    duplicate = client.post("/api/auth/register", json={
        "email": email_a,
        "password": password,
        "display_name": "Growth A",
        "organization_name": f"Growth Org A {stamp}",
    })
    assert duplicate.status_code == 409
    privileged = client.post("/api/auth/register", json={
        "email": f"growth-admin-{stamp}@northworks.example",
        "password": password,
        "display_name": "Growth Admin",
        "role": "admin",
        "organization_name": f"Growth Org Admin {stamp}",
    })
    assert privileged.status_code == 403

    headers_a = _login(client, email_a, password)
    headers_b = _login(client, email_b, password)
    workspace_a = client.get("/api/nova/growth-agent/customer/workspace", headers=headers_a)
    workspace_b = client.get("/api/nova/growth-agent/customer/workspace", headers=headers_b)
    assert workspace_a.status_code == 200, workspace_a.text
    assert workspace_b.status_code == 200, workspace_b.text
    org_a = workspace_a.json()["organization_id"]
    org_b = workspace_b.json()["organization_id"]
    assert org_a != org_b
    assert workspace_a.json()["entitled"] is False
    assert workspace_a.json()["paid"] is False
    assert workspace_a.json()["charge"] is False
    assert workspace_a.json()["sales_enabled"] is False
    assert workspace_b.json()["entitled"] is False

    crossed = client.get(
        "/api/nova/growth-agent/customer/workspace",
        headers=headers_a,
        params={"organization_id": org_b},
    )
    assert crossed.status_code == 403

    with SessionLocal() as db:
        user_a = db.query(UserModel).filter(UserModel.email == email_a).one()
        db.add(GaCustomerSubscription(
            id=uuid4(),
            organization_id=org_a,
            actor_user_id=user_a.id,
            package="supervised_intake",
            product="nova_growth_supervised_intake",
            status="active",
            amount_cents=7900,
            currency="usd",
            pricing_status="approved_test",
            stripe_called=False,
            charge=False,
            paid=True,
            livemode=False,
            payload_json={},
        ))
        db.commit()

    entitled = client.get("/api/nova/growth-agent/customer/workspace", headers=headers_a)
    other = client.get("/api/nova/growth-agent/customer/workspace", headers=headers_b)
    assert entitled.json()["entitled"] is True
    assert entitled.json()["paid"] is True
    assert entitled.json()["charge"] is False
    assert entitled.json()["entitlement_reason"] == "subscription_active"
    assert other.json()["entitled"] is False
    assert other.json()["paid"] is False


def test_live_release_stays_closed_in_production(monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_AGENT_ENABLED", "true")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "production")
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "true")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_not_used")
    monkeypatch.delenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED", raising=False)
    monkeypatch.delenv("NOVA_GROWTH_CUSTOMER_SALES_ENABLED", raising=False)
    assert checkout_is_allowed() is False
    assert live_price_creation_allowed() is False
    assert ensure_growth_agent_schema() == {"skipped": True, "reason": "production_schema_locked"}

    client = _client()
    proposal = client.get(
        "/api/nova/growth-agent/billing/live-proposal",
        headers=_login(client, "admin@amicor.local", SEED_PASSWORD),
    )
    assert proposal.status_code == 200, proposal.text
    body = proposal.json()
    assert body["created"] is False
    assert body["livemode_created"] is False
    assert body["public_sales"] is False
    assert body["charge"] is False
    assert body["create_live_price"] is False
    assert body["operations_isolated"] is True
    assert body["amount_cents"] == 7900
    assert body["trial_days"] == 0
    assert body["lookup_key"] == "nova_growth_supervised_intake_monthly_79_live"
    assert body["webhook_path"] == "/api/nova/growth-agent/billing/webhook"
    assert body["webhook_events"] == [
        "checkout.session.completed",
        "invoice.payment_failed",
        "customer.subscription.deleted",
        "charge.refunded",
    ]
    assert body["migration"] == "20261129_nova_ga_commercial"
    assert len(body["activation_steps"]) == 12


def test_verification_inquiries_stay_distinct_from_customer_inquiries():
    assert inquiry_kind(email="ada@northworks.example", is_synthetic=False) == "customer"
    assert inquiry_kind(email="owner@amicor.local", is_synthetic=True) == "verification"
    assert inquiry_kind(email="check@example.com", is_synthetic=False) == "verification"
    assert inquiry_kind(email="check@example.invalid", is_synthetic=False) == "verification"
