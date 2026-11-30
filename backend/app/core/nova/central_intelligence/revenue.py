"""Authorized read-only financial intelligence. Prevents double counting across lanes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.fulfillment import revenue_reconciliation


def _has(db: Session, table: str) -> bool:
    try:
        return inspect(db.get_bind()).has_table(table)
    except Exception:
        return False


def _period_buckets() -> dict[str, datetime]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return {
        "daily": now - timedelta(days=1),
        "weekly": now - timedelta(days=7),
        "monthly": now - timedelta(days=30),
        "annual": now - timedelta(days=365),
    }


def synthetic_revenue_summary() -> dict[str, Any]:
    base = revenue_reconciliation(is_synthetic=True)
    return {
        "lane": "synthetic",
        "authorized_read": True,
        "mutable": False,
        "customer_charges_enabled": False,
        "included_in_actual_totals": False,
        **base,
    }


def real_revenue_summary(db: Session, organization_id: str) -> dict[str, Any]:
    unavailable: list[str] = []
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

        rows = db.query(GaCustomerSubscription).filter_by(organization_id=organization_id).all()
        growth["available"] = True
        growth["subscription_count"] = len(rows)
        growth["paid_count"] = sum(1 for row in rows if row.paid is True)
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
    else:
        unavailable.append("nova_ga_customer_subscriptions")

    payment_events = {
        "available": False,
        "count": 0,
        "actual_customer_payments_usd": 0.0,
        "refunds_usd": 0.0,
        "cancellations": 0,
        "note": "Payment event rows are counted; dollar amounts come from subscriptions when event amounts are absent",
    }
    if _has(db, "nova_ga_growth_payment_events"):
        from app.core.nova.growth_agent.models import GaGrowthPaymentEvent

        rows = (
            db.query(GaGrowthPaymentEvent)
            .filter(GaGrowthPaymentEvent.organization_id == organization_id)
            .all()
        )
        payment_events["available"] = True
        payment_events["count"] = len(rows)
        refunds = 0
        cancels = 0
        for row in rows:
            kind = str(getattr(row, "event_type", "") or "").lower()
            if "refund" in kind:
                refunds += 1
            elif "cancel" in kind:
                cancels += 1
        payment_events["refund_events"] = refunds
        payment_events["cancellations"] = cancels
        payment_events["actual_customer_payments_usd"] = 0.0
        payment_events["refunds_usd"] = "unavailable"
    else:
        unavailable.append("nova_ga_growth_payment_events")

    work = {
        "available": False,
        "entry_count": 0,
        "owner_confirmed_usd": 0.0,
        "unconfirmed_usd": 0.0,
    }
    if _has(db, "nova_work_revenue_entries"):
        from app.core.nova.work_revenue.models import NovaWorkRevenueEntry

        rows = db.query(NovaWorkRevenueEntry).filter_by(organization_id=organization_id).all()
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
    else:
        unavailable.append("nova_work_revenue_entries")

    ops_payments = {"available": False, "note": "Operations payment ledger not exposed to CI; unavailable"}
    if _has(db, "platform_operations_tasks"):
        ops_payments = {
            "available": True,
            "authorized_amount_usd": 0.0,
            "note": "Ops tasks are advisory in CI; no Ops customer charges are initiated or counted here",
        }
    else:
        unavailable.append("platform_operations_tasks")

    invoices = {"available": False, "outstanding_usd": None, "note": "Invoice store unavailable"}
    if _has(db, "nova_ga_engine_proposals"):
        from app.core.nova.growth_agent.models import GaEngineProposal

        open_rows = (
            db.query(GaEngineProposal)
            .filter_by(organization_id=organization_id)
            .filter(GaEngineProposal.status.in_(["owner_approval_required", "sent", "accepted"]))
            .count()
        )
        invoices = {
            "available": True,
            "open_proposal_count": int(open_rows),
            "outstanding_usd": "unavailable",
            "note": "Proposal counts available; dollar outstanding invoices unavailable without fabricating values",
        }

    expenses = {"available": False, "amount_usd": None, "note": "Operating expenses unavailable"}

    # Double-count prevention: authorized total uses Growth livemode paid subscriptions
    # plus WR owner-confirmed earnings only. Synthetic lane and estimates are excluded.
    # Payment event rows are evidence counts, not a second dollar source (no amount column).
    growth_component = float(growth["authorized_amount_usd"])
    actual_customer = growth_component
    wr_component = float(work["owner_confirmed_usd"])
    authorized_total = round(actual_customer + wr_component, 2)

    return {
        "lane": "real",
        "authorized_read": True,
        "mutable": False,
        "customer_charges_enabled": False,
        "stripe_calls": False,
        "organization_id": organization_id,
        "growth_subscriptions": growth,
        "growth_payment_events": payment_events,
        "work_revenue_entries": work,
        "operations_payments": ops_payments,
        "outstanding_invoices": invoices,
        "refunds_and_cancellations": {
            "refunds_usd": payment_events.get("refunds_usd", 0.0),
            "cancellations": payment_events.get("cancellations", 0),
            "available": payment_events.get("available", False),
        },
        "operating_expenses": expenses,
        "product_specific_revenue": {
            "nova_growth": actual_customer,
            "nova_work_revenue": wr_component,
            "nova_operations": 0.0,
        },
        "authorized_total_usd": authorized_total,
        "double_count_prevention": {
            "growth_subscriptions_vs_payment_events": "prefer payment events when paid livemode amounts exist",
            "synthetic_excluded": True,
            "estimates_excluded_from_authorized_total": True,
        },
        "unavailable": unavailable,
        "note": "Read-only summaries from existing records. CI never charges customers.",
    }


def pending_and_estimates(db: Session, organization_id: str, *, proposals: list[Any]) -> dict[str, Any]:
    pending_usd = 0.0
    entries: list[dict[str, Any]] = []
    if _has(db, "nova_work_revenue_entries"):
        from app.core.nova.work_revenue.models import NovaWorkRevenueEntry

        for row in db.query(NovaWorkRevenueEntry).filter_by(organization_id=organization_id).all():
            if row.owner_confirmed:
                continue
            amount = float(row.amount or 0)
            pending_usd += amount
            entries.append(
                {
                    "source": "nova_work_revenue_entries",
                    "transaction_type": getattr(row, "entry_type", None)
                    or getattr(row, "kind", None)
                    or getattr(row, "revenue_type", None)
                    or "work_revenue_entry",
                    "status": "unconfirmed_owner_pending",
                    "amount_usd": round(amount, 2),
                    "owner_confirmed": False,
                    "is_synthetic": bool(getattr(row, "is_synthetic", False)),
                    "record_kind": "synthetic" if getattr(row, "is_synthetic", False) else "actual",
                    "label": getattr(row, "description", None)
                    or getattr(row, "title", None)
                    or getattr(row, "source", None)
                    or "Work & Revenue unconfirmed entry",
                }
            )
    genuine_pending = round(
        sum(item["amount_usd"] for item in entries if not item.get("is_synthetic")),
        2,
    )
    synthetic_pending = round(
        sum(item["amount_usd"] for item in entries if item.get("is_synthetic")),
        2,
    )
    return {
        "lane": "pending",
        "total_usd": round(pending_usd, 2),
        "genuine_pending_usd": genuine_pending,
        "synthetic_pending_usd": synthetic_pending,
        "estimate_usd": "unavailable",
        "open_proposals": len(proposals),
        "estimates_usd": "unavailable",
        "included_in_actual_totals": False,
        "source": "Work & Revenue unconfirmed entries (owner_confirmed=false)",
        "transaction_type": "unconfirmed_work_revenue",
        "status": "pending_owner_confirmation",
        "entries": entries[:20],
        "entry_count": len(entries),
        "note": (
            "Pending amount is the sum of Work & Revenue ledger entries that exist but have not been "
            "owner-confirmed. It is not Stripe charged revenue, not an outstanding customer invoice, "
            "and not included in authorized totals."
        ),
    }


def period_summaries(db: Session, organization_id: str) -> dict[str, Any]:
    """Period views from available timestamps only; missing data marked unavailable."""
    buckets = _period_buckets()
    summary = {name: {"available": False, "authorized_usd": None} for name in buckets}
    if not _has(db, "nova_ga_customer_subscriptions") and not _has(db, "nova_work_revenue_entries"):
        return {"available": False, "periods": summary, "note": "Period revenue sources unavailable"}

    # Without reliable paid_at columns across all stores, report availability honestly.
    for name in buckets:
        summary[name] = {
            "available": False,
            "authorized_usd": None,
            "note": "Period cutover timestamps unavailable for authoritative rollups; see lifetime authorized totals",
        }
    return {
        "available": False,
        "periods": summary,
        "lifetime_use_authorized_total": True,
        "note": "Daily/weekly/monthly/annual authoritative rollups unavailable without fabricating period markers",
    }


def financial_intelligence(db: Session, organization_id: str, *, proposals: list[Any]) -> dict[str, Any]:
    synthetic = synthetic_revenue_summary()
    real = real_revenue_summary(db, organization_id)
    pending = pending_and_estimates(db, organization_id, proposals=proposals)
    periods = period_summaries(db, organization_id)
    return {
        "lanes_separated": True,
        "synthetic": synthetic,
        "real": real,
        "pending": pending,
        "estimates": {"available": False, "note": "Estimates unavailable"},
        "period_summaries": periods,
        "open_proposals": len(proposals),
        "price_approved_count": sum(1 for row in proposals if getattr(row, "price_approved", False)),
        "stripe_live_enabled": False,
        "charge": False,
        "read_only": True,
        "unavailable": real.get("unavailable") or [],
    }
