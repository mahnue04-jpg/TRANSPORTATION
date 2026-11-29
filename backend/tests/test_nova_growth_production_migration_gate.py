"""Production migration safety regression tests.

Pure local module checks: never connect to a production or staging database.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
REVISIONS = (
    "20261112_nova_growth_agent.py",
    "20261112_nova_growth_agent_worker.py",
    "20261112_nova_growth_agent_retention_schedule.py",
)


def _revision(name):
    spec = importlib.util.spec_from_file_location("safe_growth_" + name.removesuffix(".py"), VERSIONS / name)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("filename", REVISIONS)
@pytest.mark.parametrize("environment", ("production", "prod"))
def test_growth_migrations_never_stamp_without_schema_in_production(monkeypatch, filename, environment):
    module = _revision(filename)
    monkeypatch.setenv("AMICOR_ENVIRONMENT", environment)
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    with pytest.raises(RuntimeError, match="blocked in production"):
        module.upgrade()
    with pytest.raises(RuntimeError, match="blocked in production"):
        module.downgrade()


COMMERCIAL = "20261129_nova_growth_commercial.py"


def test_new_growth_payment_tables_do_not_run_in_production(monkeypatch):
    """Payment tables stay locked until the reviewed commercial revision is approved."""
    from app.core.nova.growth_agent.models import GROWTH_AGENT_TABLES
    from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema

    names = {table.name for table in GROWTH_AGENT_TABLES}
    assert "nova_ga_customer_subscriptions" in names
    assert "nova_ga_growth_payment_events" in names
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "production")
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED", raising=False)
    locked = ensure_growth_agent_schema()
    assert locked == {"skipped": True, "reason": "production_schema_locked"}
    commercial = (VERSIONS / COMMERCIAL).read_text(encoding="utf-8")
    assert "DROP TABLE" not in commercial
    assert "nova_ga_customer_subscriptions" in commercial
    assert "nova_ga_growth_payment_events" in commercial
    for path in VERSIONS.glob("*.py"):
        if path.name == COMMERCIAL:
            continue
        text = path.read_text(encoding="utf-8")
        assert "nova_ga_growth_payment_events" not in text
        assert "nova_ga_customer_subscriptions" not in text


def test_commercial_migration_stays_blocked_until_owner_approval(monkeypatch):
    module = _revision(COMMERCIAL)
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "production")
    monkeypatch.delenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED", raising=False)
    with pytest.raises(RuntimeError, match="owner approval required"):
        module.upgrade()
    with pytest.raises(RuntimeError, match="downgrade is disabled"):
        module.downgrade()


@pytest.mark.parametrize("filename", REVISIONS)
def test_any_production_environment_alias_blocks_growth_ddl(monkeypatch, filename):
    module = _revision(filename)
    for key in ("AMICOR_ENVIRONMENT", "APP_ENV", "ENVIRONMENT"):
        for env_name in ("AMICOR_ENVIRONMENT", "APP_ENV", "ENVIRONMENT"):
            monkeypatch.delenv(env_name, raising=False)
        monkeypatch.setenv(key, "production")
        with pytest.raises(RuntimeError, match="blocked in production"):
            module.upgrade()
