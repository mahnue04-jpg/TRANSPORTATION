"""Commercial Batch 3 autonomous operations.

Durable windows, leases, recovery, and emergency stop. Paid fulfillment still
requires stored inputs and a verified payment. Outreach stays off.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.db_models import (
    NovaCommercialDelivery,
    NovaCommercialOpsControl,
    NovaCommercialOpsJob,
)
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import NovaMoneyMakerOrder, NovaMoneyMakerPayment
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema

LEASE_SECONDS = 120
MAX_ATTEMPTS = 3


class CommercialOpsError(Exception):
    def __init__(self, message: str, *, code: str, http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    return (value or _now()).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _control(db: Session, organization_id: str) -> NovaCommercialOpsControl:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    row = (
        db.query(NovaCommercialOpsControl)
        .filter(NovaCommercialOpsControl.organization_id == organization_id)
        .one_or_none()
    )
    now = _iso()
    if row is None:
        row = NovaCommercialOpsControl(
            id=_id("coc"),
            organization_id=organization_id,
            emergency_stop=False,
            heartbeat_at=now,
            updated_at=now,
        )
        db.add(row)
        db.commit()
    return row


def set_emergency_stop(db: Session, organization_id: str, *, stopped: bool) -> dict[str, Any]:
    row = _control(db, organization_id)
    row.emergency_stop = bool(stopped)
    row.heartbeat_at = _iso()
    row.updated_at = row.heartbeat_at
    db.commit()
    return {
        "organization_id": organization_id,
        "emergency_stop": bool(row.emergency_stop),
        "heartbeat_at": row.heartbeat_at,
        "automatic_outreach": False,
    }


def _recover_stale(db: Session, organization_id: str) -> int:
    recovered = 0
    now = _now()
    rows = (
        db.query(NovaCommercialOpsJob)
        .filter(
            NovaCommercialOpsJob.organization_id == organization_id,
            NovaCommercialOpsJob.status == "running",
        )
        .all()
    )
    for row in rows:
        expires = None
        try:
            expires = datetime.fromisoformat(row.lease_expires_at) if row.lease_expires_at else None
        except ValueError:
            expires = None
        if expires is None or expires <= now:
            row.status = "failed" if int(row.attempts or 0) >= MAX_ATTEMPTS else "queued"
            row.lease_owner = ""
            row.lease_expires_at = ""
            row.updated_at = _iso()
            recovered += 1
    if recovered:
        db.commit()
    return recovered


def run_ops_window(
    db: Session,
    organization_id: str,
    *,
    window_key: str | None = None,
    lease_owner: str | None = None,
    fail_for_tests: bool = False,
) -> dict[str, Any]:
    ensure_nova_moneymaker_schema(db.get_bind())
    control = _control(db, organization_id)
    control.heartbeat_at = _iso()
    control.updated_at = control.heartbeat_at
    db.commit()
    if control.emergency_stop:
        raise CommercialOpsError("Commercial operations emergency stop is active.", code="emergency_stop", http_status=409)
    recovered = _recover_stale(db, organization_id)
    key = window_key or f"cow_{int(_now().timestamp()) // 300}"
    owner = lease_owner or f"cworker_{uuid.uuid4().hex[:8]}"
    existing = (
        db.query(NovaCommercialOpsJob)
        .filter(
            NovaCommercialOpsJob.organization_id == organization_id,
            NovaCommercialOpsJob.window_key == key,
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
        try:
            expires = datetime.fromisoformat(existing.lease_expires_at) if existing.lease_expires_at else None
        except ValueError:
            expires = None
        if expires and expires > now and existing.lease_owner != owner:
            return {
                "duplicate": True,
                "window_key": key,
                "status": "running",
                "lease_owner": existing.lease_owner,
            }
    if existing is None:
        existing = NovaCommercialOpsJob(
            id=_id("coj"),
            organization_id=organization_id,
            window_key=key,
            status="queued",
            lease_owner="",
            lease_expires_at="",
            attempts=0,
            result_json="{}",
            created_at=_iso(),
            updated_at=_iso(),
        )
        db.add(existing)
        db.commit()
    if int(existing.attempts or 0) >= MAX_ATTEMPTS and existing.status == "failed":
        raise CommercialOpsError("Commercial operations retry limit reached.", code="retry_exhausted", http_status=409)
    existing.status = "running"
    existing.lease_owner = owner
    existing.lease_expires_at = _iso(now + timedelta(seconds=LEASE_SECONDS))
    existing.attempts = int(existing.attempts or 0) + 1
    existing.updated_at = _iso()
    db.commit()
    if fail_for_tests:
        existing.status = "queued"
        existing.lease_owner = ""
        existing.lease_expires_at = ""
        existing.updated_at = _iso()
        db.commit()
        return {
            "window_key": key,
            "status": "queued",
            "recovered_pending": True,
            "attempts": existing.attempts,
            "duplicate": False,
        }
    paid_orders = (
        db.query(NovaMoneyMakerOrder)
        .filter(
            NovaMoneyMakerOrder.organization_id == organization_id,
            NovaMoneyMakerOrder.payment_status == "paid",
        )
        .all()
    )
    verified_ids = {
        row.order_id
        for row in db.query(NovaMoneyMakerPayment)
        .filter(
            NovaMoneyMakerPayment.organization_id == organization_id,
            NovaMoneyMakerPayment.status == "verified",
        )
        .all()
    }
    deliveries = {
        row.order_id: row
        for row in db.query(NovaCommercialDelivery)
        .filter(NovaCommercialDelivery.organization_id == organization_id)
        .all()
    }
    awaiting_inputs = []
    recovery_required = []
    delivered = []
    unpaid_or_unverified = []
    for order in paid_orders:
        if order.id not in verified_ids:
            unpaid_or_unverified.append(order.id)
            continue
        delivery = deliveries.get(order.id)
        if delivery is None:
            awaiting_inputs.append(order.id)
        elif delivery.status == "recovery_required":
            recovery_required.append(order.id)
        elif delivery.status == "delivered":
            delivered.append(order.id)
    result = {
        "window_key": key,
        "status": "succeeded",
        "duplicate": False,
        "recovered_stale_jobs": recovered,
        "paid_verified_awaiting_inputs": awaiting_inputs,
        "recovery_required": recovery_required,
        "delivered": delivered,
        "paid_without_verified_payment": unpaid_or_unverified,
        "automatic_fulfillment_without_inputs": False,
        "automatic_outreach": False,
        "live_charge": False,
        "heartbeat_at": control.heartbeat_at,
        "attempts": existing.attempts,
    }
    existing.status = "succeeded"
    existing.result_json = json.dumps(result)
    existing.lease_owner = ""
    existing.lease_expires_at = ""
    existing.updated_at = _iso()
    db.commit()
    return result
