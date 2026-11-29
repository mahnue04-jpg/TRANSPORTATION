"""Production launcher stays free of migrations and credentials in its errors."""
from app.core.nova.growth_agent.production_preflight import validate
from app.core.nova.growth_agent.production_start import prepare_environment

SHA = "b" * 40


def _env():
    return {
        "RENDER_GIT_COMMIT": SHA,
        "NOVA_GA_APPROVED_PRODUCTION_SHA": SHA,
        "APP_ENV": "production",
        "AMICOR_ENVIRONMENT": "production",
        "ENVIRONMENT": "production",
        "DATABASE_URL": "postgres://synthetic:fake@dpg-d8uvfcugvqtc73bkgj10-a/amicor",
        "RENDER_EXTERNAL_URL": "https://nova-growth-validation-490.onrender.com",
        "NOVA_STRIPE_LIVE_ENABLED": "false",
        "NOVA_GROWTH_LIVE_PRICE_ID": "price_1UhF8rBCDlIbm4gm9w6RN9JJ",
        "NOVA_GA_ISOLATED_SKIP_DB_BOOTSTRAP": "true",
        "PORT": "10000",
    }


def test_prepare_rewrites_driver_without_leaking_credentials():
    prepared = prepare_environment(_env())
    ok, message = validate(prepared)
    assert ok is True
    assert prepared["DATABASE_URL"].startswith("postgresql+psycopg2://")
    assert prepared["AMICOR_PUBLIC_URL"] == "https://nova-growth-validation-490.onrender.com"
    assert "fake" not in message
