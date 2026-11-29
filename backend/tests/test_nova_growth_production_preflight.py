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


def test_public_sales_and_live_submission_are_rejected():
    sales = _env()
    sales["NOVA_GROWTH_CUSTOMER_SALES_ENABLED"] = "true"
    assert validate(sales)[0] is False
    live = _env()
    live["NOVA_STRIPE_LIVE_ENABLED"] = "true"
    assert validate(live)[0] is False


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
