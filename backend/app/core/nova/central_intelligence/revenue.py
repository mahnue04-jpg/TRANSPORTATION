"""Authorized read-only revenue summaries. Synthetic and real stay separate."""

from __future__ import annotations

from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.fulfillment import revenue_reconciliation


def _has(db: Session, table: str) -> bool:
    try:
        return inspect(db.get_bind()).has_table(table)
    except Exception:
        return False


def synthetic_revenue_summary() -> dict[str, Any]:
    base = revenue_reconciliation(is_synthetic=True)
    return {
        "lane": "synthetic",
        "authorized_read": True,
        "mutable": False,
        "customer_charges_enabled": False,
        **base,
    }


def real_revenue_summary(db: Session, organization_id: str) -> dict[str, Any]:
    """Read-only tenant revenue from existing Growth and Work & Revenue records.

    Never initiates charges, Stripe calls, or external payouts.
    """
    growth = {
        "available": False,
        "subscription_count": 0,
        "paid_count": 0,
        "authorized_amount_usd": 0.0,
        "livemode_paid_usd": 0.0,
        "test_or_unpaid_usd": 0.0,
    }
    if _has(db, "nova_ga_customer_subscriptions"):
        from app.core.nova.growth_agent.models import GaCustomerSubscription

        rows = (
            db.query(GaCustomerSubscription)
            .filter(GaCustomerSubscription.organization_id == organization_id)
            .all()
        )
        growth["available"] = True
        growth["subscription_count"] = len(rows)
        paid = [row for row in rows if row.paid is True]
        growth["paid_count"] = len(paid)
        authorized = 0.0
        live_paid = 0.0
        other = 0.0
        for row in rows:
            dollars = float(row.amount_cents or 0) / 100.0
            if row.paid and row.livemode and row.charge:
                live_paid += dollars
                authorized += dollars
            else:
                other += dollars
        growth["authorized_amount_usd"] = round(authorized, 2)
        growth["livemode_paid_usd"] = round(live_paid, 2)
        growth["test_or_unpaid_usd"] = round(other, 2)

    work = {
        "available": False,
        "entry_count": 0,
        "owner_confirmed_usd": 0.0,
        "unconfirmed_usd": 0.0,
    }
    if _has(db, "nova_work_revenue_entries"):
        from app.core.nova.work_revenue.models import NovaWorkRevenueEntry

        rows = (
            db.query(NovaWorkRevenueEntry)
            .filter(NovaWorkRevenueEntry.organization_id == organization_id)
            .all()
        )
        work["available"] = True
        work["entry_count"] = len(rows)
        confirmed = 0.0
        unconfirmed = 0.0
        for row in rows:
            amount = float(row.amount or 0)
            if row.owner_confirmed:
                confirmed += amount
            else:
                unconfirmed += amount
        work["owner_confirmed_usd"] = round(confirmed, 2)
        work["unconfirmed_usd"] = round(unconfirmed, 2)

    return {
        "lane": "real",
        "authorized_read": True,
        "mutable": False,
        "customer_charges_enabled": False,
        "stripe_calls": False,
        "organization_id": organization_id,
        "growth_subscriptions": growth,
        "work_revenue_entries": work,
        "authorized_total_usd": round(
            float(growth["authorized_amount_usd"]) + float(work["owner_confirmed_usd"]),
            2,
        ),
        "note": "Read-only summaries from existing records. CI never charges customers.",
    }


def financial_intelligence(db: Session, organization_id: str, *, proposals: list[Any]) -> dict[str, Any]:
    synthetic = synthetic_revenue_summary()
    real = real_revenue_summary(db, organization_id)
    return {
        "lanes_separated": True,
        "synthetic": synthetic,
        "real": real,
        "open_proposals": len(proposals),
        "price_approved_count": sum(1 for row in proposals if getattr(row, "price_approved", False)),
        "stripe_live_enabled": False,
        "charge": False,
        "read_only": True,
    }
