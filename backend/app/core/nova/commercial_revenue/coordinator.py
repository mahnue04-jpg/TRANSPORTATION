"""Coordinate existing AMICOR agents for commercial acquisition and fulfillment."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.agents import agent_board
from app.core.nova.commercial_revenue.catalog import checkout_readiness, customer_offers
from app.core.nova.commercial_revenue.db_models import NovaCommercialConversionRun
from app.core.nova.commercial_revenue.government_monitor import government_monitoring_status
from app.core.nova.commercial_revenue.past_performance import list_past_performance
from app.core.nova.commercial_revenue.pipeline import list_pipeline
from app.core.nova.commercial_revenue.policy import directive_policy, is_government_source, rank_pipeline
from app.core.nova.commercial_revenue.revenue_ledger import revenue_lanes
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import NovaMoneyMakerOffer, NovaMoneyMakerOrder, NovaMoneyMakerProspect
from app.core.nova.moneymaker.payments import payment_mode, reset_fake_client
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.core.nova.moneymaker.service import MoneyMakerError, MoneyMakerService, classify_consent


class CommercialRevenueError(Exception):
    def __init__(self, message: str, *, code: str = "commercial_revenue_error", http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _growth_link(organization_id: str) -> dict[str, Any]:
    try:
        from app.core.nova.growth_enterprise_ops_report import get_ops_report

        ops = get_ops_report(organization_id)
    except Exception:
        ops = None
    return {
        "agent": "growth",
        "role": "customer_acquisition",
        "connected": bool(ops),
        "connection_status": "verified" if ops else "unverified",
        "automatic_outreach_authorized": False,
        "enterprise_path": "/api/enterprise/dashboard",
    }


def _operations_link(organization_id: str) -> dict[str, Any]:
    connected = False
    try:
        from app.core.nova.moneymaker.reporting import get_ops_report

        connected = bool(get_ops_report(organization_id))
    except Exception:
        connected = False
    return {
        "agent": "operations",
        "role": "fulfillment",
        "connected": connected,
        "connection_status": "verified" if connected else "unverified",
        "runtime_evidence": "moneymaker_ops_report" if connected else "absent",
        "organization_id_present": bool(organization_id),
        "automatic_outreach_authorized": False,
    }


def _work_revenue_items(db: Session, organization_id: str) -> list[dict[str, Any]]:
    try:
        from app.core.nova.work_revenue.models import NovaWorkOpportunity
    except Exception:
        return []
    try:
        rows = (
            db.query(NovaWorkOpportunity)
            .filter(NovaWorkOpportunity.organization_id == organization_id)
            .limit(100)
            .all()
        )
    except Exception:
        return []
    items: list[dict[str, Any]] = []
    for row in rows:
        government = is_government_source(
            source=str(row.source or ""),
            source_type=str(row.source_type or ""),
            title=str(row.opportunity_title or ""),
        )
        items.append(
            {
                "id": row.opportunity_id,
                "title": row.opportunity_title,
                "company": row.company_name,
                "sector": "government" if government else "private_sector",
                "stage": str(row.status or "discovered"),
                "source_product": "work_revenue",
                "monitoring_only": government,
                "revenue_lane": None,
            }
        )
    return items


def pipeline_items(db: Session, organization_id: str) -> list[dict[str, Any]]:
    ensure_nova_moneymaker_schema(db.get_bind())
    prospects = (
        db.query(NovaMoneyMakerProspect)
        .filter(NovaMoneyMakerProspect.organization_id == organization_id)
        .all()
    )
    offers = {
        row.prospect_id: row
        for row in db.query(NovaMoneyMakerOffer)
        .filter(NovaMoneyMakerOffer.organization_id == organization_id)
        .all()
    }
    orders = (
        db.query(NovaMoneyMakerOrder)
        .filter(NovaMoneyMakerOrder.organization_id == organization_id)
        .all()
    )
    order_by_prospect = {row.prospect_id: row for row in orders}
    items: list[dict[str, Any]] = []
    for prospect in prospects:
        order = order_by_prospect.get(prospect.id)
        offer = offers.get(prospect.id)
        stage = prospect.status
        if order is not None:
            stage = order.status
        elif offer is not None:
            stage = "offer_prepared"
        items.append(
            {
                "id": prospect.id,
                "title": prospect.company,
                "company": prospect.company,
                "sector": "private_sector",
                "stage": stage,
                "source_product": "moneymaker",
                "monitoring_only": False,
                "revenue_lane": (order.payment_mode or "").upper() if order is not None else None,
                "customer_authorized": classify_consent(prospect) == "genuine",
            }
        )
    items.extend(_work_revenue_items(db, organization_id))
    government = government_monitoring_status()
    items.append(
        {
            "id": "government-monitoring",
            "title": "Government procurement monitoring",
            "company": "SAM.gov and Minnesota OSP",
            "sector": "government",
            "stage": "monitoring",
            "source_product": "work_revenue",
            "monitoring_only": True,
            "revenue_lane": None,
            "preserved": government["preserved"],
        }
    )
    return rank_pipeline(items)


def snapshot(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    ranked = pipeline_items(db, organization_id)
    lanes = revenue_lanes(db, organization_id)
    performance = list_past_performance(db, organization_id)
    private_items = [row for row in ranked if row.get("sector") == "private_sector"]
    government_items = [row for row in ranked if row.get("sector") == "government"]
    first_government = next((row for row in ranked if row.get("sector") == "government"), None)
    genuine_private = [
        row
        for row in ranked
        if row.get("sector") == "private_sector" and row.get("priority_bucket") != "simulated_or_test"
    ]
    commercial_ahead = True
    if genuine_private and first_government:
        commercial_ahead = int(genuine_private[0]["priority"]) < int(first_government["priority"])
    return {
        "product": "amicor_commercial_revenue",
        "organization_id": organization_id,
        "policy": directive_policy(),
        "agents": {
            "growth": _growth_link(organization_id),
            "moneymaker": {
                "agent": "moneymaker",
                "role": "qualification_proposal_checkout",
                "connected": _operations_link(organization_id)["connected"],
                "connection_status": _operations_link(organization_id)["connection_status"],
                "runtime_evidence": _operations_link(organization_id)["runtime_evidence"],
                "payment_mode": payment_mode(),
            },
            "operations": _operations_link(organization_id),
            "work_revenue": {
                "agent": "work_revenue",
                "role": "opportunity_discovery",
                "connected": False,
                "connection_status": "unverified",
                "runtime_evidence": "query_required",
            },
            "government_monitor": government_monitoring_status(),
            "seven_agent_board": agent_board(organization_id),
        },
        "pipeline": {
            "ranked": ranked[:40],
            "private_sector_count": len(private_items),
            "government_monitoring_count": len(government_items),
            "commercial_first": commercial_ahead or not government_items,
        },
        "sales_pipeline": list_pipeline(db, organization_id),
        "customer_offers": customer_offers(),
        "checkout_readiness": checkout_readiness(),
        "revenue": lanes,
        "past_performance": {
            "verified_count": performance["verified_count"],
            "public_past_performance_claimed": False,
            "fabricated": False,
        },
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
        "paid_api_calls": False,
        "fabricated": False,
    }


def run_simulated_conversion(db: Session, organization_id: str) -> dict[str, Any]:
    """Run one owner-gated simulated customer conversion on existing MoneyMaker paths."""
    ensure_nova_commercial_revenue_schema(db.get_bind())
    if payment_mode() == "LIVE":
        raise CommercialRevenueError(
            "Simulated conversion refuses LIVE Stripe mode.",
            code="live_mode_blocked",
            http_status=403,
        )
    # Isolated simulated client and prospect for this conversion only.
    simulated_client = reset_fake_client()
    service = MoneyMakerService(db, stripe_client=simulated_client)
    try:
        prospect = service.ensure_simulated_prospect(organization_id)
        offer = service.prepare_offer(organization_id, prospect["id"])
        service.approve_offer(organization_id, offer["id"])
        service.record_simulated_authorization(
            organization_id,
            prospect["id"],
            customer_email=str(prospect["email"]),
        )
        checkout = service.create_checkout(organization_id, offer["id"])
        paid = service.complete_simulated_payment(organization_id, checkout["id"])
        recorded_lane = str(checkout.get("payment_mode") or "simulated").upper()
        if recorded_lane not in {"SIMULATED", "TEST"}:
            recorded_lane = "SIMULATED"
        fulfilled = service.fulfill(
            organization_id,
            checkout["id"],
            url="https://example.com/",
            html="<html><head><title>Simulated commercial conversion</title></head><body><h1>Owner review</h1></body></html>",
        )
        published = service.publish_enterprise_report(organization_id)
    except MoneyMakerError as exc:
        raise CommercialRevenueError(exc.message, code=exc.code, http_status=exc.http_status) from exc

    lanes = revenue_lanes(db, organization_id)
    performance = list_past_performance(db, organization_id)
    result = {
        "status": "completed",
        "simulated": True,
        "live_charge": False,
        "automatic_outreach": False,
        "prospect_id": prospect["id"],
        "offer_id": offer["id"],
        "order_id": checkout["id"],
        "payment_status": paid.get("status"),
        "payment_lane": recorded_lane,
        "fulfillment_delivered": bool(fulfilled.get("delivered")),
        "genuine_customer_fulfillment": bool(fulfilled.get("genuine_customer_fulfillment")),
        "simulated_fulfillment": bool(fulfilled.get("simulated_fulfillment")),
        "discovered_count": 0,
        "enterprise_published": bool(published.get("bidirectional")),
        "actual_revenue_cents": lanes["actual_revenue_cents"],
        "simulated_revenue_cents": lanes["simulated_revenue_cents"],
        "test_revenue_cents": lanes["test_revenue_cents"],
        "past_performance_created": False,
        "verified_past_performance_count": performance["verified_count"],
        "government_monitoring_preserved": True,
    }
    run = NovaCommercialConversionRun(
        id=_id("ccr"),
        organization_id=organization_id,
        status="completed",
        revenue_lane=recorded_lane,
        prospect_id=str(prospect["id"]),
        order_id=str(checkout["id"]),
        result_json=json.dumps(result, ensure_ascii=True),
        created_at=_now(),
    )
    db.add(run)
    db.commit()
    result["conversion_run_id"] = run.id
    return result
