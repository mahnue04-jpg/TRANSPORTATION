"""Persistent MoneyMaker scheduler with lease, recovery, and duplicate protection."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.moneymaker.db_models import NovaMoneyMakerJob, NovaMoneyMakerSchedule
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.core.nova.moneymaker.service import MoneyMakerService

LEASE_SECONDS = 120
MAX_ATTEMPTS = 3
DEFAULT_INTERVAL = 300
WORKER_FLAG = "MONEYMAKER_WORKER_ENABLED"

_WORKER_LOCK = threading.Lock()
_WORKER_STARTED = False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    return (value or _now()).isoformat()


def _parse(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def window_key_for(moment: datetime | None = None, *, interval_seconds: int = DEFAULT_INTERVAL) -> str:
    current = moment or _now()
    epoch = int(current.timestamp())
    bucket = epoch - (epoch % max(60, int(interval_seconds)))
    return f"mmw_{bucket}"


def ensure_schedule(db: Session, organization_id: str, *, interval_seconds: int = DEFAULT_INTERVAL) -> NovaMoneyMakerSchedule:
    ensure_nova_moneymaker_schema(db.get_bind())
    row = (
        db.query(NovaMoneyMakerSchedule)
        .filter(NovaMoneyMakerSchedule.organization_id == organization_id)
        .one_or_none()
    )
    now = _iso()
    if row is None:
        row = NovaMoneyMakerSchedule(
            id=f"mms_{uuid.uuid4().hex[:12]}",
            organization_id=organization_id,
            enabled=True,
            interval_seconds=interval_seconds,
            next_run_at=now,
            last_run_at=None,
            last_status="idle",
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        db.commit()
    return row


def recover_all_stale_jobs(db: Session) -> int:
    recovered = 0
    org_ids = {
        str(org_id)
        for (org_id,) in db.query(NovaMoneyMakerJob.organization_id).distinct().all()
        if org_id
    }
    for org_id in org_ids:
        recovered += recover_stale_jobs(db, org_id)
    return recovered


def recover_stale_jobs(db: Session, organization_id: str) -> int:
    now = _now()
    recovered = 0
    rows = (
        db.query(NovaMoneyMakerJob)
        .filter(
            NovaMoneyMakerJob.organization_id == organization_id,
            NovaMoneyMakerJob.status == "running",
        )
        .all()
    )
    for row in rows:
        expires = _parse(row.lease_expires_at)
        if expires is None or expires <= now:
            if row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
                row.last_error = "lease_expired_max_attempts"
            else:
                row.status = "queued"
                row.last_error = "lease_expired_requeued"
            row.lease_owner = None
            row.lease_expires_at = None
            row.updated_at = _iso()
            recovered += 1
    if recovered:
        db.commit()
    return recovered


def run_window(
    db: Session,
    organization_id: str,
    *,
    window_key: str | None = None,
    lease_owner: str | None = None,
    fail_for_tests: bool = False,
) -> dict[str, Any]:
    schedule = ensure_schedule(db, organization_id)
    recover_stale_jobs(db, organization_id)
    key = window_key or window_key_for(interval_seconds=schedule.interval_seconds)
    owner = lease_owner or f"worker_{uuid.uuid4().hex[:8]}"
    existing = (
        db.query(NovaMoneyMakerJob)
        .filter(
            NovaMoneyMakerJob.organization_id == organization_id,
            NovaMoneyMakerJob.window_key == key,
        )
        .one_or_none()
    )
    now = _now()
    if existing and existing.status == "succeeded":
        result = json.loads(existing.result_json or "{}")
        result["duplicate"] = True
        result["window_key"] = key
        return result
    if existing and existing.status == "running":
        expires = _parse(existing.lease_expires_at)
        if expires and expires > now and existing.lease_owner != owner:
            return {
                "duplicate": True,
                "window_key": key,
                "status": "running",
                "lease_owner": existing.lease_owner,
            }
    if existing is None:
        existing = NovaMoneyMakerJob(
            id=f"mmj_{uuid.uuid4().hex[:12]}",
            organization_id=organization_id,
            window_key=key,
            status="queued",
            attempts=0,
            lease_owner=None,
            lease_expires_at=None,
            last_error=None,
            result_json="{}",
            created_at=_iso(now),
            updated_at=_iso(now),
        )
        db.add(existing)
        db.commit()
    if existing.attempts >= MAX_ATTEMPTS and existing.status == "failed":
        return {
            "duplicate": False,
            "window_key": key,
            "status": "failed",
            "attempts": existing.attempts,
            "last_error": existing.last_error,
        }
    existing.status = "running"
    existing.attempts = int(existing.attempts or 0) + 1
    existing.lease_owner = owner
    existing.lease_expires_at = _iso(now + timedelta(seconds=LEASE_SECONDS))
    existing.updated_at = _iso(now)
    db.commit()
    try:
        if fail_for_tests:
            raise RuntimeError("forced_scheduler_failure")
        from app.core.nova.moneymaker.reporting import _load as reload_ops_reports

        reload_ops_reports()
        service = MoneyMakerService(db)
        discovered = service.discover(organization_id)
        qualified = service.qualify(organization_id)
        published = service.publish_enterprise_report(organization_id)
        result = {
            "duplicate": False,
            "window_key": key,
            "status": "succeeded",
            "discovered_count": discovered.get("stored_count"),
            "qualified_count": qualified.get("qualified_count"),
            "held_count": qualified.get("held_count"),
            "automatic_outreach": False,
            "customer_charged_live": False,
            "enterprise_linked": bool(published.get("enterprise", {}).get("operations_linked")),
            "bidirectional": bool(published.get("bidirectional")),
            "attempts": existing.attempts,
        }
        existing.status = "succeeded"
        existing.result_json = json.dumps(result, separators=(",", ":"))
        existing.last_error = None
        existing.lease_owner = None
        existing.lease_expires_at = None
        existing.updated_at = _iso()
        schedule.last_run_at = existing.updated_at
        schedule.next_run_at = _iso(_now() + timedelta(seconds=schedule.interval_seconds))
        schedule.last_status = "succeeded"
        schedule.updated_at = existing.updated_at
        db.commit()
        return result
    except Exception as exc:
        existing.status = "failed" if existing.attempts >= MAX_ATTEMPTS else "queued"
        existing.last_error = f"{type(exc).__name__}: {exc}"[:400]
        existing.lease_owner = None
        existing.lease_expires_at = None
        existing.updated_at = _iso()
        schedule.last_status = existing.status
        schedule.updated_at = existing.updated_at
        db.commit()
        return {
            "duplicate": False,
            "window_key": key,
            "status": existing.status,
            "attempts": existing.attempts,
            "last_error": existing.last_error,
            "recovered_pending": existing.status == "queued",
        }


def worker_enabled() -> bool:
    return str(os.getenv(WORKER_FLAG) or "").strip().lower() in {"1", "true", "yes", "on"}


def start_worker_if_enabled(organization_id: str = "AMICOR-DEFAULT") -> bool:
    """Start a daemon loop only when the owner enables MONEYMAKER_WORKER_ENABLED."""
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
                run_window(db, organization_id)
            except Exception:
                pass
            finally:
                db.close()
            time.sleep(DEFAULT_INTERVAL)

    thread = threading.Thread(target=_loop, name="moneymaker-worker", daemon=True)
    thread.start()
    return True
