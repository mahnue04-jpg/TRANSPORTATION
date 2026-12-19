"""Independent execution queue: leases, recovery, isolation, quota, dashboard."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth import UserContext, get_current_user_context
from app.core.nova.execution_queue.backup import dump_tables, restore_backup, write_backup
from app.core.nova.execution_queue.dashboard import build_dashboard_snapshot
from app.core.nova.execution_queue.models import AmicorExecTask
from app.core.nova.execution_queue.queue import ExecutionQueue, iso
from app.core.nova.execution_queue.router import cron_router, router
from app.core.nova.execution_queue.schema_ensure import ensure_execution_queue_schema
from app.core.nova.execution_queue.scheduler import recover_missed_slots, run_tick, slot_key_for
from app.db.session import Base, get_db
from app.core.nova.router import require_nova_access


ORG = "AMICOR-DEFAULT"
OTHER = "OTHER-ORG"


def _owner() -> UserContext:
    return UserContext(
        user_id="owner-1",
        email="mahnue04@gmail.com",
        role="admin",
        organization_id=ORG,
        organization_name="AMICOR",
    )


def _nonowner() -> UserContext:
    return UserContext(
        user_id="staff-1",
        email="staff@example.com",
        role="staff",
        organization_id=ORG,
        organization_name="AMICOR",
    )


@pytest.fixture()
def engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TESTING", "true")
    monkeypatch.setenv("AMICOR_EXECUTION_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.delenv("AMICOR_EXECUTION_KILL_SWITCH", raising=False)
    monkeypatch.delenv("AMICOR_EXECUTION_QUEUE_WORKER_ENABLED", raising=False)
    eng = create_engine(f"sqlite:///{tmp_path / 'exec.db'}")
    Base.metadata.create_all(bind=eng)
    report = ensure_execution_queue_schema(eng)
    assert report["ok"] is True
    assert report["backup"]["restorable"] is True
    return eng


@pytest.fixture()
def db(engine):
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def _ok_adapter(product: str):
    def _run(db, organization_id, user, payload):
        return {
            "product": product,
            "outcome": "succeeded",
            "source_count": 2,
            "qualified_count": 1,
            "external_submission": False,
            "fabricated_revenue": False,
        }

    return _run


def _overrides():
    return {name: _ok_adapter(name) for name in (
        "paid_opportunity",
        "work_revenue",
        "moneymaker",
        "growth",
        "operations",
        "creative_studio",
    )}


def test_schema_backup_is_restorable(engine, tmp_path: Path):
    Session = sessionmaker(bind=engine)
    session = Session()
    queue = ExecutionQueue(session)
    queue.enqueue(
        organization_id=ORG,
        product="work_revenue",
        kind="prepare_and_discover",
        idempotency_key="backup-1",
        priority=20,
    )
    path = write_backup(engine, directory=str(tmp_path / "manual"))
    session.query(AmicorExecTask).delete()
    session.commit()
    assert session.query(AmicorExecTask).count() == 0
    restored = restore_backup(engine, path)
    assert restored["amicor_exec_tasks"] == 1
    session.close()


def test_idempotent_enqueue_and_priority(db):
    queue = ExecutionQueue(db)
    first = queue.enqueue(
        organization_id=ORG,
        product="growth",
        kind="read_ops_status",
        idempotency_key="same-key",
        priority=40,
    )
    second = queue.enqueue(
        organization_id=ORG,
        product="growth",
        kind="read_ops_status",
        idempotency_key="same-key",
        priority=40,
    )
    assert first["duplicate"] is False
    assert second["duplicate"] is True
    queue.enqueue(
        organization_id=ORG,
        product="paid_opportunity",
        kind="qualify_paid_opportunity",
        idempotency_key="paid-1",
        priority=10,
    )
    claimed = queue.claim_next(ORG, "worker-a")
    assert claimed is not None
    assert claimed.product == "paid_opportunity"
    assert claimed.priority == 10


def test_duplicate_prevention_across_ticks(db):
    first = run_tick(db, ORG, worker_id="w1", adapter_overrides=_overrides(), recover_missed=False)
    second = run_tick(db, ORG, worker_id="w2", adapter_overrides=_overrides(), recover_missed=False)
    assert first["slot_key"] == second["slot_key"]
    assert all(item["duplicate"] is True for item in second["enqueued"])
    tasks = db.query(AmicorExecTask).filter(AmicorExecTask.organization_id == ORG, AmicorExecTask.slot_key == first["slot_key"]).all()
    assert len(tasks) == 6


def test_concurrency_only_one_lease(engine):
    Session = sessionmaker(bind=engine)
    setup = Session()
    queue = ExecutionQueue(setup)
    queue.enqueue(
        organization_id=ORG,
        product="operations",
        kind="read_ops_status",
        idempotency_key="lease-race",
        priority=50,
    )
    setup.close()
    winners: list[str] = []

    def _claim(worker_id: str) -> None:
        session = Session()
        try:
            claimed = ExecutionQueue(session, ensure_schema=False).claim_next(ORG, worker_id)
            if claimed is not None:
                winners.append(worker_id)
        finally:
            session.close()

    threads = [threading.Thread(target=_claim, args=(f"worker-{i}",)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(winners) == 1


def test_interruption_and_restart_recovery(db):
    queue = ExecutionQueue(db)
    queue.enqueue(
        organization_id=ORG,
        product="moneymaker",
        kind="discover_qualify",
        idempotency_key="interrupt-1",
        priority=30,
    )
    claimed = queue.claim_next(ORG, "worker-crash")
    assert claimed is not None
    claimed.lease_expires_at = iso(datetime.now(timezone.utc) - timedelta(seconds=5))
    db.commit()
    recovered = queue.recover_stale_leases(ORG)
    assert recovered == 1
    db.refresh(claimed)
    assert claimed.status == "retry"
    restarted = ExecutionQueue(db, ensure_schema=False)
    again = restarted.claim_next(ORG, "worker-restart")
    assert again is not None
    assert again.id == claimed.id
    restarted.complete(again, {"ok": True})
    db.refresh(again)
    assert again.status == "succeeded"


def test_bounded_retries_then_dead_letter(db):
    queue = ExecutionQueue(db)
    queue.enqueue(
        organization_id=ORG,
        product="growth",
        kind="read_ops_status",
        idempotency_key="retry-1",
        max_attempts=2,
    )
    first = queue.claim_next(ORG, "w")
    queue.fail(first, "boom", retryable=True)
    db.refresh(first)
    assert first.status == "retry"
    first.next_attempt_at = iso(datetime.now(timezone.utc) - timedelta(seconds=1))
    db.commit()
    second = queue.claim_next(ORG, "w")
    queue.fail(second, "boom-again", retryable=True)
    db.refresh(second)
    assert second.status == "dead_letter"


def test_tenant_isolation(db):
    queue = ExecutionQueue(db)
    queue.enqueue(organization_id=ORG, product="growth", kind="x", idempotency_key="iso-a", priority=40)
    queue.enqueue(organization_id=OTHER, product="growth", kind="x", idempotency_key="iso-b", priority=40)
    claimed = queue.claim_next(ORG, "w")
    assert claimed is not None
    assert claimed.organization_id == ORG
    other = queue.list_tasks(OTHER)
    assert len(other) == 1
    assert other[0]["status"] == "queued"
    snap = build_dashboard_snapshot(db, ORG)
    assert snap["organization_id"] == ORG
    assert all(task["organization_id"] == ORG for task in snap["recent_tasks"])


def test_quota_exhaustion_blocks_claim_until_reset(db):
    queue = ExecutionQueue(db)
    queue.enqueue(
        organization_id=ORG,
        product="work_revenue",
        kind="prepare_and_discover",
        idempotency_key="quota-1",
        provider="sam.gov",
        priority=20,
    )
    queue.record_quota(ORG, "sam.gov", remaining=0, http_status=429, reason="quota_exhausted")
    assert queue.claim_next(ORG, "w") is None
    queue.record_quota(
        ORG,
        "sam.gov",
        remaining=5,
        http_status=200,
        reason="reset",
        reset_at=iso(datetime.now(timezone.utc) - timedelta(seconds=1)),
    )
    # remaining 5 clears exhausted flag
    claimed = queue.claim_next(ORG, "w")
    assert claimed is not None


def test_kill_switch_stops_new_leases(db):
    queue = ExecutionQueue(db)
    queue.set_kill_switch(ORG, True, actor="owner")
    result = run_tick(db, ORG, worker_id="w", adapter_overrides=_overrides(), recover_missed=False)
    assert result["kill_switch"] is True
    assert result["processed"] == []
    snap = build_dashboard_snapshot(db, ORG)
    assert snap["kill_switch"] is True
    assert snap["task_counts"]["queued"] >= 1


def test_missed_slot_recovery(db):
    queue = ExecutionQueue(db, ensure_schema=False)
    now = datetime(2026, 12, 19, 10, 15, tzinfo=timezone.utc)
    recovered = recover_missed_slots(queue, ORG, now=now)
    assert recovered
    later = run_tick(
        db,
        ORG,
        worker_id="recover",
        now=now,
        adapter_overrides=_overrides(),
        recover_missed=True,
        max_tasks=8,
    )
    assert later["missed_slots_recovered"]
    snap = build_dashboard_snapshot(db, ORG)
    assert snap["heartbeat"]["present"] is True
    assert snap["verified_revenue"]["fabricated"] is False
    assert snap["chatgpt_schedules_preserved"] is True


def test_tick_persists_history_and_dashboard(db):
    result = run_tick(db, ORG, worker_id="dash", user=_owner(), adapter_overrides=_overrides(), recover_missed=False)
    assert result["processed"]
    assert result["external_submission"] is False
    snap = result["dashboard"]
    assert snap["connected"] is True
    assert snap["task_counts"]["succeeded"] >= 1
    assert snap["next_run_at"]
    assert "work_revenue" in snap["agent_health"]
    assert snap["verified_revenue"]["verified_actual_revenue_cents"] == 0
    history = ExecutionQueue(db, ensure_schema=False).list_history(ORG)
    assert any(item["event"] == "succeeded" for item in history)


def test_missing_credentials_distinguished_from_zero_results(db):
    def missing(db, organization_id, user, payload):
        return {"product": "work_revenue", "outcome": "missing_credentials", "source_count": 0, "error": "SAM key missing"}

    def zero(db, organization_id, user, payload):
        return {"product": "growth", "outcome": "zero_results", "source_count": 0}

    overrides = _overrides()
    overrides["work_revenue"] = missing
    overrides["growth"] = zero
    result = run_tick(db, ORG, worker_id="cls", adapter_overrides=overrides, recover_missed=False, max_tasks=8)
    outcomes = {item["product"]: item["outcome"] for item in result["processed"]}
    assert outcomes["work_revenue"] == "missing_credentials"
    assert outcomes["growth"] == "zero_results"


def test_owner_and_nonowner_http(engine, monkeypatch: pytest.MonkeyPatch):
    Session = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(router)
    app.include_router(cron_router)

    def _db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[require_nova_access] = lambda: None

    app.dependency_overrides[get_current_user_context] = _owner
    client = TestClient(app)
    ok = client.get("/api/nova/execution-queue/status")
    assert ok.status_code == 200
    body = ok.json()
    assert body["organization_id"] == ORG
    assert body["fabricated_revenue"] is False

    app.dependency_overrides[get_current_user_context] = _nonowner
    denied = client.get("/api/nova/execution-queue/status")
    assert denied.status_code == 403

    app.dependency_overrides[get_current_user_context] = _owner
    crossed = client.get("/api/nova/execution-queue/status", params={"organization_id": OTHER})
    assert crossed.status_code == 403


def test_cron_reuses_existing_secret_and_does_not_provision(engine, monkeypatch: pytest.MonkeyPatch):
    Session = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(cron_router)

    def _db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _db
    client = TestClient(app)
    missing = client.post("/api/nova/execution-queue/cron")
    assert missing.status_code == 503
    monkeypatch.setenv("CRON_SECRET", "existing-secret")
    denied = client.post("/api/nova/execution-queue/cron", headers={"X-Cron-Secret": "wrong"})
    assert denied.status_code == 401
    ok = client.post("/api/nova/execution-queue/cron", headers={"X-Cron-Secret": "existing-secret"})
    assert ok.status_code == 200
    payload = ok.json()
    assert payload["unattended"] is True
    assert payload["new_cron_provisioned"] is False
    assert payload["chatgpt_schedules_preserved"] is True


def test_real_adapters_do_not_submit_or_invent_revenue(db):
    result = run_tick(db, ORG, worker_id="real", user=_owner(), recover_missed=False, max_tasks=8)
    for item in result["processed"]:
        payload = item.get("result") or {}
        assert payload.get("external_submission") is False
        assert payload.get("automatic_outreach") is False
        assert payload.get("stripe_live_authorized") is False
        assert payload.get("fabricated_revenue") is False
        if item["product"] == "creative_studio":
            assert payload.get("pipeline_mutated") is False
            assert payload.get("paid_render_started") is False
    snap = build_dashboard_snapshot(db, ORG)
    assert snap["verified_revenue"]["live_settled_invented"] is False
    dumped = dump_tables(db.get_bind())
    assert dumped["tables"]["amicor_exec_tasks"]
