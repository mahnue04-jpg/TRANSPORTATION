"""Production Growth preflight. No database, Stripe, or network calls."""
from app.core.nova.growth_agent.production_preflight import validate

PRICE = "price_1UhF8rBCDlIbm4gm9w6RN9JJ"
SHA = "a" * 40


def _env():
    return {
        "RENDER_GIT_COMMIT": SHA,
        "NOVA_GA_APPROVED_PRODUCTION_SHA": SHA,
        "APP_ENV": "production",
        "AMICOR_ENVIRONMENT": "production",
        "ENVIRONMENT": "production",
        "DATABASE_URL": "postgresql://synthetic:fake@dpg-d8uvfcugvqtc73bkgj10-a/amicor",
        "NOVA_STRIPE_LIVE_ENABLED": "false",
        "NOVA_GROWTH_CUSTOMER_SALES_ENABLED": "",
        "NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED": "",
        "NOVA_GROWTH_AGENT_RETENTION_DELETE_ENABLED": "false",
        "NOVA_GROWTH_AGENT_RETENTION_SCHEDULE_ENABLED": "false",
        "NOVA_GROWTH_AGENT_BACKGROUND_WORKER": "false",
        "NOVA_GROWTH_AGENT_DEMO_MODE": "false",
        "NOVA_GROWTH_LIVE_PRICE_ID": PRICE,
        "NOVA_GA_ISOLATED_SKIP_DB_BOOTSTRAP": "true",
    }


def test_production_identity_passes():
    ok, message = validate(_env())
    assert ok is True
    assert "fake" not in message
    assert "synthetic" not in message


def test_staging_database_is_rejected():
    env = _env()
    env["DATABASE_URL"] = "postgresql://synthetic:fake@dpg-dbqv7mmtlv9c73d7tnb0-a/nova_ga_490_dispos"
    ok, message = validate(env)
    assert ok is False
    assert "Staging database" in message
    assert "fake" not in message


def test_public_sales_flag_and_live_submission():
    sales = _env()
    sales["NOVA_GROWTH_CUSTOMER_SALES_ENABLED"] = "true"
    assert validate(sales)[0] is True
    unexpected = _env()
    unexpected["NOVA_GROWTH_CUSTOMER_SALES_ENABLED"] = "yes"
    assert validate(unexpected)[0] is False
    live = _env()
    live["NOVA_STRIPE_LIVE_ENABLED"] = "true"
    assert validate(live)[0] is False


def test_public_sales_open_live_checkout_without_entitling_unpaid(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "production")
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "false")
    monkeypatch.setenv("NOVA_GROWTH_CUSTOMER_SALES_ENABLED", "true")
    monkeypatch.setenv("STRIPE_GROWTH_LIVE_SECRET_KEY", "rk_live_example")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setenv("NOVA_GROWTH_LIVE_PRICE_ID", PRICE)
    from app.core.nova.growth_agent.customer_access import customer_workspace
    from app.core.nova.growth_agent.supervised_billing import (
        authenticated_live_checkout_allowed,
        test_checkout_allowed,
    )

    assert authenticated_live_checkout_allowed() is True
    assert test_checkout_allowed() is False
    unpaid = customer_workspace(
        "org-1",
        None,
        {"status": "open", "paid": False, "livemode": True, "stripe_price_id": PRICE},
    )
    assert unpaid["sales_enabled"] is True
    assert unpaid["entitled"] is False
    assert unpaid["charge"] is False
    assert unpaid["trial_days"] == 0
    wrong_price = customer_workspace(
        "org-1",
        None,
        {"status": "active", "paid": True, "livemode": True, "stripe_price_id": "price_other"},
    )
    assert wrong_price["entitled"] is False
    assert wrong_price["paid"] is False
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "true")
    assert authenticated_live_checkout_allowed() is False


def test_preflight_allows_the_growth_scheduler_without_other_workers():
    environment = _env()
    environment["NOVA_GROWTH_AGENT_ENABLED"] = "true"
    environment["NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED"] = "true"
    ok, detail = validate(environment)
    assert ok is True, detail
    unsafe = dict(environment)
    unsafe["NOVA_GROWTH_AGENT_BACKGROUND_WORKER"] = "true"
    assert validate(unsafe)[0] is False


def test_preflight_rejects_scheduler_without_the_growth_surface():
    environment = _env()
    environment["NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED"] = "true"
    ok, detail = validate(environment)
    assert ok is False
    assert detail == "Authorized Growth scheduler requires the Growth surface flag"


def test_wrong_price_is_rejected():
    env = _env()
    env["NOVA_GROWTH_LIVE_PRICE_ID"] = "price_other"
    assert validate(env)[0] is False


def test_live_credential_must_be_restricted_and_separate():
    missing = _env()
    assert validate(missing)[0] is True
    restricted = _env()
    restricted["STRIPE_GROWTH_LIVE_SECRET_KEY"] = "rk_live_example"
    restricted["STRIPE_SECRET_KEY"] = "sk_test_example"
    assert validate(restricted)[0] is True
    copied = _env()
    copied["STRIPE_SECRET_KEY"] = "sk_live_example"
    assert validate(copied)[0] is False
    full = _env()
    full["STRIPE_GROWTH_LIVE_SECRET_KEY"] = "sk_live_example"
    assert validate(full)[0] is False
