"""Additive Growth Agent table ensure for local/test SQLite. No production DDL."""

from __future__ import annotations

import os

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.core.nova.growth_agent.models import GROWTH_AGENT_TABLES
from app.db.session import Base, engine as default_engine


def _production_locked() -> bool:
    for name in ("AMICOR_ENVIRONMENT", "ENVIRONMENT", "APP_ENV"):
        if os.getenv(name, "").strip().lower() in {"production", "prod"}:
            return True
    return False


def ensure_growth_agent_schema(bind: Engine | None = None) -> dict[str, object]:
    """Create missing Growth Agent tables. Skips when production-locked."""
    if _production_locked():
        return {"skipped": True, "reason": "production_schema_locked"}
    engine = bind or default_engine
    existing = set(inspect(engine).get_table_names())
    missing = [table for table in GROWTH_AGENT_TABLES if table.name not in existing]
    if missing:
        Base.metadata.create_all(bind=engine, tables=missing)
    added = _add_subscription_columns(engine)
    added.extend(_add_inquiry_columns(engine))
    return {
        "skipped": False,
        "created": [table.name for table in missing],
        "columns_added": added,
        "present": [table.name for table in GROWTH_AGENT_TABLES],
    }


def _add_subscription_columns(engine: Engine) -> list[str]:
    """Add payment columns to a table created before test checkout."""
    table = "nova_ga_customer_subscriptions"
    existing = set(inspect(engine).get_table_names())
    if table not in existing:
        return []
    present = {column["name"] for column in inspect(engine).get_columns(table)}
    statements = {
        "stripe_checkout_session_id": "ALTER TABLE nova_ga_customer_subscriptions ADD COLUMN stripe_checkout_session_id VARCHAR(128)",
        "stripe_subscription_id": "ALTER TABLE nova_ga_customer_subscriptions ADD COLUMN stripe_subscription_id VARCHAR(128)",
        "stripe_customer_id": "ALTER TABLE nova_ga_customer_subscriptions ADD COLUMN stripe_customer_id VARCHAR(64)",
    }
    added = []
    with engine.begin() as connection:
        for name, statement in statements.items():
            if name in present:
                continue
            connection.execute(text(statement))
            added.append(name)
    return added


def _add_inquiry_columns(engine: Engine) -> list[str]:
    """Add website fields to an inquiry table created before genuine intake."""
    table = "nova_ga_website_inquiries"
    if table not in set(inspect(engine).get_table_names()):
        return []
    present = {column["name"] for column in inspect(engine).get_columns(table)}
    statements = {
        "email": "ALTER TABLE nova_ga_website_inquiries ADD COLUMN email VARCHAR(254) DEFAULT '' NOT NULL",
        "company": "ALTER TABLE nova_ga_website_inquiries ADD COLUMN company VARCHAR(160) DEFAULT '' NOT NULL",
        "product": "ALTER TABLE nova_ga_website_inquiries ADD COLUMN product VARCHAR(80) DEFAULT '' NOT NULL",
        "message": "ALTER TABLE nova_ga_website_inquiries ADD COLUMN message VARCHAR(2000) DEFAULT '' NOT NULL",
        "source": "ALTER TABLE nova_ga_website_inquiries ADD COLUMN source VARCHAR(40) DEFAULT 'owner_review' NOT NULL",
    }
    added = []
    with engine.begin() as connection:
        for name, statement in statements.items():
            if name in present:
                continue
            connection.execute(text(statement))
            added.append(name)
    return added
