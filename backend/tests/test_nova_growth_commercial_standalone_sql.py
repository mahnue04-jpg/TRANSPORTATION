"""Rehearse the standalone Growth SQL on a disposable local PostgreSQL database."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

SQL_PATH = Path(__file__).resolve().parents[1] / "migrations/standalone/20261129_nova_ga_commercial_standalone.sql"
STAMP = "20260918_nova_v3_live_infrastructure"
GROWTH_TABLES = (
    "nova_ga_appointment_services", "nova_ga_appointments", "nova_ga_audit_events",
    "nova_ga_availability_rules", "nova_ga_business_profiles", "nova_ga_consent_records",
    "nova_ga_contact_identities", "nova_ga_contacts", "nova_ga_conversation_messages",
    "nova_ga_conversations", "nova_ga_delivery_attempts", "nova_ga_idempotency_keys",
    "nova_ga_integration_connections", "nova_ga_lead_events", "nova_ga_rate_limit_counters",
    "nova_ga_retention_schedule_runs", "nova_ga_usage_events", "nova_ga_widget_installations",
    "nova_ga_worker_heartbeats", "nova_ga_workflow_definitions", "nova_ga_workflow_runs",
)
COMMERCIAL = (
    "nova_ga_customer_subscriptions", "nova_ga_growth_payment_events", "nova_ga_website_inquiries",
)
URL = os.getenv("NOVA_GA_STANDALONE_PG_URL")
pytestmark = pytest.mark.skipif(not URL, reason="disposable local amicor database required")


def _connect():
    import psycopg2
    if "render.com" in URL or "dpg-" in URL:
        raise RuntimeError("refusing hosted database")
    return psycopg2.connect(URL)


def _seed(connection):
    with connection.cursor() as cursor:
        cursor.execute("DROP SCHEMA public CASCADE")
        cursor.execute("CREATE SCHEMA public")
        cursor.execute("CREATE TABLE alembic_version (version_num VARCHAR(255) PRIMARY KEY)")
        cursor.execute("INSERT INTO alembic_version (version_num) VALUES (%s)", (STAMP,))
        cursor.execute("CREATE TABLE platform_users (id VARCHAR(36) PRIMARY KEY, email TEXT)")
        cursor.execute("INSERT INTO platform_users VALUES ('user-1','owner@example.invalid'),('user-2','staff@example.invalid')")
        cursor.execute("CREATE TABLE nova_operations_subscriptions (id VARCHAR(36) PRIMARY KEY, status TEXT)")
        cursor.execute("INSERT INTO nova_operations_subscriptions VALUES ('ops-1','live')")
        for name in GROWTH_TABLES:
            cursor.execute(f"CREATE TABLE {name} (id VARCHAR(36) PRIMARY KEY, marker TEXT)")
            cursor.execute(f"INSERT INTO {name} VALUES (%s,'preserved')", (f"{name}-row",))
    connection.commit()


def _statements(script: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    index = 0
    dollar = False
    while index < len(script):
        if script.startswith("--", index) and not dollar:
            newline = script.find("\n", index)
            index = len(script) if newline < 0 else newline + 1
            continue
        if script.startswith("$$", index):
            dollar = not dollar
            buf.append("$$")
            index += 2
            continue
        character = script[index]
        if character == ";" and not dollar:
            statement = "".join(buf).strip()
            if statement:
                parts.append(statement)
            buf = []
            index += 1
            continue
        buf.append(character)
        index += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _run(connection):
    import psycopg2

    if connection.status != psycopg2.extensions.STATUS_READY:
        connection.rollback()
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            for statement in _statements(SQL_PATH.read_text(encoding="utf-8")):
                cursor.execute(statement)
    except Exception:
        connection.rollback()
        connection.autocommit = False
        raise
    connection.autocommit = False


def _counts(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT version_num FROM alembic_version")
        versions = [row[0] for row in cursor.fetchall()]
        cursor.execute("SELECT COUNT(*) FROM platform_users")
        users = cursor.fetchone()[0]
        cursor.execute("SELECT status FROM nova_operations_subscriptions")
        operations = cursor.fetchone()[0]
        growth = {}
        for name in GROWTH_TABLES:
            cursor.execute(f"SELECT COUNT(*) FROM {name}")
            growth[name] = cursor.fetchone()[0]
    return versions, users, operations, growth


def test_sql_text_leaves_history_and_other_tables_alone():
    script = SQL_PATH.read_text(encoding="utf-8").lower()
    assert "insert into alembic_version" not in script
    assert "update alembic_version" not in script
    assert "delete from alembic_version" not in script
    assert "drop table" not in script
    assert "upgrade head" not in script


def test_rehearsal_preserves_rows_and_is_idempotent():
    connection = _connect()
    try:
        assert connection.info.dbname == "amicor"
        _seed(connection)
        before = _counts(connection)
        _run(connection)
        _run(connection)
        assert _counts(connection) == before
        with connection.cursor() as cursor:
            for table in COMMERCIAL:
                cursor.execute(
                    "SELECT COUNT(*) FROM pg_constraint WHERE contype='f' AND conrelid=%s::regclass",
                    (f"public.{table}",),
                )
                assert cursor.fetchone()[0] == 0
            cursor.execute(
                "SELECT indexname FROM pg_indexes WHERE schemaname='public' AND indexname IN ('ix_nova_ga_subscription_org','ix_nova_ga_inquiry_org') ORDER BY 1"
            )
            assert [row[0] for row in cursor.fetchall()] == ["ix_nova_ga_inquiry_org", "ix_nova_ga_subscription_org"]
            cursor.execute(
                "SELECT conname FROM pg_constraint WHERE conname IN ('uq_nova_ga_growth_event','uq_nova_ga_inquiry_org_key') ORDER BY 1"
            )
            assert [row[0] for row in cursor.fetchall()] == ["uq_nova_ga_growth_event", "uq_nova_ga_inquiry_org_key"]
            cursor.execute(
                "INSERT INTO nova_ga_customer_subscriptions (id,organization_id,actor_user_id,package,product,status,amount_cents,pricing_status,payload_json,created_at,updated_at) VALUES ('sub-1','org-1','user-1','supervised_intake','nova_growth_supervised_intake','active',7900,'approved_test','{}'::json,NOW(),NOW())"
            )
            cursor.execute(
                "INSERT INTO nova_ga_website_inquiries (id,organization_id,source_key,name,created_at) VALUES ('inq-1','org-1','lead:web:1','Ada',NOW())"
            )
        connection.commit()
        _run(connection)
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM nova_ga_customer_subscriptions")
            assert cursor.fetchone()[0] == 1
            cursor.execute("SELECT email, source, consent, is_synthetic, status FROM nova_ga_website_inquiries")
            assert cursor.fetchone() == ("", "owner_review", False, True, "needs_review")
    finally:
        connection.close()


def test_wrong_stamp_rolls_back():
    connection = _connect()
    try:
        _seed(connection)
        with connection.cursor() as cursor:
            cursor.execute("UPDATE alembic_version SET version_num='unrelated'")
        connection.commit()
        with pytest.raises(Exception, match="production Alembic stamp"):
            _run(connection)
    finally:
        connection.close()
    check = _connect()
    try:
        with check.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.nova_ga_customer_subscriptions')")
            assert cursor.fetchone()[0] is None
            cursor.execute("SELECT version_num FROM alembic_version")
            assert cursor.fetchone()[0] == "unrelated"
    finally:
        check.close()
