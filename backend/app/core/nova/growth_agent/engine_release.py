"""Standalone Growth Engine release. Does not run Alembic or open a database."""

from __future__ import annotations

import os
from pathlib import Path

SQL_PATH = (
    Path(__file__).resolve().parents[4]
    / "migrations"
    / "standalone"
    / "20261130_nova_ga_engine.sql"
)

ENGINE_TABLES = (
    "nova_ga_engine_settings",
    "nova_ga_engine_prospects",
    "nova_ga_engine_outreach",
    "nova_ga_engine_proposals",
    "nova_ga_engine_runs",
)

# Exact flags for the isolated production launcher. Schema approval is a
# one-session gate for the standalone SQL file, not a running-service flag.
# Pin NOVA_GA_APPROVED_PRODUCTION_SHA to the commit that contains this file.
ACTIVATION = {
    "required_true": (
        "NOVA_GA_ISOLATED_SKIP_DB_BOOTSTRAP",
        "NOVA_GROWTH_AGENT_ENABLED",
        "NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED",
    ),
    "required_false": (
        "NOVA_STRIPE_LIVE_ENABLED",
        "NOVA_GROWTH_AGENT_BACKGROUND_WORKER",
        "NOVA_GROWTH_AGENT_RETENTION_SCHEDULE_ENABLED",
        "NOVA_GROWTH_AGENT_RETENTION_DELETE_ENABLED",
        "NOVA_GROWTH_AGENT_DEMO_MODE",
        "NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED",
    ),
    "pins": {
        "APP_ENV": "production",
        "AMICOR_ENVIRONMENT": "production",
        "ENVIRONMENT": "production",
        "NOVA_GROWTH_LIVE_PRICE_ID": "price_1UhF8rBCDlIbm4gm9w6RN9JJ",
    },
    "mailbox_before_any_send": (
        "NOVA_GROWTH_AUTHORIZED_EMAIL",
        "MARKETING_SMTP_HOST",
        "MARKETING_SMTP_FROM",
    ),
    "inbox_before_reply_monitoring": ("NOVA_GROWTH_AUTHORIZED_INBOX",),
    "migration": str(SQL_PATH.name),
    "alembic_stamp": "unchanged",
}


def _production_locked() -> bool:
    for name in ("AMICOR_ENVIRONMENT", "ENVIRONMENT", "APP_ENV"):
        if os.getenv(name, "").strip().lower() in {"production", "prod"}:
            return True
    return False


def _statements(sql: str) -> list[str]:
    lines = []
    for line in sql.splitlines():
        stripped = line.strip()
        if stripped.startswith("--"):
            continue
        lines.append(line)
    body = "\n".join(lines)
    return [part.strip() for part in body.split(";") if part.strip()]


def apply_standalone_sql(connection) -> list[str]:
    """Create only the engine tables. Leave alembic_version and other rows alone."""
    if _production_locked() and os.getenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED") != "true":
        raise RuntimeError(
            "Growth engine schema migration blocked in production: owner approval required"
        )
    sql = SQL_PATH.read_text(encoding="utf-8")
    applied: list[str] = []
    for statement in _statements(sql):
        lowered = " ".join(statement.lower().split())
        if any(token in lowered for token in ("alembic_version", "drop ", "alter ", "nova_ops_", "stripe")):
            raise RuntimeError("Standalone Growth SQL contains a forbidden statement")
        allowed = lowered.startswith("create table if not exists nova_ga_engine_") or lowered.startswith(
            "create index if not exists ix_nova_ga_engine_"
        )
        if not allowed:
            raise RuntimeError("Standalone Growth SQL contains an unexpected statement")
        connection.exec_driver_sql(statement)
        applied.append(statement.split()[5] if lowered.startswith("create index") else statement.split()[5])
    return applied
