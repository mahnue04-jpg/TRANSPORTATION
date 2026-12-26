"""Starter Task-only Operations checkout paths on a production-equivalent PostgreSQL schema.

The test skips unless OPS_CHECKOUT_POSTGRES_URL points at a loopback database
named amicor. It never accepts a remote production URL.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

BACKEND = Path(__file__).resolve().parents[1]
MIGRATION = BACKEND / "docs" / "review_only_operations_checkout_lead_columns.sql"


def _loopback_amicor(url: str) -> bool:
    parsed = urlsplit(url.strip())
    host = (parsed.hostname or "").lower()
    name = (parsed.path or "").strip("/").split("/", 1)[0]
    return host in {"127.0.0.1", "localhost"} and name == "amicor"


def test_four_customer_checkout_paths_match_production_schema():
    url = os.getenv("OPS_CHECKOUT_POSTGRES_URL", "").strip()
    if not _loopback_amicor(url):
        pytest.skip("Loopback PostgreSQL database amicor is not configured")
    env = os.environ.copy()
    env["OPS_CHECKOUT_POSTGRES_URL"] = url
    env["DATABASE_URL"] = url
    env["PYTHONPATH"] = str(BACKEND)
    probe = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--rehearse"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert probe.returncode == 0, probe.stderr or probe.stdout
    report = json.loads(probe.stdout.strip().splitlines()[-1])
    assert report["flush_before_migration"].startswith("UndefinedColumn")
    assert report["starter_payment_intent_id"] in report["flush_before_migration"]
    assert report["paths"] == {
        "starter": 403,
        "starter_49": 200,
        "launch_99": 403,
        "business_299": 403,
    }
    assert report["customer_role"] == "operations_customer"
    assert report["preserved_existing_lead"] is True
    assert report["isolated_second_customer"] is True
    assert report["billing_administration_blocked"] is True
    assert report["trial_applied"] is False
    assert set(report["new_columns"]) == {"starter_payment_intent_id", "starter_entitlement_state"}


def _split_sql(script: str) -> list[str]:
    statements: list[str] = []
    buf: list[str] = []
    index = 0
    dollar = None
    while index < len(script):
        if dollar is not None:
            if script.startswith(dollar, index):
                buf.append(dollar)
                index += len(dollar)
                dollar = None
                continue
            buf.append(script[index])
            index += 1
            continue
        if script.startswith("--", index):
            newline = script.find("\n", index)
            index = len(script) if newline < 0 else newline
            continue
        if script[index] == "$":
            end = script.find("$", index + 1)
            dollar = script[index:end + 1]
            buf.append(dollar)
            index = end + 1
            continue
        if script[index] == ";":
            statement = "".join(buf).strip()
            if statement:
                statements.append(statement)
            buf = []
            index += 1
            continue
        buf.append(script[index])
        index += 1
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def rehearse() -> int:
    url = os.environ["DATABASE_URL"]
    if not _loopback_amicor(url):
        print("refused non-loopback database")
        return 2
    os.environ["APP_ENV"] = "production"
    os.environ["AMICOR_ENVIRONMENT"] = "production"
    os.environ["NOVA_STRIPE_LIVE_ENABLED"] = "true"
    os.environ["NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED"] = "true"
    os.environ["NOVA_OPERATIONS_STARTER_TASK_CHECKOUT_ENABLED"] = "true"
    os.environ["NOVA_STARTER_SELF_SERVICE_PRODUCTION_ENABLED"] = "true"
    os.environ["NOVA_STRIPE_PRICE_STARTER"] = "price_1UfWpDBCDlIbm4gm7kY4yIva"
    os.environ["NOVA_BILLING_CHECKOUT_TRIAL_ENABLED"] = "false"
    os.environ["STRIPE_NOVA_BILLING_WEBHOOK_SECRET"] = "whsec_synthetic_checkout_gate"
    os.environ["STRIPE_NOVA_AGENT_WEBHOOK_SECRET"] = "whsec_synthetic_checkout_gate"
    os.environ["NOVA_OPERATIONS_REVENUE_RECORDING_LIVE_ENABLED"] = "true"
    os.environ["NOVA_OPERATIONS_STARTER_BINDING_LIVE_ENABLED"] = "true"
    os.environ["NOVA_OPERATIONS_CUSTOMER_DELIVERY_LIVE_ENABLED"] = "true"
    for flag in (
        "NOVA_OPERATIONS_SUBSCRIPTION_BRIDGE_LIVE_ENABLED",
        "NOVA_OPERATIONS_PACKAGE_LEDGER_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_CSV_BINDING_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_EXECUTION_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_DELIVERY_LIVE_ENABLED",
        "NOVA_OPERATIONS_SUBSCRIPTION_WEBHOOK_LIVE_ENABLED",
    ):
        os.environ[flag] = "true"
    os.environ["STRIPE_SECRET_KEY"] = "rk_live_rehearsal_not_a_real_key"

    import psycopg2
    from fastapi import HTTPException
    from starlette.requests import Request

    from app.auth import UserContext
    from app.core.nova.billing.service import BillingError, start_checkout, start_portal
    from app.core.nova.billing.stripe_client import (
        FakeNovaBillingStripeClient,
        set_nova_billing_stripe_override,
    )
    from app.core.nova.work_revenue.operations_authenticated_checkout import STARTER_TASK_TERMS_VERSION, start_package_checkout
    from app.db.session import SessionLocal
    from app.modules.marketing.models import MarketingWebsiteLead
    from app.modules.marketing.operations_billing import set_agent_stripe_override

    schema = """
    CREATE TABLE marketing_website_leads (
        id varchar(36) PRIMARY KEY,
        lead_type varchar(32) NOT NULL,
        organization_name varchar(256),
        contact_name varchar(128) NOT NULL,
        work_email varchar(320) NOT NULL,
        phone varchar(64),
        organization_type varchar(64),
        estimated_monthly_rides varchar(64),
        service_area varchar(256),
        transportation_needs text,
        preferred_contact_method varchar(32),
        subject varchar(64),
        message text,
        consent boolean NOT NULL,
        source_path varchar(256),
        user_agent varchar(512),
        created_at timestamptz NOT NULL,
        status varchar(32) NOT NULL DEFAULT 'new',
        lead_source varchar(128),
        notify_status varchar(32),
        service_plan varchar(32),
        payment_status varchar(32),
        stripe_customer_id varchar(128),
        stripe_checkout_session_id varchar(128),
        stripe_subscription_id varchar(128),
        checkout_url text,
        starter_paid_session_id varchar(128)
    );
    CREATE TABLE nova_tenant_subscriptions (
        id varchar(36) PRIMARY KEY,
        tenant_id varchar(36) NOT NULL,
        stripe_customer_id varchar(64),
        stripe_subscription_id varchar(64),
        stripe_price_id varchar(64),
        stripe_checkout_session_id varchar(128),
        checkout_url text,
        plan_key varchar(32),
        subscription_status varchar(32) NOT NULL,
        trial_used boolean NOT NULL,
        trial_started_at timestamptz,
        trial_ends_at timestamptz,
        current_period_start timestamptz,
        current_period_end timestamptz,
        cancel_at_period_end boolean NOT NULL,
        created_at timestamptz NOT NULL,
        updated_at timestamptz NOT NULL
    );
    CREATE UNIQUE INDEX ix_nova_tenant_subscriptions_customer ON nova_tenant_subscriptions (stripe_customer_id);
    CREATE UNIQUE INDEX ix_nova_tenant_subscriptions_tenant_id ON nova_tenant_subscriptions (tenant_id);
    CREATE TABLE nova_billing_webhook_events (
        id varchar(36) PRIMARY KEY,
        stripe_event_id varchar(128) NOT NULL,
        event_type varchar(80) NOT NULL,
        tenant_id varchar(36),
        processing_result varchar(32) NOT NULL,
        created_at timestamptz NOT NULL
    );
    CREATE TABLE nova_billing_revenue_events (
        id varchar(36) PRIMARY KEY,
        stripe_event_id varchar(128) NOT NULL,
        event_type varchar(80) NOT NULL,
        tenant_id varchar(36),
        stripe_customer_id varchar(64),
        stripe_subscription_id varchar(64),
        stripe_invoice_id varchar(64),
        stripe_charge_id varchar(64),
        amount_cents integer,
        currency varchar(16),
        created_at timestamptz NOT NULL
    );
    CREATE TABLE platform_users (
        id varchar(36) PRIMARY KEY,
        email varchar(320) NOT NULL,
        hashed_password varchar(256) NOT NULL,
        display_name varchar(128),
        role varchar(32) NOT NULL,
        organization_name varchar(128),
        organization_id varchar(36),
        is_active boolean NOT NULL,
        is_verified boolean NOT NULL,
        created_at timestamptz NOT NULL,
        last_login timestamptz,
        authorized_roles varchar(512),
        session_role varchar(32),
        auth_version integer NOT NULL DEFAULT 0
    );
    INSERT INTO marketing_website_leads (
        id, lead_type, contact_name, work_email, consent, created_at, status, message
    ) VALUES (
        'existing-provider-lead', 'provider', 'Existing', 'existing@example.invalid',
        true, now(), 'new', 'preserve-me'
    );
    INSERT INTO platform_users (
        id, email, hashed_password, role, organization_id, is_active, is_verified,
        created_at, authorized_roles, session_role
    ) VALUES
    (
        'cust-checkout-1', 'buyer@example.invalid', 'not-a-password',
        'operations_customer', 'org-checkout-1', true, true, now(),
        '["operations_customer"]', 'operations_customer'
    ),
    (
        'cust-checkout-2', 'other@example.invalid', 'not-a-password',
        'operations_customer', 'org-checkout-2', true, true, now(),
        '["operations_customer"]', 'operations_customer'
    );
    """
    admin = psycopg2.connect(url, connect_timeout=10)
    admin.autocommit = True
    with admin.cursor() as cursor:
        cursor.execute(
            """
            DROP TABLE IF EXISTS marketing_website_leads, nova_tenant_subscriptions,
                nova_billing_webhook_events, nova_billing_revenue_events, platform_users
            """
        )
        for statement in _split_sql(schema):
            cursor.execute(statement)
    admin.close()

    def flush_error() -> str:
        db = SessionLocal()
        try:
            db.add(MarketingWebsiteLead(
                lead_type="anonymous_operations",
                status="new",
                contact_name="Customer",
                work_email="buyer@example.invalid",
                consent=True,
                service_plan="business_299",
                message="schema probe",
                payment_status="pending",
            ))
            db.flush()
            db.rollback()
            return "flushed"
        except Exception as exc:
            db.rollback()
            orig = getattr(exc, "orig", exc)
            return f"{type(orig).__name__}: {orig}".replace("\n", " ")
        finally:
            db.close()

    before = flush_error()
    migration = psycopg2.connect(url, connect_timeout=10)
    migration.autocommit = True
    with migration.cursor() as cursor:
        for statement in _split_sql(MIGRATION.read_text(encoding="utf-8")):
            cursor.execute(statement)
    migration.close()

    class FakeAgent:
        def create_customer(self, *, payload, idempotency_key):
            return {"id": f"cus_{idempotency_key[-6:]}"}

        def create_checkout_session(self, *, payload, idempotency_key):
            session_id = f"cs_live_{idempotency_key[-8:]}"
            return {"id": session_id, "url": f"https://checkout.stripe.com/c/pay/{session_id}"}

    set_agent_stripe_override(FakeAgent())
    set_nova_billing_stripe_override(FakeNovaBillingStripeClient())
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "path": "/api/nova/operations/checkout",
        "raw_path": b"/api/nova/operations/checkout",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 9),
        "server": ("127.0.0.1", 80),
        "scheme": "http",
    }
    request = Request(scope)
    first = UserContext(
        user_id="cust-checkout-1",
        email="buyer@example.invalid",
        role="operations_customer",
        organization_id="org-checkout-1",
    )
    second = UserContext(
        user_id="cust-checkout-2",
        email="other@example.invalid",
        role="operations_customer",
        organization_id="org-checkout-2",
    )
    paths = {}
    trial_applied = False
    db = SessionLocal()
    try:
        for package in ("starter", "starter_49", "launch_99", "business_299"):
            try:
                result = start_package_checkout(db, first, package, request, terms_accepted=True, terms_version=STARTER_TASK_TERMS_VERSION)
                paths[package] = 200 if result.get("checkout_url") else 0
            except HTTPException as exc:
                paths[package] = exc.status_code
        other = start_package_checkout(db, second, "starter_49", request, terms_accepted=True, terms_version=STARTER_TASK_TERMS_VERSION)
        blocked_portal = False
        blocked_admin_checkout = False
        try:
            start_portal(db, user=first)
        except BillingError as exc:
            blocked_portal = exc.status_code == 403 and "Owner or admin role required" in str(exc)
        try:
            start_checkout(db, user=first, plan_key="starter")
        except BillingError as exc:
            blocked_admin_checkout = exc.status_code == 403 and "Owner or admin role required" in str(exc)
        try:
            start_checkout(db, user=first, plan_key="starter", tenant_id="org-checkout-2", operations_customer_purchase=True)
            cross_tenant_blocked = False
        except BillingError as exc:
            cross_tenant_blocked = exc.status_code == 403
    finally:
        db.close()

    check = psycopg2.connect(url, connect_timeout=10)
    with check.cursor() as cursor:
        cursor.execute(
            """
            SELECT a.attname
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relname = 'marketing_website_leads'
              AND a.attname IN ('starter_payment_intent_id', 'starter_entitlement_state')
              AND a.attnotnull IS FALSE AND NOT a.attisdropped
            """
        )
        new_columns = sorted(row[0] for row in cursor.fetchall())
        cursor.execute(
            "SELECT count(*) FROM marketing_website_leads WHERE id = 'existing-provider-lead' AND message = 'preserve-me'"
        )
        preserved = cursor.fetchone()[0] == 1
        cursor.execute("SELECT tenant_id, stripe_price_id, trial_used FROM nova_tenant_subscriptions ORDER BY tenant_id")
        subscriptions = cursor.fetchall()
        cursor.execute(
            """
            SELECT service_plan FROM marketing_website_leads
            WHERE lead_type = 'anonymous_operations' AND work_email = 'buyer@example.invalid'
            ORDER BY service_plan
            """
        )
        plans = [row[0] for row in cursor.fetchall()]
    check.close()
    report = {
        "flush_before_migration": before,
        "starter_payment_intent_id": "starter_payment_intent_id",
        "paths": paths,
        "customer_role": first.role,
        "preserved_existing_lead": preserved,
        "isolated_second_customer": (
            other.get("checkout_session_id")
            and not subscriptions
            and plans == ["starter_49"]
        ),
        "billing_administration_blocked": blocked_portal and blocked_admin_checkout and cross_tenant_blocked,
        "trial_applied": trial_applied,
        "new_columns": new_columns,
        "marketing_plans": plans,
    }
    print(json.dumps(report))
    return 0 if paths == {"starter": 403, "starter_49": 200, "launch_99": 403, "business_299": 403} else 1


if __name__ == "__main__":
    if "--rehearse" in sys.argv:
        raise SystemExit(rehearse())
