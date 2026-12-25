"""Durable centralized task queue: priority, leases, idempotency, retries."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.nova.execution_queue.flags import LEASE_SECONDS, MAX_ATTEMPTS, env_kill_switch
from app.core.nova.execution_queue.models import (
    AmicorExecControl,
    AmicorExecHistory,
    AmicorExecQuota,
    AmicorExecTask,
)
from app.core.nova.execution_queue.schema_ensure import ensure_execution_queue_schema

OPEN_STATUSES = frozenset({"queued", "retry"})
TERMINAL_STATUSES = frozenset({"succeeded", "failed", "cancelled", "dead_letter"})


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None = None) -> str:
    stamp = value or utcnow()
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).isoformat()


def parse_iso(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        stamp = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        return stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def backoff_seconds(attempts: int) -> int:
    return min(30 * (2 ** max(attempts - 1, 0)), 900)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class ExecutionQueue:
    def __init__(self, db: Session, *, ensure_schema: bool = True) -> None:
        self.db = db
        if ensure_schema:
            ensure_execution_queue_schema(db.get_bind())

    def _history(self, organization_id: str, event: str, *, task_id: str = "", detail: dict[str, Any] | None = None) -> None:
        self.db.add(
            AmicorExecHistory(
                id=new_id("exh"),
                organization_id=organization_id,
                task_id=task_id,
                event=event,
                detail_json=json.dumps(detail or {}, separators=(",", ":"), default=str),
                created_at=iso(),
            )
        )

    def control(self, organization_id: str) -> AmicorExecControl:
        row = self.db.get(AmicorExecControl, organization_id)
        if row is None:
            row = AmicorExecControl(
                organization_id=organization_id,
                kill_switch=False,
                heartbeat_at=None,
                heartbeat_owner=None,
                last_slot_key=None,
                next_run_at=None,
                last_status="idle",
                updated_at=iso(),
            )
            self.db.add(row)
            self.db.commit()
        return row

    def kill_switch_active(self, organization_id: str) -> bool:
        if env_kill_switch():
            return True
        return bool(self.control(organization_id).kill_switch)

    def set_kill_switch(self, organization_id: str, enabled: bool, *, actor: str = "owner") -> dict[str, Any]:
        row = self.control(organization_id)
        row.kill_switch = bool(enabled)
        row.last_status = "killed" if enabled else "idle"
        row.updated_at = iso()
        self._history(organization_id, "kill_switch", detail={"enabled": bool(enabled), "actor": actor})
        self.db.commit()
        return {"organization_id": organization_id, "kill_switch": bool(row.kill_switch), "env_kill_switch": env_kill_switch()}

    def heartbeat(self, organization_id: str, owner: str, *, slot_key: str | None = None, next_run_at: str | None = None, status: str = "alive") -> None:
        row = self.control(organization_id)
        row.heartbeat_at = iso()
        row.heartbeat_owner = owner
        if slot_key:
            row.last_slot_key = slot_key
        if next_run_at:
            row.next_run_at = next_run_at
        row.last_status = status
        row.updated_at = iso()
        self.db.commit()

    def enqueue(
        self,
        *,
        organization_id: str,
        product: str,
        kind: str,
        idempotency_key: str,
        priority: int = 50,
        slot_key: str = "",
        provider: str = "",
        payload: dict[str, Any] | None = None,
        max_attempts: int = MAX_ATTEMPTS,
    ) -> dict[str, Any]:
        existing = (
            self.db.query(AmicorExecTask)
            .filter(
                AmicorExecTask.organization_id == organization_id,
                AmicorExecTask.idempotency_key == idempotency_key,
            )
            .one_or_none()
        )
        if existing is not None:
            return {"duplicate": True, "task": task_out(existing)}
        now = iso()
        row = AmicorExecTask(
            id=new_id("ext"),
            organization_id=organization_id,
            product=product,
            kind=kind,
            priority=int(priority),
            status="queued",
            idempotency_key=idempotency_key,
            slot_key=slot_key,
            provider=provider,
            payload_json=json.dumps(payload or {}, separators=(",", ":"), default=str),
            result_json="{}",
            attempts=0,
            max_attempts=max_attempts,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
        try:
            with self.db.begin_nested():
                self.db.add(row)
                self.db.flush()
        except IntegrityError:
            existing = (
                self.db.query(AmicorExecTask)
                .filter(
                    AmicorExecTask.organization_id == organization_id,
                    AmicorExecTask.idempotency_key == idempotency_key,
                )
                .one()
            )
            return {"duplicate": True, "task": task_out(existing)}
        self._history(organization_id, "enqueued", task_id=row.id, detail={"product": product, "kind": kind, "priority": priority})
        self.db.commit()
        return {"duplicate": False, "task": task_out(row)}

    def recover_stale_leases(self, organization_id: str) -> int:
        now = utcnow()
        recovered = 0
        rows = (
            self.db.query(AmicorExecTask)
            .filter(
                AmicorExecTask.organization_id == organization_id,
                AmicorExecTask.status == "running",
            )
            .all()
        )
        for row in rows:
            expires = parse_iso(row.lease_expires_at)
            if expires is None or expires <= now:
                if int(row.attempts or 0) >= int(row.max_attempts or MAX_ATTEMPTS):
                    row.status = "dead_letter"
                    row.outcome = "interrupted_max_attempts"
                    row.last_error = "lease_expired_max_attempts"
                    row.finished_at = iso(now)
                else:
                    row.status = "retry"
                    row.outcome = "interrupted"
                    row.last_error = "lease_expired_requeued"
                    row.next_attempt_at = iso(now)
                row.lease_owner = None
                row.lease_expires_at = None
                row.updated_at = iso(now)
                self._history(
                    organization_id,
                    "lease_recovered",
                    task_id=row.id,
                    detail={"status": row.status, "attempts": row.attempts},
                )
                recovered += 1
        if recovered:
            self.db.commit()
        return recovered

    def _quota_blocked(self, organization_id: str, provider: str) -> bool:
        if not provider:
            return False
        row = (
            self.db.query(AmicorExecQuota)
            .filter(
                AmicorExecQuota.organization_id == organization_id,
                AmicorExecQuota.provider == provider,
            )
            .one_or_none()
        )
        if row is None or not row.exhausted:
            return False
        reset = parse_iso(row.reset_at)
        if reset is not None and reset <= utcnow():
            row.exhausted = False
            row.remaining = max(int(row.remaining or 0), 1)
            row.updated_at = iso()
            self.db.commit()
            return False
        return True

    def record_quota(
        self,
        organization_id: str,
        provider: str,
        *,
        remaining: int | None = None,
        http_status: int | None = None,
        reason: str = "",
        reset_at: str | None = None,
    ) -> dict[str, Any]:
        row = (
            self.db.query(AmicorExecQuota)
            .filter(
                AmicorExecQuota.organization_id == organization_id,
                AmicorExecQuota.provider == provider,
            )
            .one_or_none()
        )
        now = iso()
        exhausted = bool(http_status == 429 or (remaining is not None and remaining <= 0))
        if row is None:
            row = AmicorExecQuota(
                id=new_id("exq"),
                organization_id=organization_id,
                provider=provider,
                remaining=0 if remaining is None else int(remaining),
                exhausted=exhausted,
                reset_at=reset_at,
                last_http_status=http_status,
                last_reason=reason or ("quota_exhausted" if exhausted else ""),
                updated_at=now,
            )
            self.db.add(row)
        else:
            if remaining is not None:
                row.remaining = int(remaining)
            row.exhausted = exhausted
            row.reset_at = reset_at or row.reset_at
            row.last_http_status = http_status
            row.last_reason = reason or row.last_reason
            row.updated_at = now
        self._history(
            organization_id,
            "quota",
            detail={"provider": provider, "exhausted": exhausted, "http_status": http_status, "reason": reason},
        )
        self.db.commit()
        return quota_out(row)

    def claim_next(self, organization_id: str, worker_id: str) -> AmicorExecTask | None:
        if self.kill_switch_active(organization_id):
            return None
        now = utcnow()
        candidates = (
            self.db.query(AmicorExecTask)
            .filter(
                AmicorExecTask.organization_id == organization_id,
                AmicorExecTask.status.in_(tuple(OPEN_STATUSES)),
            )
            .order_by(AmicorExecTask.priority.asc(), AmicorExecTask.created_at.asc())
            .all()
        )
        for row in candidates:
            due = parse_iso(row.next_attempt_at)
            if due is not None and due > now:
                continue
            if self._quota_blocked(organization_id, row.provider):
                continue
            expires = parse_iso(row.lease_expires_at)
            if row.lease_owner and expires is not None and expires > now and row.lease_owner != worker_id:
                continue
            expected_status = row.status
            updated = (
                self.db.query(AmicorExecTask)
                .filter(
                    AmicorExecTask.id == row.id,
                    AmicorExecTask.organization_id == organization_id,
                    AmicorExecTask.status == expected_status,
                )
                .update(
                    {
                        "status": "running",
                        "attempts": int(row.attempts or 0) + 1,
                        "lease_owner": worker_id,
                        "lease_expires_at": iso(now + timedelta(seconds=LEASE_SECONDS)),
                        "started_at": iso(now),
                        "updated_at": iso(now),
                    },
                    synchronize_session=False,
                )
            )
            if not updated:
                self.db.rollback()
                continue
            self._history(organization_id, "leased", task_id=row.id, detail={"worker_id": worker_id, "attempts": int(row.attempts or 0) + 1})
            self.db.commit()
            claimed = self.db.get(AmicorExecTask, row.id)
            if claimed is None or claimed.lease_owner != worker_id or claimed.status != "running":
                continue
            return claimed
        return None

    def complete(self, task: AmicorExecTask, result: dict[str, Any], *, outcome: str = "succeeded") -> dict[str, Any]:
        now = iso()
        task.status = "succeeded"
        task.outcome = outcome
        task.result_json = json.dumps(result, separators=(",", ":"), default=str)
        task.last_error = None
        task.lease_owner = None
        task.lease_expires_at = None
        task.finished_at = now
        task.updated_at = now
        self._history(task.organization_id, "succeeded", task_id=task.id, detail={"outcome": outcome})
        self.db.commit()
        return task_out(task)

    def fail(self, task: AmicorExecTask, error: str, *, outcome: str = "failed", retryable: bool = True) -> dict[str, Any]:
        now_dt = utcnow()
        attempts = int(task.attempts or 0)
        max_attempts = int(task.max_attempts or MAX_ATTEMPTS)
        if retryable and attempts < max_attempts:
            task.status = "retry"
            task.next_attempt_at = iso(now_dt + timedelta(seconds=backoff_seconds(attempts)))
            task.finished_at = None
        else:
            task.status = "dead_letter" if attempts >= max_attempts else "failed"
            task.finished_at = iso(now_dt)
        task.outcome = outcome
        task.last_error = str(error)[:400]
        task.lease_owner = None
        task.lease_expires_at = None
        task.updated_at = iso(now_dt)
        self._history(
            task.organization_id,
            "failed",
            task_id=task.id,
            detail={"status": task.status, "outcome": outcome, "error": task.last_error, "attempts": attempts},
        )
        self.db.commit()
        return task_out(task)

    def list_tasks(self, organization_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = (
            self.db.query(AmicorExecTask)
            .filter(AmicorExecTask.organization_id == organization_id)
            .order_by(AmicorExecTask.created_at.desc())
            .limit(max(1, min(limit, 200)))
            .all()
        )
        return [task_out(row) for row in rows]

    def list_history(self, organization_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = (
            self.db.query(AmicorExecHistory)
            .filter(AmicorExecHistory.organization_id == organization_id)
            .order_by(AmicorExecHistory.created_at.desc())
            .limit(max(1, min(limit, 200)))
            .all()
        )
        return [
            {
                "id": row.id,
                "task_id": row.task_id,
                "event": row.event,
                "detail": json.loads(row.detail_json or "{}"),
                "created_at": row.created_at,
            }
            for row in rows
        ]


def task_out(row: AmicorExecTask) -> dict[str, Any]:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "product": row.product,
        "kind": row.kind,
        "priority": row.priority,
        "status": row.status,
        "idempotency_key": row.idempotency_key,
        "slot_key": row.slot_key,
        "provider": row.provider,
        "attempts": row.attempts,
        "max_attempts": row.max_attempts,
        "next_attempt_at": row.next_attempt_at,
        "lease_owner": row.lease_owner,
        "lease_expires_at": row.lease_expires_at,
        "last_error": row.last_error,
        "outcome": row.outcome,
        "result": json.loads(row.result_json or "{}"),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
    }


def quota_out(row: AmicorExecQuota) -> dict[str, Any]:
    return {
        "provider": row.provider,
        "remaining": row.remaining,
        "exhausted": bool(row.exhausted),
        "reset_at": row.reset_at,
        "last_http_status": row.last_http_status,
        "last_reason": row.last_reason,
        "updated_at": row.updated_at,
    }
