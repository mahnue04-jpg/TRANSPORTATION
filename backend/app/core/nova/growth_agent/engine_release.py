"""Standalone Growth Engine release. Does not run Alembic or open a database."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import sqlalchemy as sa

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


def rehearse_cutover(environment: dict[str, str] | None = None) -> dict[str, Any]:
    """Read-only cutover rehearsal. Does not deploy, migrate, or send mail."""
    from app.core.nova.growth_agent.production_preflight import validate

    env = {str(key): str(value) for key, value in (environment or os.environ).items()}
    ok, message = validate(env)
    missing_true = [
        name for name in ACTIVATION["required_true"]
        if env.get(name, "").strip().lower() not in {"1", "true", "yes", "on"}
    ]
    bad_false = [
        name for name in ACTIVATION["required_false"]
        if env.get(name, "").strip().lower() not in {"", "false", "0", "no", "off"}
    ]
    pin_mismatches = [
        name for name, expected in ACTIVATION["pins"].items()
        if env.get(name, "").strip() != expected
    ]
    mailbox_ready = all(env.get(name, "").strip() for name in ACTIVATION["mailbox_before_any_send"])
    return {
        "ok": ok and not missing_true and not bad_false and not pin_mismatches,
        "preflight": message,
        "missing_true": missing_true,
        "unsafe_false": bad_false,
        "pin_mismatches": pin_mismatches,
        "mailbox_ready_for_send": mailbox_ready,
        "live_email_disabled": not mailbox_ready,
        "migration": ACTIVATION["migration"],
        "alembic_stamp": ACTIVATION["alembic_stamp"],
        "approved_sha": env.get("NOVA_GA_APPROVED_PRODUCTION_SHA", ""),
        "render_commit": env.get("RENDER_GIT_COMMIT", ""),
    }


def _production_locked() -> bool:
    for name in ("AMICOR_ENVIRONMENT", "ENVIRONMENT", "APP_ENV"):
        if os.getenv(name, "").strip().lower() in {"production", "prod"}:
            return True
    return False


_GUARD = re.compile(r"DO\s+\$guard\$.*?\$guard\$", re.DOTALL)
_HOST = re.compile(r"^-- require host ([a-z0-9-]+)$", re.MULTILINE)
_REJECT_HOST = re.compile(r"^-- reject host ([a-z0-9-]+)$", re.MULTILINE)
_DATABASE = re.compile(r"current_database\(\) IS DISTINCT FROM '([a-z0-9_]+)'")
_REJECT_DATABASE = re.compile(r"current_database\(\) = '([a-z0-9_]+)'")
_STAMP = re.compile(r"version_num = '([0-9]{8}_[a-z0-9_]+)'")


def parse_guards(sql: str) -> dict[str, str]:
    """Read the safeguards from the SQL file. Callers do not supply their own."""
    host = _HOST.search(sql)
    reject_host = _REJECT_HOST.search(sql)
    database = _DATABASE.search(sql)
    reject_database = _REJECT_DATABASE.search(sql)
    stamp = _STAMP.search(sql)
    guards = list(_GUARD.finditer(sql))
    if not all((host, reject_host, database, reject_database, stamp)) or len(guards) != 2:
        raise RuntimeError("Standalone Growth SQL is missing a safeguard")
    if not sql.lstrip().startswith("--") or "\nBEGIN;" not in sql or not sql.rstrip().endswith("COMMIT;"):
        raise RuntimeError("Standalone Growth SQL is missing an explicit transaction")
    lowered = sql.lower()
    if lowered.count("count(*) from alembic_version) <> 1") < 2 or "not exists (" in lowered:
        raise RuntimeError("Standalone Growth SQL must require exactly one Alembic stamp")
    return {
        "host": host.group(1),
        "reject_host": reject_host.group(1),
        "database": database.group(1),
        "reject_database": reject_database.group(1),
        "stamp": stamp.group(1),
    }


def _source_without_comments(sql: str) -> str:
    kept = []
    for line in sql.splitlines():
        if line.strip().startswith("--"):
            continue
        kept.append(line)
    return "\n".join(kept)


def _sections(sql: str) -> tuple[list[str], list[str]]:
    source = _source_without_comments(sql)
    guards = [match.group(0).strip() for match in _GUARD.finditer(source)]
    remainder = _GUARD.sub("", source)
    statements = []
    for part in remainder.split(";"):
        statement = part.strip()
        if statement and statement not in {"BEGIN", "COMMIT"}:
            statements.append(statement)
    return guards, statements


def _reject_unexpected(statement: str) -> str:
    lowered = " ".join(statement.lower().split())
    if any(token in lowered for token in ("insert ", "update ", "delete ", "drop ", "alter ", "truncate ", "nova_ops_", "stripe")):
        raise RuntimeError("Standalone Growth SQL contains a forbidden statement")
    if lowered.startswith("do $guard$"):
        if "alembic_version" not in lowered or "current_database()" not in lowered:
            raise RuntimeError("Standalone Growth SQL contains an unexpected statement")
        return "guard"
    allowed = lowered.startswith("create table if not exists nova_ga_engine_") or lowered.startswith(
        "create index if not exists ix_nova_ga_engine_"
    )
    if not allowed:
        raise RuntimeError("Standalone Growth SQL contains an unexpected statement")
    return statement.split()[5]


def verify_production_host(database_url: str) -> dict[str, str]:
    """Confirm the production host from the URL. Do not connect or execute SQL."""
    guards = parse_guards(SQL_PATH.read_text(encoding="utf-8"))
    parsed = urlsplit(database_url)
    host = (parsed.hostname or "").lower()
    database = parsed.path.lstrip("/").split("/")[0]
    if parsed.scheme not in {"postgres", "postgresql", "postgresql+psycopg2"} or host != guards["host"] or host == guards["reject_host"]:
        raise RuntimeError("Growth engine migration refused: database host is not production")
    if database != guards["database"] or database == guards["reject_database"]:
        raise RuntimeError("Growth engine migration refused: database identity is not production amicor")
    return {"host": host, "database": database, "stamp": guards["stamp"]}


def _stamps(connection) -> list[str]:
    return list(connection.execute(sa.text(
        "SELECT version_num FROM alembic_version ORDER BY version_num"
    )).scalars())


def _end_read(connection) -> None:
    if connection.in_transaction():
        connection.rollback()


def apply_standalone_sql(connection, *, database_url: str, stop_before: str | None = None) -> list[str]:
    """Create only the engine tables inside one transaction.

    The production host is verified from the URL before this connection is used.
    The Alembic table must contain exactly one row, and that row must be the
    expected stamp. A later failure rolls the transaction back.
    """
    target = verify_production_host(database_url)
    if _production_locked() and os.getenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED") != "true":
        raise RuntimeError(
            "Growth engine schema migration blocked in production: owner approval required"
        )
    sql = SQL_PATH.read_text(encoding="utf-8")
    guards = parse_guards(sql)
    connected_host = (connection.engine.url.host or "").lower()
    if connected_host and connected_host != target["host"]:
        raise RuntimeError("Growth engine migration refused: database host is not production")
    if connection.dialect.name == "postgresql" and connection.engine.url.database != target["database"]:
        raise RuntimeError("Growth engine migration refused: database identity is not production amicor")
    stamps = _stamps(connection)
    _end_read(connection)
    if stamps != [guards["stamp"]]:
        raise RuntimeError(
            "Growth engine migration refused: Alembic stamp must be exactly 20260918_nova_v3_live_infrastructure"
        )
    guard_sql, statements = _sections(sql)
    if len(guard_sql) != 2:
        raise RuntimeError("Standalone Growth SQL is missing a safeguard")
    for statement in guard_sql + statements:
        _reject_unexpected(statement)
    present_before = set(sa.inspect(connection).get_table_names())
    _end_read(connection)
    applied: list[str] = []
    dialect = connection.dialect.name
    try:
        with connection.begin():
            if dialect == "postgresql":
                connection.exec_driver_sql(guard_sql[0])
            for statement in statements:
                name = _reject_unexpected(statement)
                if stop_before and stop_before in statement:
                    raise RuntimeError("Growth engine migration aborted before commit")
                connection.exec_driver_sql(statement)
                applied.append(name)
            if _stamps(connection) != [guards["stamp"]]:
                raise RuntimeError("Growth engine migration aborted: Alembic stamp must be exactly 20260918_nova_v3_live_infrastructure")
            if dialect == "postgresql":
                connection.exec_driver_sql(guard_sql[1])
    except Exception:
        if connection.in_transaction():
            connection.rollback()
        _remove_tables_created_by_failed_attempt(connection, present_before)
        raise
    return applied


def _remove_tables_created_by_failed_attempt(connection, present_before: set[str]) -> None:
    """Undo empty engine tables if the database committed DDL before the failure.

    PostgreSQL rolls the transaction back, so this finds nothing to remove.
    A table that already existed, or one that has rows, is left in place.
    """
    present_after = set(sa.inspect(connection).get_table_names())
    for name in ENGINE_TABLES:
        if name in present_before or name not in present_after:
            continue
        occupied = connection.execute(sa.text(f"SELECT COUNT(*) FROM {name}")).scalar()
        if occupied:
            raise RuntimeError("Growth engine migration refused to remove an occupied table")
        connection.exec_driver_sql(f"DROP TABLE {name}")
    if connection.in_transaction():
        connection.commit()
