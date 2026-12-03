"""One synthetic pass through customer registration and all four packages.

Sales stay closed. No Stripe network, no production database, and no live charge.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.auth import OPERATOR_ACCOUNT_GRANTS, ensure_auth_schema, hash_password
from app.core.nova.billing.service import _record_revenue_event
from app.core.nova.billing.starter_subscription_evidence import verify_starter_feature
from app.core.nova.work_revenue.operations_revenue_recording import (
    record_operations_revenue_event,
)
from app.db.models import User
from app.db.session import SessionLocal, init_platform_db
from app.main import app
from app.modules.health_isf.models import ensure_health_isf_schema
from app.modules.marketing.starter_checkout_verification import starter_checkout_outcome
from app.modules.marketing.subscription_checkout_verification import (
    subscription_checkout_outcome,
)
ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "https://nova-operations-checkout-sandbox.onrender.com"
PACKAGES = {
    "starter": 999,
    "starter_49": 4900,
    "launch_99": 9900,
    "business_299": 29900,
}
PASSWORD = "Synthetic-Checkout-1"


class _Rows:
    def __init__(self):
        self.rows = []

    def query(self, model):
        return self

    def filter(self, *args):
        return self

    def first(self):
        return self.rows[-1] if self.rows else None

    def add(self, row):
        self.rows.append(row)


def _login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_customer_registration_reaches_all_four_packages_while_sales_stay_closed(monkeypatch):
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "false")
    monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED", "false")
    monkeypatch.setenv("NOVA_OPERATIONS_LAUNCH_TEST_PRICE_ID", "price_synthetic_launch")
    monkeypatch.setenv("NOVA_OPERATIONS_BUSINESS_TEST_PRICE_ID", "price_synthetic_business")
    owner_email = str(OPERATOR_ACCOUNT_GRANTS[0]["email"]).strip().lower()
    customer_email = "operations-customer@example.invalid"
    init_platform_db()
    ensure_auth_schema()
    ensure_health_isf_schema()
    client = TestClient(app)

    denied_owner = client.post(
        "/api/nova/operations/register",
        json={
            "email": owner_email,
            "password": PASSWORD,
            "display_name": "Operations Owner",
            "organization_name": "Owner Must Not Register",
        },
    )
    assert denied_owner.status_code == 403
    assert denied_owner.json()["detail"] == "Owner accounts cannot register as Operations customers"

    with SessionLocal() as db:
        db.add(User(
            id="owner-checkout-1",
            email=owner_email,
            hashed_password=hash_password(PASSWORD),
            display_name="Operations Owner",
            role="admin",
            session_role="admin",
            organization_name="AMICOR",
            organization_id="owner-org-1",
            is_active=True,
            is_verified=True,
        ))
        db.commit()

    owner_token = _login(client, owner_email)
    owner_checkout = client.get(
        "/api/nova/operations/checkout",
        params={"package": "starter"},
        headers=_auth(owner_token),
    )
    assert owner_checkout.status_code == 403
    assert owner_checkout.json()["detail"] == "Owner accounts cannot open customer checkout"

    created = client.post(
        "/api/nova/operations/register",
        json={
            "email": customer_email,
            "password": PASSWORD,
            "display_name": "Synthetic Customer",
            "organization_name": "Synthetic Operations Customer",
        },
    )
    assert created.status_code == 201, created.text
    with SessionLocal() as db:
        customer = db.query(User).filter(User.email == customer_email).one()
        assert customer.is_active is True
        assert customer.is_verified is True
        assert customer.role == "operations_customer"
        assert customer.organization_id
        assert customer.organization_id != "owner-org-1"
        customer_id = customer.id
        customer_org = customer.organization_id

    customer_token = _login(client, customer_email)
    for package, amount in PACKAGES.items():
        intent = client.get(
            "/api/nova/operations/checkout",
            params={"package": package},
            headers=_auth(customer_token),
        )
        body = intent.json()
        assert intent.status_code == 200, intent.text
        assert body["amount_cents"] == amount
        assert body["authenticated"] is True
        assert body["sales_enabled"] is False
        assert body["stripe_session_created"] is False
        assert body["executes_work"] is False
        assert "checkout_url" not in body
        lane = client.get(
            "/api/nova/operations/fulfillment",
            params={"package": package},
            headers=_auth(customer_token),
        )
        assert lane.status_code == 200, lane.text
        assert lane.json()["executes_work"] is False
        closed = client.post(
            "/api/nova/operations/checkout",
            json={"package": package, "email": owner_email, "amount_cents": 1},
            headers=_auth(customer_token),
        )
        assert closed.status_code == 403
        assert closed.json()["detail"] == "Public Operations sales are disabled"

    pricing = (ROOT / "website" / "pricing" / "index.html").read_text(encoding="utf-8")
    operations_page = (ROOT / "website" / "nova-operations" / "index.html").read_text(encoding="utf-8")
    for package in PACKAGES:
        purchase = f"{ORIGIN}/nova/operations/customer?signin=1&amp;operations_package={package}"
        assert purchase in pricing
        assert purchase in operations_page
    customer_js = (ROOT / "backend" / "static" / "nova-operations" / "customer.js").read_text(encoding="utf-8")
    assert "This owner account cannot purchase. Sign in with the customer account." in customer_js

    starter_lead = SimpleNamespace(
        service_plan="starter_49", payment_status="pending",
        stripe_checkout_session_id="cs_synthetic_49", stripe_customer_id="cus_synthetic",
    )
    assert starter_checkout_outcome(
        starter_lead, "checkout.session.completed",
        {
            "id": "cs_synthetic_49", "customer": "cus_synthetic", "mode": "payment",
            "currency": "usd", "amount_total": 4900, "payment_status": "paid",
        },
        {"nova_agent_plan": "starter_49"},
    ) == "paid"
    synthetic_prices = {"launch_99": "price_synthetic_launch", "business_299": "price_synthetic_business"}
    for plan, amount in (("launch_99", 9900), ("business_299", 29900)):
        lead = SimpleNamespace(
            service_plan=plan, payment_status="pending",
            stripe_checkout_session_id="cs_synthetic_sub", stripe_customer_id="cus_synthetic",
        )
        assert subscription_checkout_outcome(
            lead, "checkout.session.completed",
            {
                "id": "cs_synthetic_sub", "customer": "cus_synthetic", "mode": "subscription",
                "currency": "usd", "amount_total": amount, "payment_status": "paid",
                "livemode": False,
                "line_items": {"data": [{"quantity": 1, "price": {"id": synthetic_prices[plan]}}]},
            },
            {"nova_agent_plan": plan},
            expected_livemode=False,
        ) == "paid"

    now = datetime.now(timezone.utc)
    start = int((now - timedelta(minutes=5)).timestamp())
    end = int((now + timedelta(days=30)).timestamp())
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    monkeypatch.setenv("NOVA_STARTER_SELF_SERVICE_STAGING_ENABLED", "true")
    monkeypatch.setenv("NOVA_STARTER_SELF_SERVICE_TEST_PRICE_ID", "price_synthetic")
    monkeypatch.setenv("NOVA_STRIPE_PRICE_STARTER", "price_synthetic")
    row = SimpleNamespace(
        tenant_id="synthetic-tenant", plan_key="starter", subscription_status="active",
        stripe_customer_id="cus_synthetic", stripe_subscription_id="sub_synthetic",
        stripe_price_id="price_synthetic",
    )
    subscription = {
        "id": "sub_synthetic", "customer": "cus_synthetic", "livemode": False, "status": "active",
        "metadata": {
            "nova_product": "nova_saas", "nova_tenant_id": "synthetic-tenant", "nova_plan_key": "starter",
        },
        "items": {"has_more": False, "data": [{
            "id": "si_synthetic", "quantity": 1,
            "current_period_start": start, "current_period_end": end,
            "price": {
                "id": "price_synthetic", "livemode": False, "unit_amount": 999, "currency": "usd",
                "recurring": {"interval": "month", "interval_count": 1},
            },
        }]},
        "latest_invoice": {
            "livemode": False, "status": "paid", "currency": "usd", "amount_paid": 999,
            "customer": "cus_synthetic",
            "parent": {"type": "subscription_details", "subscription_details": {"subscription": "sub_synthetic"}},
            "lines": {"has_more": False, "data": [{
                "parent": {
                    "type": "subscription_item_details",
                    "subscription_item_details": {
                        "proration": False, "subscription": "sub_synthetic", "subscription_item": "si_synthetic",
                    },
                },
                "pricing": {"type": "price_details", "price_details": {"price": "price_synthetic"}},
                "quantity": 1, "period": {"start": start, "end": end},
            }]},
        },
    }
    assert verify_starter_feature(
        feature="basic_workspace", tenant_id="synthetic-tenant", row=row,
        subscription=subscription, now=now, expected_livemode=False,
    ) is True
    subscription["latest_invoice"]["amount_paid"] = 0
    assert verify_starter_feature(
        feature="basic_workspace", tenant_id="synthetic-tenant", row=row,
        subscription=subscription, now=now, expected_livemode=False,
    ) is False

    monkeypatch.setenv("NOVA_OPERATIONS_REVENUE_RECORDING_ENABLED", "true")
    starter_revenue = _Rows()
    _record_revenue_event(
        starter_revenue, event_id="evt_starter_synthetic", event_type="invoice.paid",
        row=SimpleNamespace(tenant_id="synthetic-tenant"),
        obj={"id": "in_synthetic", "customer": "cus_synthetic", "subscription": "sub_synthetic",
             "amount_paid": 999, "currency": "usd"},
    )
    assert starter_revenue.rows[0].amount_cents == 999
    for plan, amount in (("starter_49", 4900), ("launch_99", 9900), ("business_299", 29900)):
        ledger = _Rows()
        assert record_operations_revenue_event(
            ledger, event_id=f"evt_{plan}", event_type="checkout.session.completed",
            lead_id=f"lead-{plan}", plan=plan,
            obj={"amount_total": amount, "currency": "usd", "customer": "cus_synthetic",
                 "payment_status": "paid"},
        ) is True
        assert ledger.rows[0].amount_cents == amount
        assert record_operations_revenue_event(
            ledger, event_id=f"evt_{plan}", event_type="checkout.session.completed",
            lead_id=f"lead-{plan}", plan=plan,
            obj={"amount_total": amount, "currency": "usd", "customer": "cus_synthetic",
                 "payment_status": "paid"},
        ) is False

    from app.core.nova.work_revenue import operations_customer_delivery as delivery
    monkeypatch.setattr(delivery, "_guard", lambda db: None)
    monkeypatch.setattr(
        delivery, "_exact_paid_lead",
        lambda *args, **kwargs: SimpleNamespace(id="lead-1", work_email=customer_email),
    )
    monkeypatch.setattr(
        delivery.csv_jobs, "_owned",
        lambda *args, **kwargs: {
            "status": "APPROVED_FOR_DOWNLOAD", "engagement_id": "eng-1", "task_id": "task-1",
            "output_sha256": "a" * 64,
        },
    )
    monkeypatch.setattr(delivery.csv_jobs, "download_review", lambda *args, **kwargs: b"name\nSynthetic\n")

    class _GrantDb:
        def execute(self, _statement):
            return self

        def mappings(self):
            return self

        def first(self):
            return {
                "job_id": "synthetic-job", "organization_id": "owner-org-1",
                "owner_user_id": "owner-checkout-1", "engagement_id": "eng-1", "task_id": "task-1",
                "lead_id": "lead-1", "recipient_user_id": customer_id,
                "recipient_organization_id": customer_org, "output_sha256": "a" * 64,
                "expires_at": datetime.now(timezone.utc) + timedelta(minutes=30),
                "revoked_at": None,
            }

    spreadsheet = delivery.recipient_download(
        _GrantDb(), job_id="synthetic-job",
        user=SimpleNamespace(
            id=customer_id, organization_id=customer_org, email=customer_email,
            is_active=True, is_verified=True,
        ),
    )
    assert spreadsheet == b"name\nSynthetic\n"
    with pytest.raises(HTTPException) as owner_download:
        delivery.recipient_download(
            _GrantDb(), job_id="synthetic-job",
            user=SimpleNamespace(
                id="owner-checkout-1", organization_id="owner-org-1", email=owner_email,
                is_active=True, is_verified=True,
            ),
        )
    assert owner_download.value.status_code == 403


def test_operations_customers_are_isolated_from_owners_and_other_organizations(monkeypatch):
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "false")
    monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED", "false")
    init_platform_db()
    ensure_auth_schema()
    ensure_health_isf_schema()
    client = TestClient(app)
    owner_email = str(OPERATOR_ACCOUNT_GRANTS[0]["email"]).strip().lower()

    def register(email: str, organization: str, **extra):
        body = {
            "email": email,
            "password": PASSWORD,
            "display_name": "Synthetic Customer",
            "organization_name": organization,
        }
        body.update(extra)
        return client.post("/api/nova/operations/register", json=body)

    first = register("alpha-customer@example.invalid", "Isolated Operations Alpha", role="admin")
    assert first.status_code == 201, first.text
    second = register("beta-customer@example.invalid", "Isolated Operations Beta")
    assert second.status_code == 201, second.text
    assert first.json()["organization_id"] != second.json()["organization_id"]

    joined = register("gamma-customer@example.invalid", "isolated operations alpha")
    assert joined.status_code == 409
    assert joined.json()["detail"] == "An Operations customer cannot join an existing organization"
    shared = register("delta-customer@example.invalid", "Amicor Health")
    assert shared.status_code == 400
    assert register(owner_email, "Owner Isolated Org").status_code == 403

    with SessionLocal() as db:
        alpha = db.query(User).filter(User.email == "alpha-customer@example.invalid").one()
        beta = db.query(User).filter(User.email == "beta-customer@example.invalid").one()
        assert alpha.role == "operations_customer"
        assert alpha.organization_id != beta.organization_id
        assert db.query(User).filter(User.organization_id == alpha.organization_id).count() == 1
        db.add(User(
            id="staff-checkout-1",
            email="platform-staff@example.invalid",
            hashed_password=hash_password(PASSWORD),
            display_name="Platform Staff",
            role="staff",
            session_role="staff",
            organization_name="Isolated Operations Alpha",
            organization_id=alpha.organization_id,
            is_active=True,
            is_verified=True,
        ))
        db.commit()
        alpha_id, alpha_org = alpha.id, alpha.organization_id
        beta_id, beta_org = beta.id, beta.organization_id

    platform = client.post(
        "/api/auth/register",
        json={
            "email": "platform-user@example.invalid",
            "password": PASSWORD,
            "display_name": "Platform User",
            "role": "staff",
            "organization_name": "Platform Registration Org",
        },
    )
    assert platform.status_code == 201, platform.text
    operations_role = client.post(
        "/api/auth/register",
        json={
            "email": "platform-operations-role@example.invalid",
            "password": PASSWORD,
            "display_name": "Platform User",
            "role": "operations_customer",
            "organization_name": "Platform Role Org",
        },
    )
    assert operations_role.status_code == 403
    with SessionLocal() as db:
        platform_user = db.query(User).filter(User.email == "platform-user@example.invalid").one()
        assert platform_user.is_verified is not True
        assert platform_user.role == "staff"

    alpha_token = _login(client, "alpha-customer@example.invalid")
    for path in (
        "/api/health-isf/operations/workflow-overview",
        "/api/nova/freight/shipments",
        "/api/nova/business/dashboard",
    ):
        unrelated = client.get(path, headers=_auth(alpha_token))
        assert unrelated.status_code == 403, (path, unrelated.status_code, unrelated.text)
    beta_token = _login(client, "beta-customer@example.invalid")
    staff_token = _login(client, "platform-staff@example.invalid")
    platform_token = _login(client, "platform-user@example.invalid")
    for package, amount in PACKAGES.items():
        for token in (alpha_token, beta_token):
            intent = client.get(
                "/api/nova/operations/checkout",
                params={"package": package},
                headers=_auth(token),
            )
            assert intent.status_code == 200, intent.text
            assert intent.json()["amount_cents"] == amount
            assert intent.json()["sales_enabled"] is False
    staff_checkout = client.get(
        "/api/nova/operations/checkout",
        params={"package": "starter"},
        headers=_auth(staff_token),
    )
    assert staff_checkout.status_code == 403
    assert staff_checkout.json()["detail"] == "Operations customer account required"
    platform_checkout = client.get(
        "/api/nova/operations/checkout",
        params={"package": "business_299"},
        headers=_auth(platform_token),
    )
    assert platform_checkout.status_code == 403
    assert platform_checkout.json()["detail"] == "Verified customer account required"
    switched = client.post(
        "/api/auth/switch-role",
        json={"role": "admin"},
        headers=_auth(alpha_token),
    )
    assert switched.status_code == 403
    probe = client.post(
        "/api/nova/work/operations/owner/storage-probe",
        headers={**_auth(alpha_token), "X-Nova-Owner-Action": "run-synthetic-storage-probe"},
    )
    assert probe.status_code == 403

    from app.core.nova.work_revenue import operations_customer_delivery as delivery
    monkeypatch.setattr(delivery, "_guard", lambda db: None)
    monkeypatch.setattr(
        delivery, "_exact_paid_lead",
        lambda *args, **kwargs: SimpleNamespace(id="lead-1", work_email="alpha-customer@example.invalid"),
    )
    monkeypatch.setattr(
        delivery.csv_jobs, "_owned",
        lambda *args, **kwargs: {
            "status": "APPROVED_FOR_DOWNLOAD", "engagement_id": "eng-1", "task_id": "task-1",
            "output_sha256": "b" * 64,
        },
    )
    monkeypatch.setattr(delivery.csv_jobs, "download_review", lambda *args, **kwargs: b"name\nAlpha\n")

    class _AlphaGrant:
        def execute(self, _statement):
            return self

        def mappings(self):
            return self

        def first(self):
            return {
                "job_id": "synthetic-job", "organization_id": "owner-org-1",
                "owner_user_id": "owner-checkout-1", "engagement_id": "eng-1", "task_id": "task-1",
                "lead_id": "lead-1", "recipient_user_id": alpha_id,
                "recipient_organization_id": alpha_org, "output_sha256": "b" * 64,
                "expires_at": datetime.now(timezone.utc) + timedelta(minutes=30),
                "revoked_at": None,
            }

    assert delivery.recipient_download(
        _AlphaGrant(), job_id="synthetic-job",
        user=SimpleNamespace(
            id=alpha_id, organization_id=alpha_org, email="alpha-customer@example.invalid",
            is_active=True, is_verified=True,
        ),
    ) == b"name\nAlpha\n"
    with pytest.raises(HTTPException) as cross_org:
        delivery.recipient_download(
            _AlphaGrant(), job_id="synthetic-job",
            user=SimpleNamespace(
                id=beta_id, organization_id=beta_org, email="beta-customer@example.invalid",
                is_active=True, is_verified=True,
            ),
        )
    assert cross_org.value.status_code == 403
