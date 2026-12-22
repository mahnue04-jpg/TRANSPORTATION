"""Separate ACTUAL, TEST, and SIMULATED commercial revenue.

Actual revenue is recorded only for verified LIVE settlements. TEST and
simulated payments stay in their own lanes and never increase actual totals.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.db_models import NovaCommercialRevenueEntry
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import NovaMoneyMakerPayment
from app.core.nova.moneymaker.payments import classify_payment_lane, live_charges_enabled
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id() -> str:
    return f"crev_{uuid.uuid4().hex[:12]}"


def sync_moneymaker_payments(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    ensure_nova_moneymaker_schema(db.get_bind())
    payments = (
        db.query(NovaMoneyMakerPayment)
        .filter(NovaMoneyMakerPayment.organization_id == organization_id)
        .all()
    )
    written = 0
    for payment in payments:
        lane = classify_payment_lane(payment.payment_mode)
        counts_actual = lane == "ACTUAL" and payment.status == "verified"
        amount = 0 if payment.status == "refunded" else int(payment.amount_cents or 0)
        existing = (
            db.query(NovaCommercialRevenueEntry)
            .filter(
                NovaCommercialRevenueEntry.organization_id == organization_id,
                NovaCommercialRevenueEntry.source_product == "moneymaker",
                NovaCommercialRevenueEntry.source_id == payment.id,
            )
            .one_or_none()
        )
        if existing is None:
            existing = NovaCommercialRevenueEntry(
                id=_id(),
                organization_id=organization_id,
                source_product="moneymaker",
                source_id=payment.id,
                lane=lane,
                amount_cents=amount,
                currency=payment.currency or "usd",
                status=payment.status,
                counts_as_actual_revenue=counts_actual,
                recorded_at=_now(),
            )
            db.add(existing)
            written += 1
        else:
            existing.lane = lane
            existing.amount_cents = amount
            existing.status = payment.status
            existing.counts_as_actual_revenue = counts_actual
    db.commit()
    return {"synced": written, "payment_count": len(payments)}


def revenue_lanes(db: Session, organization_id: str) -> dict[str, Any]:
    sync_moneymaker_payments(db, organization_id)
    rows = (
        db.query(NovaCommercialRevenueEntry)
        .filter(NovaCommercialRevenueEntry.organization_id == organization_id)
        .all()
    )
    lanes = {
        "ACTUAL": {"verified_cents": 0, "count": 0},
        "TEST": {"verified_cents": 0, "count": 0},
        "SIMULATED": {"verified_cents": 0, "count": 0},
        "BLOCKED_LIVE": {"verified_cents": 0, "count": 0},
    }
    for row in rows:
        bucket = lanes.setdefault(row.lane, {"verified_cents": 0, "count": 0})
        if row.status == "verified":
            bucket["verified_cents"] += int(row.amount_cents or 0)
            bucket["count"] += 1
    actual_cents = lanes["ACTUAL"]["verified_cents"]
    return {
        "fabricated": False,
        "mix_simulated_into_actual": False,
        "mix_test_into_actual": False,
        "actual_revenue_cents": actual_cents,
        "actual_available": actual_cents > 0,
        "new_live_charges_authorized": bool(live_charges_enabled()),
        "refunded_count": sum(1 for row in rows if row.status == "refunded"),
        "actual_refunded_cents": sum(
            int(payment.refunded_cents or 0)
            for payment in db.query(NovaMoneyMakerPayment)
            .filter(NovaMoneyMakerPayment.organization_id == organization_id)
            .all()
            if payment.status == "refunded" and classify_payment_lane(payment.payment_mode) == "ACTUAL"
        ),
        "test_revenue_cents": lanes["TEST"]["verified_cents"],
        "simulated_revenue_cents": lanes["SIMULATED"]["verified_cents"],
        "blocked_live_cents": lanes["BLOCKED_LIVE"]["verified_cents"],
        "lanes": lanes,
        "stripe_live_charges_enabled": bool(live_charges_enabled()),
        "note": (
            "Actual revenue includes only verified LIVE settlements. "
            "SIMULATED and TEST amounts are tracked separately and are not customer revenue."
        ),
    }
