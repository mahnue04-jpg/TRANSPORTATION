"""OwnerOps PostgreSQL adapter: restricted-role verify path, diagnostics, acceptance."""
from __future__ import annotations

import os
import re
import sys
import types
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import UserContext
from app.core.nova.central_owner_ops import (
    OWNER_OPS_SCHEMA,
    OWNER_OPS_SCHEMA_VERSION,
    OwnerOpsStorageError,
    OwnerOpsStore,
    sanitize_owner_ops_error,
)


DSN = "postgresql://nova_central_owner_ops_app:secret@ep-fake.neon.tech/nova_central_intelligence_staging"


class _FakeResult:
    def __init__(self, rows=None):
        self._rows = list(rows or [])

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakePostgres:
    """In-memory stand-in for Neon with optional CREATE privilege."""

    def __init__(self, *, allow_create=False, provisioned=True):
        self.allow_create = allow_create
        self.search_path = ("public",)
        self.committed = 0
        self.rolled_back = 0
        self.closed = False
        self.tables: dict[str, list[dict]] = {
            "schema_migrations": [],
            "comments": [],
            "assignments": [],
            "audit_events": [],
            "scheduler_controls": [],
        }
        if provisioned:
            self.tables["schema_migrations"].append({"version": OWNER_OPS_SCHEMA_VERSION})
        self._namespaces = {OWNER_OPS_SCHEMA} if provisioned else set()

    def execute(self, sql, params=None):
        params = params or ()
        text = " ".join(str(sql).split())
        lowered = text.lower()

        if lowered.startswith("set search_path"):
            self.search_path = (OWNER_OPS_SCHEMA, "pg_catalog")
            return _FakeResult()

        if "pg_advisory_xact_lock" in lowered:
            return _FakeResult()

        if lowered.startswith("create "):
            if not self.allow_create:
                raise Exception("permission denied for schema nova_central_owner_ops")
            if "create schema" in lowered:
                self._namespaces.add(OWNER_OPS_SCHEMA)
            return _FakeResult()

        if "from pg_namespace" in lowered:
            if OWNER_OPS_SCHEMA in self._namespaces:
                return _FakeResult([(OWNER_OPS_SCHEMA,)])
            return _FakeResult()

        if "from pg_class" in lowered and "pg_namespace" in lowered:
            if OWNER_OPS_SCHEMA not in self._namespaces:
                return _FakeResult()
            return _FakeResult([(name,) for name in self.tables])

        if "from nova_central_owner_ops.schema_migrations" in lowered or (
            "from schema_migrations" in lowered and OWNER_OPS_SCHEMA in self.search_path
        ):
            version = params[0] if params else OWNER_OPS_SCHEMA_VERSION
            rows = [(row["version"],) for row in self.tables["schema_migrations"] if row["version"] == version]
            return _FakeResult(rows)

        if lowered.startswith("insert into nova_central_owner_ops.schema_migrations") or (
            lowered.startswith("insert into schema_migrations")
        ):
            version = params[0]
            if not any(row["version"] == version for row in self.tables["schema_migrations"]):
                self.tables["schema_migrations"].append({"version": version})
            return _FakeResult()

        table = None
        for name in ("comments", "assignments", "audit_events", "scheduler_controls"):
            if f" into {name} " in f" {lowered} " or f" from {name} " in f" {lowered} " or f" update {name} " in f" {lowered} ":
                table = name
                break
            if f"into nova_central_owner_ops.{name}" in lowered or f"from nova_central_owner_ops.{name}" in lowered:
                table = name
                break
        if table is None and "scheduler_controls" in lowered:
            table = "scheduler_controls"

        if lowered.startswith("insert into"):
            cols = re.search(r"\(([^)]+)\)\s*values", text, re.I)
            assert cols, text
            keys = [part.strip() for part in cols.group(1).split(",")]
            row = {key: params[idx] for idx, key in enumerate(keys)}
            if table == "comments" and any(
                existing.get("organization_id") == row.get("organization_id")
                and existing.get("idempotency_key") == row.get("idempotency_key")
                for existing in self.tables["comments"]
            ):
                raise Exception("duplicate key value violates unique constraint")
            self.tables[table].append(row)
            return _FakeResult()

        if lowered.startswith("select") and table:
            rows = list(self.tables[table])
            values = list(params)
            if re.search(r"\borganization_id\s*=", lowered) and values:
                org = values.pop(0)
                rows = [row for row in rows if row.get("organization_id") == org]
            if re.search(r"\bowner_user_id\s*=", lowered) and values:
                owner = values.pop(0)
                rows = [row for row in rows if row.get("owner_user_id") == owner]
            if re.search(r"\bidempotency_key\s*=", lowered) and values:
                key = values.pop(0)
                rows = [row for row in rows if row.get("idempotency_key") == key]
            if re.search(r"\bid\s*=", lowered) and values:
                entity_id = values.pop(0)
                rows = [row for row in rows if row.get("id") == entity_id]
            ordered = rows
            if "order by" in lowered and "created_at" in lowered:
                ordered = sorted(rows, key=lambda row: row.get("created_at") or "", reverse=True)
            if "order by" in lowered and "updated_at" in lowered:
                ordered = sorted(rows, key=lambda row: row.get("updated_at") or "", reverse=True)
            if "limit" in lowered and values:
                ordered = ordered[: values[0]]
            if table == "comments":
                return _FakeResult([
                    (
                        row["id"], row["organization_id"], row["owner_user_id"], row["product_id"],
                        row.get("parent_id"), row["body_sanitized"], row["created_at"], row["idempotency_key"],
                    )
                    for row in ordered
                ])
            if table == "assignments":
                return _FakeResult([
                    (
                        row["id"], row["organization_id"], row["owner_user_id"], row["product_id"],
                        row["title"], row["priority"], row.get("due_date"), row["status"],
                        row["agent_status"], row["progress_pct"], row["evidence_refs"],
                        row["updated_at"], row["idempotency_key"],
                    )
                    for row in ordered
                ])
            if table == "audit_events":
                return _FakeResult([
                    (
                        row["id"], row["organization_id"], row["actor_user_id"], row["action"],
                        row["entity_type"], row["entity_id"], row.get("detail_sanitized"), row["created_at"],
                    )
                    for row in ordered
                ])
            if table == "scheduler_controls":
                if ordered:
                    row = ordered[0]
                    return _FakeResult([(
                        row["organization_id"], row["paused"], row.get("last_heartbeat_at"),
                        row.get("next_run_at"), row["updated_at"],
                    )])
                return _FakeResult()

        if lowered.startswith("update") and table == "assignments":
            assign_id = params[-1]
            org = params[-2] if "organization_id" in lowered else None
            for row in self.tables["assignments"]:
                if row["id"] == assign_id and (org is None or row["organization_id"] == org):
                    # Best-effort field updates for acceptance tests.
                    if "status=?" in text.replace("%s", "?") or "status=%s" in lowered:
                        pass
            return _FakeResult()

        if lowered.startswith("insert into scheduler_controls") or (
            lowered.startswith("insert into") and table == "scheduler_controls"
        ):
            return _FakeResult()

        raise AssertionError(f"Unhandled SQL in FakePostgres: {text}")

    def commit(self):
        self.committed += 1

    def rollback(self):
        self.rolled_back += 1

    def close(self):
        self.closed = True


def _install_fake_psycopg(monkeypatch, factory):
    module = types.ModuleType("psycopg")

    def connect(dsn, connect_timeout=5):
        assert "secret" in dsn or "postgresql://" in dsn
        return factory(dsn)

    module.connect = connect
    monkeypatch.setitem(sys.modules, "psycopg", module)
    return module


def _staging_env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_CONFIRMED", "true")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_HOST", "ep-fake.neon.tech")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_DATABASE", "nova_central_intelligence_staging")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_USER", "nova_central_owner_ops_app")
    monkeypatch.delenv("NOVA_CENTRAL_OWNER_OPS_ALLOW_MIGRATE", raising=False)


def test_sanitize_never_exposes_credentials():
    exc = RuntimeError("could not connect to postgresql://nova_central_owner_ops_app:super-secret@ep-fake/db Bearer abc.def")
    payload = sanitize_owner_ops_error(exc)
    blob = str(payload)
    assert "super-secret" not in blob
    assert "Bearer abc.def" not in blob
    assert payload["code"] == "connection_failed"


def test_restricted_role_verify_path_without_create(monkeypatch):
    _staging_env(monkeypatch)
    fake = FakePostgres(allow_create=False, provisioned=True)
    created = {"ddl": 0}

    def factory(_dsn):
        return fake

    original_execute = fake.execute

    def guarded(sql, params=None):
        if str(sql).lower().lstrip().startswith("create "):
            created["ddl"] += 1
        return original_execute(sql, params)

    fake.execute = guarded
    _install_fake_psycopg(monkeypatch, factory)
    store = OwnerOpsStore(DSN)
    assert created["ddl"] == 0
    assert store.postgres is True


def test_unprovisioned_schema_reports_schema_not_ready(monkeypatch):
    _staging_env(monkeypatch)
    fake = FakePostgres(allow_create=False, provisioned=False)
    _install_fake_psycopg(monkeypatch, lambda _dsn: fake)
    with pytest.raises(OwnerOpsStorageError) as raised:
        OwnerOpsStore(DSN)
    assert raised.value.code == "schema_not_ready"
    detail = sanitize_owner_ops_error(raised.value)
    assert detail["code"] == "schema_not_ready"
    assert "secret" not in str(detail)


def test_allow_migrate_still_optional_for_provisioner(monkeypatch):
    _staging_env(monkeypatch)
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_ALLOW_MIGRATE", "true")
    fake = FakePostgres(allow_create=True, provisioned=False)
    _install_fake_psycopg(monkeypatch, lambda _dsn: fake)
    store = OwnerOpsStore(DSN)
    assert any(row["version"] == 1 for row in fake.tables["schema_migrations"])
    assert store.postgres is True


def test_postgres_comment_assignment_audit_and_restart(monkeypatch):
    """Simulated Neon restricted role: writes + restart reopen + audit."""
    _staging_env(monkeypatch)
    shared = FakePostgres(allow_create=False, provisioned=True)
    _install_fake_psycopg(monkeypatch, lambda _dsn: shared)

    store = OwnerOpsStore(DSN)
    comment = store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="voiceledger-personal",
        body="Neon acceptance note", idempotency_key="pg-c1",
    )
    assignment = store.create_assignment(
        organization_id="org-a", owner_user_id="user-a", product_id="nova-growth-agent",
        title="Growth launch assignment", idempotency_key="pg-a1", priority="high",
    )
    assert comment["id"]
    assert assignment["status"] == "open"

    reopened = OwnerOpsStore(DSN)
    comments = reopened.list_comments(organization_id="org-a", owner_user_id="user-a")
    assert {row["id"] for row in comments} == {comment["id"]}
    events = reopened.list_audit(organization_id="org-a")
    assert any(event["action"] == "comment_create" for event in events)
    assert any(event["action"] == "assignment_create" for event in events)
    assert shared.committed >= 2


def test_driver_missing_is_sanitized(monkeypatch):
    _staging_env(monkeypatch)
    monkeypatch.setitem(sys.modules, "psycopg", None)
    # Force ImportError path by providing a module without connect that raises on import simulation
    class Boom(types.ModuleType):
        def __getattr__(self, name):
            raise ImportError("No module named psycopg")

    monkeypatch.setitem(sys.modules, "psycopg", Boom("psycopg"))
    # OwnerOps imports psycopg inside __init__; simulate missing by patching builtins
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "psycopg":
            raise ImportError("No module named psycopg")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(OwnerOpsStorageError) as raised:
        OwnerOpsStore(DSN)
    assert raised.value.code == "driver_missing"


def test_staging_api_mount_browser_session_dashboard_language(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("NOVA_CENTRAL_INTELLIGENCE_PRIVATE_DIR", str(tmp_path))
    from app.core.nova.central_staging_api_mount import mount_uid_dashboard_staging_routes

    app = FastAPI()
    mount_uid_dashboard_staging_routes(app)

    def fake_user():
        return UserContext(
            user_id="owner-1",
            email="owner@example.com",
            role="admin",
            organization_id="org-staging",
        )

    app.dependency_overrides[__import__("app.auth", fromlist=["get_current_user_context"]).get_current_user_context] = fake_user

    # browser-session route is mounted; call without bearer → 401 from auth dependency
    client = TestClient(app)
    paths = {getattr(route, "path", None) for route in app.routes}
    assert "/api/auth/browser-session" in paths
    assert "/api/nova/workspace/dashboard" in paths
    assert "/api/nova/language" in paths

    dash = client.get("/api/nova/workspace/dashboard")
    assert dash.status_code == 200
    body = dash.json()
    assert body["recent_work"] == []
    assert body["staging_lean_dashboard"] is True

    language = client.get("/api/nova/language")
    assert language.status_code == 200
    assert language.json()["screen_language"] == "en"

    updated = client.put("/api/nova/language", json={"screen_language": "so"})
    assert updated.status_code == 200
    assert updated.json()["screen_language"] == "so"
    assert updated.json()["persisted"] is True
    assert client.get("/api/nova/language").json()["screen_language"] == "so"


def test_authenticated_owner_ops_comment_assignment_audit_api(tmp_path: Path, monkeypatch):
    """Authenticated comment/assignment writes, audit, restart persistence, sanitized 503."""
    from app.core.nova.router import require_nova_access
    from app.core.nova.work_revenue.router import require_work_revenue_owner, router
    from app.auth import get_current_user_context

    db_path = tmp_path / "owner-ops-api.sqlite3"
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_ENABLED", "true")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_ORG", "org1")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_EMAIL", "owner@example.com")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_USER_ID", "u1")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_DATABASE", str(db_path))

    app = FastAPI()
    app.include_router(router)

    def fake_user():
        return UserContext(
            user_id="u1",
            email="owner@example.com",
            role="admin",
            organization_id="org1",
        )

    app.dependency_overrides[get_current_user_context] = fake_user
    app.dependency_overrides[require_nova_access] = fake_user
    app.dependency_overrides[require_work_revenue_owner] = fake_user
    client = TestClient(app)

    created = client.post(
        "/api/nova/work/owner-ops/comments",
        json={
            "product_id": "work-revenue",
            "body": "API acceptance comment",
            "idempotency_key": "api-c1",
        },
    )
    assert created.status_code == 200, created.text
    listed = client.get("/api/nova/work/owner-ops/comments")
    assert listed.status_code == 200
    assert len(listed.json()["comments"]) == 1

    assigned = client.post(
        "/api/nova/work/owner-ops/assignments",
        json={
            "product_id": "nova-growth-agent",
            "title": "API acceptance assignment",
            "idempotency_key": "api-a1",
            "priority": "normal",
        },
    )
    assert assigned.status_code == 200, assigned.text
    audit = client.get("/api/nova/work/owner-ops/audit")
    assert audit.status_code == 200
    actions = {event["action"] for event in audit.json()["events"]}
    assert "comment_create" in actions
    assert "assignment_create" in actions

    reopened = OwnerOpsStore(str(db_path))
    assert len(reopened.list_comments(organization_id="org1", owner_user_id="u1")) == 1

    monkeypatch.setenv(
        "NOVA_CENTRAL_OWNER_OPS_DATABASE",
        "postgresql://nova_central_owner_ops_app:super-secret@ep-fake/neon",
    )
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_CONFIRMED", "true")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_HOST", "ep-fake")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_DATABASE", "neon")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_USER", "nova_central_owner_ops_app")
    failed = client.get("/api/nova/work/owner-ops/comments")
    assert failed.status_code == 503
    assert "super-secret" not in failed.text
    detail = failed.json()["detail"]
    assert isinstance(detail, dict)
    assert detail["code"] in {"driver_missing", "connection_failed", "storage_unavailable", "schema_not_ready"}


@pytest.mark.skipif(
    os.getenv("NOVA_CENTRAL_OWNER_OPS_LOCAL_POSTGRES_TEST") != "true",
    reason="Disposable local PostgreSQL service not enabled",
)
def test_live_local_postgres_restricted_role_acceptance(monkeypatch):
    """Optional CI/local Neon-shaped acceptance against a disposable Postgres."""
    import psycopg

    host = os.getenv("NOVA_CENTRAL_OWNER_OPS_TEST_HOST", "127.0.0.1")
    dbname = os.getenv("NOVA_CENTRAL_OWNER_OPS_TEST_DATABASE", "nova_central_ops_ci")
    user = os.getenv("NOVA_CENTRAL_OWNER_OPS_TEST_USER", "nova_central_owner_ops_app")
    password = os.getenv("NOVA_CENTRAL_OWNER_OPS_TEST_PASSWORD", "nova_ci_local_only")
    dsn = f"postgresql://{user}:{password}@{host}:5432/{dbname}"

    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_CONFIRMED", "true")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_HOST", host)
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_DATABASE", dbname)
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_USER", user)
    monkeypatch.delenv("NOVA_CENTRAL_OWNER_OPS_ALLOW_MIGRATE", raising=False)

    # Provisioner role (if available) applies schema once; app role only SELECTs.
    provisioner = os.getenv("NOVA_CENTRAL_OWNER_OPS_TEST_PROVISIONER_DSN", "").strip()
    if provisioner:
        sql_path = Path(__file__).resolve().parents[2] / "sql" / "nova_central_owner_ops_v1.sql"
        # Prefer TRANSPORTATION-local copy when present; else skip provisioner apply.
        statements = []
        if sql_path.is_file():
            statements = [part.strip() for part in sql_path.read_text().split(";") if part.strip()]
        with psycopg.connect(provisioner, connect_timeout=5) as conn:
            for statement in statements:
                conn.execute(statement)
            conn.commit()

    store = OwnerOpsStore(dsn)
    comment = store.create_comment(
        organization_id="org-ci", owner_user_id="user-ci", product_id="work-revenue",
        body="Live postgres acceptance", idempotency_key="live-c1",
    )
    reopened = OwnerOpsStore(dsn)
    assert any(row["id"] == comment["id"] for row in reopened.list_comments(
        organization_id="org-ci", owner_user_id="user-ci",
    ))
