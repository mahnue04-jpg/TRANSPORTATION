"""Two-hour UTC slot scheduler with missed-slot recovery and heartbeat."""

from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import UserContext
from app.core.nova.execution_queue.adapters import PRODUCT_KIND, PRODUCT_PRIORITY, PRODUCT_PROVIDER, run_adapter
from app.core.nova.execution_queue.flags import (
    CATCH_UP_BOUND,
    DEFAULT_ORG,
    HEARTBEAT_STALE_SECONDS,
    MAX_TASKS_PER_TICK,
    SLOT_HOURS,
    worker_enabled,
)
from app.core.nova.execution_queue.models import AmicorExecSlot, AmicorExecTask
from app.core.nova.execution_queue.queue import ExecutionQueue, iso, new_id, parse_iso, utcnow
from app.core.nova.execution_queue.schema_ensure import ensure_execution_queue_schema

_WORKER_LOCK = threading.Lock()
_WORKER_STARTED = False

PRODUCTS = (
    "paid_opportunity",
    "work_revenue",
    "moneymaker",
    "growth",
    "operations",
    "creative_studio",
)


def slot_key_for(moment: datetime | None = None) -> str:
    current = moment or utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    current = current.astimezone(timezone.utc)
    hour = current.hour - (current.hour % SLOT_HOURS)
    return current.strftime("%Y-%m-%dT") + f"{hour:02d}Z"


def next_slot_at(moment: datetime | None = None) -> datetime:
    current = moment or utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    current = current.astimezone(timezone.utc)
    hour = current.hour - (current.hour % SLOT_HOURS)
    start = current.replace(hour=hour, minute=0, second=0, microsecond=0)
    return start + timedelta(hours=SLOT_HOURS)


def previous_slot_keys(moment: datetime | None = None, *, bound: int = CATCH_UP_BOUND) -> list[str]:
    current = moment or utcnow()
    keys: list[str] = []
    cursor = current
    for _ in range(max(0, bound)):
        cursor = cursor - timedelta(hours=SLOT_HOURS)
        keys.append(slot_key_for(cursor))
    return keys


def _ensure_slot(db: Session, organization_id: str, slot_key: str, *, recovered: bool = False) -> AmicorExecSlot:
    row = (
        db.query(AmicorExecSlot)
        .filter(AmicorExecSlot.organization_id == organization_id, AmicorExecSlot.slot_key == slot_key)
        .one_or_none()
    )
    if row is not None:
        return row
    row = AmicorExecSlot(
        id=new_id("exs"),
        organization_id=organization_id,
        slot_key=slot_key,
        status="open",
        recovered=recovered,
        created_at=iso(),
        completed_at=None,
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        row = (
            db.query(AmicorExecSlot)
            .filter(AmicorExecSlot.organization_id == organization_id, AmicorExecSlot.slot_key == slot_key)
            .one()
        )
    db.commit()
    return row


def enqueue_slot_tasks(
    queue: ExecutionQueue,
    organization_id: str,
    slot_key: str,
    *,
    recovered: bool = False,
) -> list[dict[str, Any]]:
    created: list[dict[str, Any]] = []
    suffix = "recover" if recovered else "run"
    for product in PRODUCTS:
        result = queue.enqueue(
            organization_id=organization_id,
            product=product,
            kind=PRODUCT_KIND[product],
            idempotency_key=f"{slot_key}:{product}:{suffix}",
            priority=PRODUCT_PRIORITY[product],
            slot_key=slot_key,
            provider=PRODUCT_PROVIDER[product],
            payload={"slot_key": slot_key, "recovered": recovered, "window_key": slot_key},
        )
        created.append(result)
    return created


def recover_missed_slots(queue: ExecutionQueue, organization_id: str, *, now: datetime | None = None) -> list[str]:
    recovered: list[str] = []
    current = slot_key_for(now)
    for slot_key in previous_slot_keys(now):
        if slot_key == current:
            continue
        row = (
            queue.db.query(AmicorExecSlot)
            .filter(AmicorExecSlot.organization_id == organization_id, AmicorExecSlot.slot_key == slot_key)
            .one_or_none()
        )
        if row is not None and row.status == "completed":
            continue
        _ensure_slot(queue.db, organization_id, slot_key, recovered=True)
        enqueue_slot_tasks(queue, organization_id, slot_key, recovered=True)
        recovered.append(slot_key)
        queue._history(organization_id, "missed_slot_recovered", detail={"slot_key": slot_key})
        queue.db.commit()
    return recovered


def _slot_complete(db: Session, organization_id: str, slot_key: str) -> bool:
    rows = (
        db.query(AmicorExecTask)
        .filter(AmicorExecTask.organization_id == organization_id, AmicorExecTask.slot_key == slot_key)
        .all()
    )
    if not rows:
        return False
    return all(row.status in {"succeeded", "failed", "dead_letter", "cancelled"} for row in rows)


def run_tick(
    db: Session,
    organization_id: str,
    *,
    worker_id: str | None = None,
    user: UserContext | None = None,
    now: datetime | None = None,
    max_tasks: int = MAX_TASKS_PER_TICK,
    adapter_overrides: dict[str, Any] | None = None,
    recover_missed: bool = True,
) -> dict[str, Any]:
    ensure_execution_queue_schema(db.get_bind())
    queue = ExecutionQueue(db, ensure_schema=False)
    owner = worker_id or f"tick_{uuid.uuid4().hex[:8]}"
    moment = now or utcnow()
    recovered_leases = queue.recover_stale_leases(organization_id)
    missed = recover_missed_slots(queue, organization_id, now=moment) if recover_missed else []
    current_slot = slot_key_for(moment)
    _ensure_slot(db, organization_id, current_slot, recovered=False)
    enqueued = enqueue_slot_tasks(queue, organization_id, current_slot, recovered=False)
    processed: list[dict[str, Any]] = []
    killed = queue.kill_switch_active(organization_id)
    if not killed:
        for _ in range(max(1, min(int(max_tasks), MAX_TASKS_PER_TICK))):
            task = queue.claim_next(organization_id, owner)
            if task is None:
                break
            payload = json.loads(task.payload_json or "{}")
            try:
                result = run_adapter(
                    task.product,
                    db,
                    organization_id,
                    user,
                    payload,
                    overrides=adapter_overrides,
                )
                outcome = str(result.get("outcome") or "succeeded")
                if outcome == "quota_exhausted":
                    queue.record_quota(
                        organization_id,
                        task.provider or task.product,
                        remaining=0,
                        http_status=429,
                        reason="quota_exhausted",
                    )
                    queue.fail(task, "quota_exhausted", outcome=outcome, retryable=True)
                elif outcome in {"failed", "source_outage", "missing_credentials"}:
                    retryable = outcome != "missing_credentials"
                    queue.fail(task, str(result.get("error") or outcome), outcome=outcome, retryable=retryable)
                else:
                    queue.complete(task, result, outcome=outcome)
                processed.append({"task_id": task.id, "product": task.product, "outcome": outcome, "result": result})
            except Exception as exc:
                queue.fail(task, f"{type(exc).__name__}: {exc}", outcome="failed", retryable=True)
                processed.append(
                    {
                        "task_id": task.id,
                        "product": task.product,
                        "outcome": "failed",
                        "error": f"{type(exc).__name__}: {exc}"[:400],
                    }
                )
    slot_row = (
        db.query(AmicorExecSlot)
        .filter(AmicorExecSlot.organization_id == organization_id, AmicorExecSlot.slot_key == current_slot)
        .one()
    )
    if _slot_complete(db, organization_id, current_slot):
        slot_row.status = "completed"
        slot_row.completed_at = iso()
        db.commit()
    nxt = next_slot_at(moment)
    status = "killed" if killed else "ticked"
    queue.heartbeat(organization_id, owner, slot_key=current_slot, next_run_at=iso(nxt), status=status)
    from app.core.nova.execution_queue.dashboard import build_dashboard_snapshot

    snapshot = build_dashboard_snapshot(db, organization_id)
    return {
        "organization_id": organization_id,
        "worker_id": owner,
        "slot_key": current_slot,
        "next_run_at": iso(nxt),
        "kill_switch": killed,
        "recovered_leases": recovered_leases,
        "missed_slots_recovered": missed,
        "enqueued": enqueued,
        "processed": processed,
        "external_submission": False,
        "automatic_outreach": False,
        "stripe_live_authorized": False,
        "fabricated_revenue": False,
        "chatgpt_schedules_preserved": True,
        "dashboard": snapshot,
    }


def start_worker_if_enabled(organization_id: str = DEFAULT_ORG) -> bool:
    """Start a daemon loop only when the owner enables the worker flag."""
    global _WORKER_STARTED
    if not worker_enabled():
        return False
    with _WORKER_LOCK:
        if _WORKER_STARTED:
            return True
        _WORKER_STARTED = True

    def _loop() -> None:
        from app.db.session import SessionLocal

        while True:
            db = SessionLocal()
            try:
                run_tick(db, organization_id)
            except Exception:
                pass
            finally:
                db.close()
            time.sleep(max(60, SLOT_HOURS * 60 * 60 // 4))

    thread = threading.Thread(target=_loop, name="amicor-execution-queue", daemon=True)
    thread.start()
    return True


def heartbeat_health(heartbeat_at: str | None, *, now: datetime | None = None) -> dict[str, Any]:
    stamp = parse_iso(heartbeat_at)
    current = now or utcnow()
    if stamp is None:
        return {"present": False, "stale": True, "age_seconds": None, "status": "missing"}
    age = max(0, int((current - stamp).total_seconds()))
    stale = age > HEARTBEAT_STALE_SECONDS
    return {
        "present": True,
        "stale": stale,
        "age_seconds": age,
        "status": "stale" if stale else "alive",
        "heartbeat_at": heartbeat_at,
    }
