"""Owner ops store: persistence, idempotency, tenant isolation, XSS sanitization."""
from pathlib import Path

import pytest

from app.core.nova.central_owner_ops import OwnerOpsStore, sanitize_text, storage_durability_for_path


@pytest.fixture()
def store(tmp_path: Path):
    return OwnerOpsStore(tmp_path / "owner-ops.sqlite")


def test_create_reply_update_and_restart(tmp_path: Path, store: OwnerOpsStore):
    comment = store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="voiceledger-personal",
        body="Ship Personal preview notes", idempotency_key="c1",
    )
    reply = store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="voiceledger-personal",
        body="Threaded follow-up", idempotency_key="c2", parent_id=comment["id"],
    )
    assert reply["parent_id"] == comment["id"]
    assignment = store.create_assignment(
        organization_id="org-a", owner_user_id="user-a", product_id="nova-operations-agent",
        title="Verify Operations fulfillment", idempotency_key="a1", priority="high",
        due_date="2026-12-15",
    )
    updated = store.update_assignment(
        organization_id="org-a", owner_user_id="user-a", assignment_id=assignment["id"],
        status="in_progress", agent_status="waiting_owner", progress_pct=40,
        evidence_refs=["ledger-run-1"],
    )
    assert updated["progress_pct"] == 40
    reopened = OwnerOpsStore(tmp_path / "owner-ops.sqlite")
    comments = reopened.list_comments(organization_id="org-a", owner_user_id="user-a")
    assert {row["id"] for row in comments} == {comment["id"], reply["id"]}
    assignments = reopened.list_assignments(organization_id="org-a", owner_user_id="user-a")
    assert assignments[0]["status"] == "in_progress"
    events = reopened.list_audit(organization_id="org-a")
    assert any(event["action"] == "assignment_update" for event in events)


def test_idempotent_replay(store: OwnerOpsStore):
    first = store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="work-revenue",
        body="Same note", idempotency_key="same",
    )
    second = store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="work-revenue",
        body="Same note", idempotency_key="same",
    )
    assert first["id"] == second["id"]
    assert len(store.list_comments(organization_id="org-a", owner_user_id="user-a")) == 1


def test_cross_tenant_and_owner_isolation(store: OwnerOpsStore):
    store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="cfss-budget-copilot",
        body="Tenant A", idempotency_key="t1",
    )
    assert store.list_comments(organization_id="org-b", owner_user_id="user-a") == []
    assert store.list_comments(organization_id="org-a", owner_user_id="user-b") == []


def test_rejects_xss_secrets_and_bad_enums(store: OwnerOpsStore):
    cleaned = sanitize_text("<script>alert(1)</script>Safe", max_len=4000)
    assert "<script>" not in cleaned
    assert "Safe" in cleaned
    with pytest.raises(ValueError):
        sanitize_text("key sk_test_1234567890abcdef", max_len=4000)
    with pytest.raises(ValueError):
        store.create_assignment(
            organization_id="org-a", owner_user_id="user-a", product_id="nope",
            title="Bad product", idempotency_key="x1",
        )
    with pytest.raises(ValueError):
        store.create_assignment(
            organization_id="org-a", owner_user_id="user-a", product_id="nova-growth-agent",
            title="Bad priority", idempotency_key="x2", priority="critical",
        )


def test_scheduler_never_authorizes_dispatch(store: OwnerOpsStore):
    state = store.set_scheduler(organization_id="org-a", actor_user_id="user-a", paused=True)
    assert state["dispatch_authorized"] is False
    summary = store.summary(organization_id="org-a", owner_user_id="user-a")
    assert summary["dispatch_authorized"] is False
    assert summary["scheduler"]["paused"] is True


def test_storage_durability_classification(tmp_path: Path, monkeypatch):
    ephemeral_path = tmp_path / "owner-ops.sqlite"
    assert storage_durability_for_path(str(ephemeral_path)) == "ephemeral"
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_PERSISTENT", "true")
    assert storage_durability_for_path(str(ephemeral_path)) == "ephemeral"
    monkeypatch.delenv("NOVA_CENTRAL_OWNER_OPS_PERSISTENT", raising=False)
    durable = tmp_path / "var" / "data" / "owner-ops.sqlite"
    durable.parent.mkdir(parents=True)
    durable.write_text("x", encoding="utf-8")
    monkeypatch.setattr(
        "app.core.nova.central_owner_ops.DURABLE_DB_ROOTS",
        (str(tmp_path / "var" / "data"),),
    )
    assert storage_durability_for_path(str(durable)) == "ephemeral"


def test_summary_and_heartbeat_recording(store: OwnerOpsStore):
    store.set_scheduler(organization_id="org-a", actor_user_id="user-a", paused=True)
    summary = store.summary(organization_id="org-a", owner_user_id="user-a")
    assert summary["storage_durability"] == "ephemeral"
    first = summary["scheduler"]["last_heartbeat_at"]
    assert first is None
    assert store.get_scheduler(organization_id="org-a")["last_heartbeat_at"] is None
    again = store.record_scheduler_heartbeat(organization_id="org-a")
    assert again["last_heartbeat_at"]
    assert again["dispatch_authorized"] is False
    assert again["paused"] is True
    assert store.summary(organization_id="org-a", owner_user_id="user-a")["scheduler"]["last_heartbeat_at"] is None


def test_summary_uses_execution_ledger_not_owner_heartbeat(store: OwnerOpsStore):
    store.set_scheduler(
        organization_id="org-a",
        actor_user_id="user-a",
        paused=True,
        next_run_at="2026-12-11T18:00:00+00:00",
    )
    store.record_scheduler_heartbeat(organization_id="org-a")
    rows = [{
        "job": "website_audit",
        "period": "2026-12-10",
        "run_id": "abc123",
        "status": "SUCCEEDED",
        "started_at": "2026-12-10T11:00:00+00:00",
        "finished_at": "2026-12-10T12:00:00+00:00",
        "summary": {"observed": 2, "qualified": 1, "held": 0, "errors": 0},
    }, {
        "job": "sam_discovery",
        "period": "2026-12-09",
        "run_id": "def456",
        "status": "FAILED",
        "started_at": "2026-12-09T10:00:00+00:00",
        "finished_at": "2026-12-09T10:05:00+00:00",
        "summary": {"observed": 0, "qualified": 0, "held": 0, "errors": 1},
    }]
    summary = store.summary(organization_id="org-a", owner_user_id="user-a", execution_rows=rows)
    scheduler = summary["scheduler"]
    assert scheduler["paused"] is True
    assert scheduler["last_heartbeat_at"] == "2026-12-10T12:00:00+00:00"
    assert scheduler["heartbeat_source"] == "execution_ledger"
    assert scheduler["last_execution"]["job"] == "website_audit"
    assert scheduler["failure_count"] == 1
    assert scheduler["worker_activity_verified"] is True
    assert scheduler["owner_refresh_is_not_worker_heartbeat"] is True
    assert scheduler["next_run_at"] == "2026-12-11T18:00:00+00:00"
    assert summary["scheduler_evidence"]["dispatch_authorized"] is False


def test_postgres_dsn_requires_staging_confirmation(monkeypatch):
    from app.core.nova.central_owner_ops import validate_owner_ops_postgres_dsn
    dsn = "postgresql://owner_ops:secret@db.example/nova_central_ops"
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    monkeypatch.delenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_CONFIRMED", raising=False)
    with pytest.raises(ValueError, match="staging confirmation"):
        validate_owner_ops_postgres_dsn(dsn)
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_CONFIRMED", "true")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_HOST", "db.example")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_DATABASE", "nova_central_ops")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_USER", "owner_ops")
    assert validate_owner_ops_postgres_dsn(dsn) == dsn
    with pytest.raises(ValueError, match="customer"):
        validate_owner_ops_postgres_dsn("postgresql://u:p@prod-customer.db/x")
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValueError, match="production"):
        validate_owner_ops_postgres_dsn(dsn)


def test_postgres_durability_flag(monkeypatch):
    from app.core.nova.central_owner_ops import postgres_storage_durability
    monkeypatch.delenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_VERIFIED", raising=False)
    assert postgres_storage_durability() == "postgresql_unverified"
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_POSTGRES_VERIFIED", "true")
    assert postgres_storage_durability() == "postgresql"
