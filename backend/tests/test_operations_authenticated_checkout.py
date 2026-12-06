"""Authenticated Operations checkout stays closed unless both sales flags are true."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.auth import UserContext, get_current_user_context
from app.db.session import get_db
from app.main import app


class Account:
    def __init__(self, **changes):
        self.id = "user-1"
        self.email = "buyer@example.invalid"
        self.is_active = True
        self.is_verified = True
        self.organization_id = "org-1"
        self.role = "operations_customer"
        self.authorized_roles = '["operations_customer"]'
        for key, value in changes.items():
            setattr(self, key, value)


class FakeDb:
    def __init__(self, account=None):
        self.account = Account() if account is None else account
        self.added = []
        self.rolled_back = False

    def get(self, model, ident):
        if self.account is not None and ident == self.account.id:
            return self.account
        return None

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        for obj in self.added:
            if not getattr(obj, "id", None):
                obj.id = "lead-1"

    def rollback(self):
        self.rolled_back = True

    def commit(self):
        raise AssertionError("checkout test must not commit before the payment connector")


CUSTOMER = UserContext(
    user_id="user-1",
    email="buyer@example.invalid",
    role="staff",
    organization_id="org-1",
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr("app.core.nova.work_revenue.operations_email_verification.has_email_ownership", lambda db, user: True)
    application = TestClient(app)
    database = FakeDb()
    application.app.dependency_overrides[get_current_user_context] = lambda: CUSTOMER
    application.app.dependency_overrides[get_db] = lambda: database
    try:
        yield application, database
    finally:
        application.app.dependency_overrides.clear()


def test_checkout_intent_requires_a_verified_customer_and_creates_no_session(client):
    application, database = client
    response = application.get("/api/nova/operations/checkout", params={"package": "launch_99"})
    body = response.json()
    assert response.status_code == 200
    assert body["authenticated"] is True
    assert body["sales_enabled"] is False
    assert body["stripe_session_created"] is False
    assert body["executes_work"] is False
    assert body["amount_cents"] == 9900
    assert body["fulfillment"]["kind"] == "subscription_quota_with_owner_approval"
    assert body["fulfillment"]["managed_task_allowance"] == 3
    assert body["fulfillment"]["executes_work"] is False
    assert "checkout_url" not in body
    assert database.added == []

    fulfillment = application.get("/api/nova/operations/fulfillment", params={"package": "starter_49"})
    lane = fulfillment.json()
    assert fulfillment.status_code == 200
    assert lane["kind"] == "paid_binding_private_delivery"
    assert lane["managed_task_allowance"] == 1
    assert lane["binding_gate"] == "disabled"
    assert lane["delivery_gate"] == "disabled"
    assert lane["executes_work"] is False

    starter = application.get("/api/nova/operations/fulfillment", params={"package": "starter"})
    assert starter.json()["managed_task_allowance"] == 0
    assert starter.json()["kind"] == "self_service"
    business = application.get("/api/nova/operations/fulfillment", params={"package": "business_299"})
    assert business.json()["managed_task_allowance"] == 10


def test_unverified_or_unknown_customers_cannot_purchase(client):
    application, database = client
    database.account = Account(is_verified=False)
    assert application.post("/api/nova/operations/checkout", json={"package": "starter"}).status_code == 403
    database.account = Account(is_active=False)
    assert application.get("/api/nova/operations/checkout", params={"package": "starter"}).status_code == 403
    database.account = Account(email="other@example.invalid")
    assert application.post(
        "/api/nova/operations/checkout",
        json={"package": "starter_49", "email": "buyer@example.invalid", "amount_cents": 1},
    ).status_code == 403
    database.account = None
    assert application.get("/api/nova/operations/fulfillment", params={"package": "starter"}).status_code == 403
    assert application.get("/api/nova/operations/checkout", params={"package": "not-a-plan"}).status_code == 403


def test_anonymous_checkout_is_rejected(monkeypatch):
    monkeypatch.delenv("NOVA_STRIPE_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED", raising=False)
    application = TestClient(app)
    try:
        assert application.get("/api/nova/operations/checkout", params={"package": "starter"}).status_code == 401
        assert application.post("/api/nova/operations/checkout", json={"package": "starter"}).status_code == 401
    finally:
        application.app.dependency_overrides.clear()


def test_disabled_sales_never_open_stripe(client, monkeypatch):
    application, database = client
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "false")
    monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED", "true")

    def forbidden(*args, **kwargs):
        raise AssertionError("Stripe checkout must stay closed")

    monkeypatch.setattr("app.core.nova.billing.service.start_checkout", forbidden)
    monkeypatch.setattr("app.modules.marketing.routes.create_nova_agent_checkout", forbidden)
    response = application.post(
        "/api/nova/operations/checkout",
        json={"package": "business_299", "email": "attacker@evil.invalid", "amount_cents": 100},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Public Operations sales are disabled"
    assert database.added == []


def _open_live_package(monkeypatch, package: str) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "production")
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "true")
    monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED", "true")
    if package == "starter":
        monkeypatch.setenv("NOVA_STARTER_SELF_SERVICE_PRODUCTION_ENABLED", "true")
        monkeypatch.setenv("NOVA_STRIPE_PRICE_STARTER", "price_1UfWpDBCDlIbm4gm7kY4yIva")
        monkeypatch.setenv("NOVA_BILLING_CHECKOUT_TRIAL_ENABLED", "false")
        monkeypatch.setenv("STRIPE_NOVA_BILLING_WEBHOOK_SECRET", "whsec_synthetic_checkout_gate")
        return
    monkeypatch.setenv("STRIPE_NOVA_AGENT_WEBHOOK_SECRET", "whsec_synthetic_checkout_gate")
    monkeypatch.setenv("NOVA_OPERATIONS_REVENUE_RECORDING_LIVE_ENABLED", "true")
    if package == "starter_49":
        monkeypatch.setenv("NOVA_OPERATIONS_STARTER_BINDING_LIVE_ENABLED", "true")
        monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_DELIVERY_LIVE_ENABLED", "true")
        return
    for flag in (
        "NOVA_OPERATIONS_SUBSCRIPTION_BRIDGE_LIVE_ENABLED",
        "NOVA_OPERATIONS_PACKAGE_LEDGER_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_CSV_BINDING_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_EXECUTION_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_DELIVERY_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_WEBHOOK_LIVE_ENABLED",
    ):
        monkeypatch.setenv(flag, "true")


def test_sales_flags_cannot_open_checkout_without_fulfillment(client, monkeypatch):
    application, database = client
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "true")
    monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED", "true")
    for flag in (
        "NOVA_STARTER_SELF_SERVICE_PRODUCTION_ENABLED",
        "NOVA_OPERATIONS_STARTER_BINDING_LIVE_ENABLED",
        "NOVA_OPERATIONS_CUSTOMER_DELIVERY_LIVE_ENABLED",
        "NOVA_OPERATIONS_REVENUE_RECORDING_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_BRIDGE_LIVE_ENABLED",
        "NOVA_OPERATIONS_PACKAGE_LEDGER_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_CSV_BINDING_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_EXECUTION_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_DELIVERY_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_WEBHOOK_LIVE_ENABLED",
        "STRIPE_NOVA_BILLING_WEBHOOK_SECRET",
        "STRIPE_NOVA_AGENT_WEBHOOK_SECRET",
    ):
        monkeypatch.delenv(flag, raising=False)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("checkout must not reach Stripe")

    monkeypatch.setattr("app.core.nova.billing.service.start_checkout", forbidden)
    monkeypatch.setattr("app.modules.marketing.routes.create_nova_agent_checkout", forbidden)
    for package in ("starter", "starter_49", "launch_99", "business_299"):
        response = application.post("/api/nova/operations/checkout", json={"package": package})
        assert response.status_code == 503
        assert response.json()["detail"] == "Operations fulfillment is unavailable for this package"
    assert database.added == []


def test_enabled_marketing_checkout_uses_the_signed_in_account_only(client, monkeypatch):
    application, database = client
    _open_live_package(monkeypatch, "starter_49")
    monkeypatch.setattr("app.modules.marketing.models.ensure_marketing_schema", lambda: None)
    seen = {}

    def fake_checkout(lead_id, request, db):
        seen["lead_id"] = lead_id
        return {"checkout_url": "https://checkout.stripe.com/c/pay/cs_test_synthetic", "plan": "starter_49"}

    monkeypatch.setattr("app.modules.marketing.routes.create_nova_agent_checkout", fake_checkout)
    response = application.post(
        "/api/nova/operations/checkout",
        json={"package": "starter_49", "email": "attacker@evil.invalid", "amount_cents": 1},
    )
    body = response.json()
    assert response.status_code == 200
    assert seen["lead_id"] == "lead-1"
    lead = database.added[0]
    assert lead.work_email == "buyer@example.invalid"
    assert lead.service_plan == "starter_49"
    assert lead.source_path == "nova-user:user-1"
    assert lead.operations_buyer_user_id == "user-1"
    assert lead.operations_buyer_org_id == "org-1"
    assert lead.lead_source == "authenticated-checkout"
    assert body["stripe_session_created"] is True
    assert body["executes_work"] is False
    assert body["fulfillment"]["executes_work"] is False


def test_enabled_saas_checkout_uses_the_starter_catalog_plan(client, monkeypatch):
    application, _database = client
    _open_live_package(monkeypatch, "starter")
    seen = {}

    def fake_start(db, *, user, plan_key, tenant_id=None, operations_customer_purchase=False):
        seen["plan_key"] = plan_key
        seen["email"] = user.email
        seen["operations_customer_purchase"] = operations_customer_purchase
        return {"checkout_url": "https://checkout.stripe.com/c/pay/cs_test_saas", "plan": plan_key}

    monkeypatch.setattr("app.core.nova.billing.service.start_checkout", fake_start)
    response = application.post("/api/nova/operations/checkout", json={"package": "starter"})
    assert response.status_code == 200
    assert seen == {
        "plan_key": "starter",
        "email": "buyer@example.invalid",
        "operations_customer_purchase": True,
    }
    assert response.json()["sales_enabled"] is True
    assert response.json()["stripe_session_created"] is True
    assert response.json()["checkout_url"].startswith("https://checkout.stripe.com/")
    assert response.json()["fulfillment"]["managed_task_allowance"] == 0


def test_checkout_connector_failure_rolls_back_the_lead(client, monkeypatch):
    application, database = client
    _open_live_package(monkeypatch, "launch_99")
    monkeypatch.setattr("app.modules.marketing.models.ensure_marketing_schema", lambda: None)

    def unavailable(*args, **kwargs):
        raise HTTPException(status_code=503, detail="Secure checkout is not available yet.")

    monkeypatch.setattr("app.modules.marketing.routes.create_nova_agent_checkout", unavailable)
    response = application.post("/api/nova/operations/checkout", json={"package": "launch_99"})
    assert response.status_code == 503
    assert database.rolled_back is True


def test_unknown_package_is_rejected_for_a_verified_customer(client):
    application, _database = client
    assert application.get("/api/nova/operations/checkout", params={"package": "free_scope"}).status_code == 422
    assert application.post("/api/nova/operations/checkout", json={"package": "free_scope"}).status_code == 422
    assert application.get("/api/nova/operations/fulfillment", params={"package": "free_scope"}).status_code == 422


def test_operations_customer_can_buy_only_their_own_starter(monkeypatch):
    from app.core.nova.billing.service import (
        BillingError,
        _require_billing_role,
        start_checkout,
        start_portal,
        subscription_status,
    )

    monkeypatch.setattr("app.core.nova.billing.service.ensure_nova_billing_schema", lambda: None)

    def forbidden_stripe(*_args, **_kwargs):
        raise AssertionError("billing administration must not reach Stripe")

    monkeypatch.setattr("app.core.nova.billing.service.get_nova_billing_stripe_client", forbidden_stripe)
    customer = UserContext(
        user_id="user-1",
        email="buyer@example.invalid",
        role="operations_customer",
        organization_id="org-1",
    )
    admin = UserContext(
        user_id="owner-1",
        email="owner@example.invalid",
        role="admin",
        organization_id="org-1",
    )
    _require_billing_role(admin)
    with pytest.raises(BillingError) as denied:
        _require_billing_role(customer)
    assert denied.value.status_code == 403
    for call in (
        lambda: start_checkout(object(), user=customer, plan_key="starter"),
        lambda: start_checkout(object(), user=customer, plan_key="business", operations_customer_purchase=True),
        lambda: start_portal(object(), user=customer),
        lambda: subscription_status(object(), user=customer),
    ):
        with pytest.raises(BillingError) as blocked:
            call()
        assert blocked.value.status_code == 403
        assert str(blocked.value) == "Owner or admin role required"
    with pytest.raises(BillingError) as other_tenant:
        start_checkout(
            object(),
            user=customer,
            plan_key="starter",
            tenant_id="org-2",
            operations_customer_purchase=True,
        )
    assert other_tenant.value.status_code == 403
    assert "Cross-tenant" in str(other_tenant.value)


def test_production_starter_checkout_ignores_the_staging_rehearsal_flag(monkeypatch):
    from types import SimpleNamespace
    from app.core.nova.billing.operations_catalog import LIVE_OPERATIONS_PRICES
    from app.core.nova.billing.service import start_checkout

    class Query:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return None

    database = SimpleNamespace(
        query=lambda *args, **kwargs: Query(),
        commit=lambda: None,
        refresh=lambda row: None,
    )
    row = SimpleNamespace(
        stripe_customer_id=None,
        stripe_checkout_session_id=None,
        checkout_url=None,
        plan_key=None,
        subscription_status="incomplete",
        stripe_subscription_id=None,
        stripe_price_id=None,
        trial_used=False,
        trial_started_at=None,
        trial_ends_at=None,
        updated_at=None,
    )
    created = {}

    class Stripe:
        def create_customer(self, **kwargs):
            return {"id": "cus_production_starter"}

        def create_checkout_session(self, **kwargs):
            created["payload"] = kwargs["payload"]
            return {"id": "cs_live_production_starter", "url": "https://checkout.stripe.com/c/pay/cs_live_production_starter"}

    for key, value in {
        "APP_ENV": "production",
        "AMICOR_ENVIRONMENT": "production",
        "NOVA_STRIPE_LIVE_ENABLED": "true",
        "NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED": "true",
        "NOVA_BILLING_CHECKOUT_TRIAL_ENABLED": "false",
        "NOVA_STARTER_SELF_SERVICE_STAGING_ENABLED": "true",
        "NOVA_STRIPE_PRICE_STARTER": LIVE_OPERATIONS_PRICES["starter"],
        "STRIPE_SECRET_KEY": "sk_live_synthetic_production_guard",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr("app.core.nova.billing.service.ensure_nova_billing_schema", lambda: None)
    monkeypatch.setattr("app.core.nova.billing.service._get_or_create_row", lambda db, tenant: row)
    monkeypatch.setattr("app.core.nova.billing.service.get_nova_billing_stripe_client", lambda: Stripe())
    result = start_checkout(
        database,
        user=UserContext(
            user_id="user-1",
            email="buyer@example.com",
            role="operations_customer",
            organization_id="org-1",
        ),
        plan_key="starter",
        operations_customer_purchase=True,
    )
    assert result["checkout_url"] == "https://checkout.stripe.com/c/pay/cs_live_production_starter"
    assert created["payload"]["line_items"] == [{"price": LIVE_OPERATIONS_PRICES["starter"], "quantity": 1}]
    assert "trial_period_days" not in created["payload"]["subscription_data"]


def test_acceptance_customer_opens_checkout_while_public_sales_stay_closed(client, monkeypatch):
    application, _database = client
    _open_live_package(monkeypatch, "starter_49")
    monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED", "false")
    monkeypatch.setenv("NOVA_OPERATIONS_ACCEPTANCE_ENABLED", "true")
    monkeypatch.setenv("NOVA_OPERATIONS_ACCEPTANCE_EMAIL", "buyer@example.invalid")
    monkeypatch.setattr("app.modules.marketing.models.ensure_marketing_schema", lambda: None)
    monkeypatch.setattr(
        "app.modules.marketing.routes.create_nova_agent_checkout",
        lambda lead_id, request, db: {
            "checkout_url": "https://checkout.stripe.com/c/pay/cs_test_acceptance",
            "plan": "starter_49",
        },
    )
    intent = application.get("/api/nova/operations/checkout", params={"package": "starter_49"})
    assert intent.status_code == 200, intent.text
    assert intent.json()["sales_enabled"] is False
    assert intent.json()["acceptance_checkout"] is True
    assert intent.json()["fulfillment_available"] is True
    opened = application.post("/api/nova/operations/checkout", json={"package": "starter_49"})
    assert opened.status_code == 200, opened.text
    assert opened.json()["checkout_url"] == "https://checkout.stripe.com/c/pay/cs_test_acceptance"
    assert opened.json()["sales_enabled"] is False
    from app.core.nova.work_revenue.operations_authenticated_checkout import public_sales_enabled
    assert public_sales_enabled() is False

    monkeypatch.setenv("NOVA_OPERATIONS_ACCEPTANCE_EMAIL", "other@example.invalid")
    refused = application.post("/api/nova/operations/checkout", json={"package": "starter_49"})
    assert refused.status_code == 403
    assert refused.json()["detail"] == "Public Operations sales are disabled"
    closed = application.get("/api/nova/operations/checkout", params={"package": "starter_49"})
    assert closed.json()["acceptance_checkout"] is False
    assert closed.json()["sales_enabled"] is False


def test_customer_page_redirects_to_the_hosted_stripe_url():
    from pathlib import Path

    source = (Path(__file__).parents[1] / "static" / "nova-operations" / "customer.js").read_text(encoding="utf-8")
    assert "function stripeHostedCheckout(url)" in source
    assert "window.location.assign(created.checkout_url)" in source
    assert "intent.acceptance_checkout === true" in source
    assert "created.sales_enabled === true && created.fulfillment_available" not in source
    assert 'persistBrowserSessionCookie' in source
    assert 'window.location.assign("/api/nova/starter/interface")' in source


def test_main_app_real_signed_session_and_account_revocation(monkeypatch):
    """Use real authentication dependencies and a disposable account table.
    No auth override, Stripe calls, network, or deployed database access.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.auth import create_access_token, hash_password
    from app.db.models import User

    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "false")
    monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED", "false")
    def no_checkout(*args, **kwargs):
        raise AssertionError("Disabled sales must not open Stripe")
    monkeypatch.setattr("app.modules.marketing.routes.create_nova_agent_checkout", no_checkout)
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    User.__table__.create(engine)
    with Session(engine) as db:
        db.add(User(id="synthetic-buyer-1", email="session-buyer@example.invalid",
                    organization_id="synthetic-org-1", role="operations_customer",
                    authorized_roles='["operations_customer"]',
                    hashed_password=hash_password("fixture-only-password"),
                    is_active=True, is_verified=True))
        db.commit()

    def isolated_db():
        with Session(engine) as db:
            yield db

    token = create_access_token({"sub": "synthetic-buyer-1",
                                 "role": "operations_customer", "auth_version": 0})
    headers = {"Authorization": "Bearer " + token}
    url = "/api/nova/operations/checkout"
    app.dependency_overrides[get_db] = isolated_db
    try:
        client = TestClient(app)
        assert client.get(url, params={"package": "starter_49"}).status_code == 401
        valid = client.get(url, params={"package": "starter_49"}, headers=headers)
        assert valid.status_code == 200, valid.text
        assert valid.json()["stripe_session_created"] is False
        assert client.post(url, json={"package": "starter_49"}, headers=headers).status_code == 403
        with Session(engine) as db:
            account = db.get(User, "synthetic-buyer-1")
            account.is_verified = False
            db.commit()
        assert client.get(url, params={"package": "starter_49"}, headers=headers).status_code == 403
        with Session(engine) as db:
            account = db.get(User, "synthetic-buyer-1")
            account.is_verified = True
            account.auth_version = 1
            db.commit()
        assert client.get(url, params={"package": "starter_49"}, headers=headers).status_code == 401
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_unproven_email_blocks_checkout_before_any_payment_or_lead(client, monkeypatch):
    application, database = client
    _open_live_package(monkeypatch, "starter_49")
    monkeypatch.setattr("app.core.nova.work_revenue.operations_email_verification.has_email_ownership", lambda db, user: False)
    def forbidden(*args, **kwargs):
        pytest.fail("Unverified mailbox reached Stripe")
    monkeypatch.setattr("app.modules.marketing.routes.create_nova_agent_checkout", forbidden)
    response = application.post("/api/nova/operations/checkout", json={"package": "starter_49"})
    assert response.status_code == 403
    assert response.json()["detail"] == "Confirm email ownership before checkout"
    assert database.added == []
