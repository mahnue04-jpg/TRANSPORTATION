"""Owner-gated commercial revenue API. No LIVE charges and no automatic outreach."""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import OPERATOR_ACCOUNT_GRANTS, UserContext, get_current_user_context
from app.core.nova.commercial_revenue.coordinator import (
    CommercialRevenueError,
    run_simulated_conversion,
    snapshot,
)
from app.core.nova.commercial_revenue.agents import agent_board
from app.core.nova.commercial_revenue.catalog import checkout_readiness, customer_offers
from app.core.nova.commercial_revenue.government_monitor import (
    government_monitoring_status,
    probe_permitted_monitoring,
)
from app.core.nova.commercial_revenue.pipeline import (
    PipelineError,
    advance_opportunity,
    complete_follow_up,
    create_opportunity,
    list_pipeline,
    prepare_quote,
    run_simulated_pipeline,
    schedule_follow_up,
)
from app.core.nova.commercial_revenue.past_performance import (
    PastPerformanceError,
    list_past_performance,
    record_verified_past_performance,
)
from app.core.nova.commercial_revenue.reporting import build_enterprise_strip
from app.core.nova.commercial_revenue.revenue_ledger import revenue_lanes
from app.core.nova.router import require_nova_access
from app.db.session import get_db

router = APIRouter(
    prefix="/api/nova/commercial-revenue",
    tags=["nova-commercial-revenue"],
    dependencies=[Depends(require_nova_access)],
)


def _owner_emails() -> set[str]:
    owners = {
        str(grant.get("email") or "").strip().lower()
        for grant in OPERATOR_ACCOUNT_GRANTS
        if str(grant.get("email") or "").strip()
    }
    configured = str(os.getenv("NOVA_V3_OWNER_EMAILS") or "").strip()
    if configured:
        owners.update(item.strip().lower() for item in configured.split(",") if item.strip())
    return owners


def _require_owner(user: UserContext) -> None:
    email = str(getattr(user, "email", "") or "").strip().lower()
    if email and email in _owner_emails():
        return
    raise HTTPException(status_code=403, detail="AMICOR commercial revenue owner access required")


def _org(user: UserContext) -> str:
    return str(getattr(user, "organization_id", "") or "AMICOR-DEFAULT")


class OpportunityIn(BaseModel):
    company_name: str = Field(min_length=1, max_length=240)
    offer_id: str = Field(min_length=1, max_length=80)
    buyer_name: str = Field(default="", max_length=240)
    need_summary: str = Field(default="", max_length=500)
    source_agent: str = Field(default="growth", max_length=40)


class AdvanceIn(BaseModel):
    inbound_consent: bool = False
    payment_lane: str = "SIMULATED"
    owner_verified_reference: bool = False


class FollowUpIn(BaseModel):
    note: str = Field(min_length=1, max_length=500)
    due_at: str = Field(default="", max_length=64)


class PastPerformanceIn(BaseModel):
    customer_name: str = Field(min_length=1, max_length=240)
    title: str = Field(min_length=1, max_length=240)
    evidence_ref: str = Field(min_length=8, max_length=500)
    source_lane: str = Field(min_length=3, max_length=24)
    owner_verified: bool
    sector: str = "private_sector"


@router.get("/status")
def commercial_status(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return snapshot(db, _org(user))


@router.get("/revenue")
def commercial_revenue(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return revenue_lanes(db, _org(user))


@router.get("/government-monitoring")
def commercial_government_monitoring(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return government_monitoring_status()


@router.post("/government-monitoring/probe")
def commercial_government_probe(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return probe_permitted_monitoring(fetch_sam_if_configured=True)


@router.get("/agents")
def commercial_agents(
    user: UserContext = Depends(get_current_user_context),
):
    _require_owner(user)
    return agent_board(_org(user))


@router.get("/offers")
def commercial_offers(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return {"offers": customer_offers(), "checkout": checkout_readiness()}


@router.get("/pipeline")
def commercial_pipeline(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return list_pipeline(db, _org(user))


def _pipeline_http(exc: PipelineError) -> HTTPException:
    return HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message})


@router.post("/pipeline/opportunities")
def commercial_create_opportunity(
    payload: OpportunityIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return create_opportunity(
            db,
            _org(user),
            company_name=payload.company_name,
            offer_id=payload.offer_id,
            buyer_name=payload.buyer_name,
            need_summary=payload.need_summary,
            source_agent=payload.source_agent,
        )
    except PipelineError as exc:
        raise _pipeline_http(exc) from exc


@router.post("/pipeline/opportunities/{opportunity_id}/advance")
def commercial_advance_opportunity(
    opportunity_id: str,
    payload: AdvanceIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return advance_opportunity(
            db,
            _org(user),
            opportunity_id,
            inbound_consent=payload.inbound_consent,
            payment_lane=payload.payment_lane,
            owner_verified_reference=payload.owner_verified_reference,
        )
    except PipelineError as exc:
        raise _pipeline_http(exc) from exc


@router.post("/pipeline/opportunities/{opportunity_id}/quote")
def commercial_prepare_quote(
    opportunity_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return prepare_quote(db, _org(user), opportunity_id)
    except PipelineError as exc:
        raise _pipeline_http(exc) from exc


@router.post("/pipeline/opportunities/{opportunity_id}/follow-up")
def commercial_schedule_follow_up(
    opportunity_id: str,
    payload: FollowUpIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return schedule_follow_up(
            db,
            _org(user),
            opportunity_id,
            note=payload.note,
            due_at=payload.due_at,
        )
    except PipelineError as exc:
        raise _pipeline_http(exc) from exc


@router.post("/pipeline/follow-ups/{follow_up_id}/complete")
def commercial_complete_follow_up(
    follow_up_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return complete_follow_up(db, _org(user), follow_up_id)
    except PipelineError as exc:
        raise _pipeline_http(exc) from exc


@router.post("/pipeline/simulated")
def commercial_simulated_pipeline(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return run_simulated_pipeline(db, _org(user))
    except PipelineError as exc:
        raise _pipeline_http(exc) from exc


@router.get("/past-performance")
def commercial_past_performance(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return list_past_performance(db, _org(user))


@router.post("/past-performance")
def commercial_record_past_performance(
    payload: PastPerformanceIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return record_verified_past_performance(
            db,
            _org(user),
            customer_name=payload.customer_name,
            title=payload.title,
            evidence_ref=payload.evidence_ref,
            source_lane=payload.source_lane,
            verified_by=str(getattr(user, "email", "") or ""),
            owner_verified=payload.owner_verified,
            sector=payload.sector,
        )
    except PastPerformanceError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


@router.post("/conversions/simulated")
def commercial_simulated_conversion(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return run_simulated_conversion(db, _org(user))
    except CommercialRevenueError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


@router.post("/outreach/automatic")
def commercial_refuse_outreach(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    raise HTTPException(
        status_code=403,
        detail={
            "automatic_outreach_authorized": False,
            "sent": False,
            "reason": "unrestricted_automatic_outreach_stays_off",
        },
    )


@router.get("/discovery")
def commercial_discovery(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.market_discovery import discover_commercial_opportunities

    return discover_commercial_opportunities(db=db, organization_id=_org(user))


class DiscoveryEvaluateIn(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    description: str = Field(default="", max_length=2000)
    category: str = Field(default="", max_length=80)
    source: str = Field(default="owner_supplied", max_length=80)
    source_url: str = Field(default="", max_length=800)
    availability: str = Field(default="unverified", max_length=80)
    compensation_cents: int | None = None
    eligibility: str = Field(default="", max_length=500)
    deadline: str | None = None
    deliverables: list[str] = Field(default_factory=list)
    estimated_execution_cost_cents: int = 0
    qualification_score: int = 0
    deliverable: bool | None = None
    market: str = Field(default="", max_length=80)


@router.post("/discovery/evaluate")
def commercial_discovery_evaluate(
    payload: DiscoveryEvaluateIn,
    user: UserContext = Depends(get_current_user_context),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.market_discovery import evaluate_opportunity

    return evaluate_opportunity(payload.model_dump())


@router.get("/intelligence")
def commercial_intelligence(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.intelligence import build_commercial_intelligence

    return build_commercial_intelligence(db, _org(user))


@router.get("/acquisition")
def commercial_acquisition(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.acquisition import acquisition_snapshot

    return acquisition_snapshot(db, _org(user))


@router.get("/service-catalog")
def commercial_service_catalog_route(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    from app.core.nova.commercial_revenue.service_catalog import commercial_service_catalog

    return commercial_service_catalog()


@router.get("/indexing-readiness")
def commercial_indexing_readiness(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    from app.core.nova.commercial_revenue.marketing import indexing_readiness

    return indexing_readiness()


@router.get("/visibility-drafts")
def commercial_visibility_drafts(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    from app.core.nova.commercial_revenue.marketing import visibility_drafts

    return visibility_drafts()


class AttributionIn(BaseModel):
    source: str = Field(default="", max_length=40)
    medium: str = Field(default="", max_length=40)
    campaign: str = Field(default="", max_length=80)
    referral: str = Field(default="", max_length=80)
    landing_path: str = Field(default="", max_length=240)
    offer_id: str = Field(default="", max_length=80)
    lead_recorded: bool = False


@router.post("/attribution")
def commercial_record_attribution(
    payload: AttributionIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.marketing import record_attribution

    return record_attribution(db, _org(user), **payload.model_dump())


@router.get("/marketing-performance")
def commercial_marketing_performance(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.marketing import marketing_performance

    return marketing_performance(db, _org(user))


@router.get("/pipeline/readiness")
def commercial_pipeline_readiness(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.sales_ops import pipeline_readiness

    return pipeline_readiness(db, _org(user))


class ProposalIn(BaseModel):
    deadline: str = Field(default="", max_length=64)
    responsibilities: list[str] = Field(default_factory=list)


@router.post("/pipeline/{opportunity_id}/proposal")
def commercial_prepare_proposal(
    opportunity_id: str,
    payload: ProposalIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.pipeline import PipelineError
    from app.core.nova.commercial_revenue.sales_ops import prepare_proposal

    try:
        return prepare_proposal(
            db,
            _org(user),
            opportunity_id,
            deadline=payload.deadline,
            responsibilities=payload.responsibilities or None,
        )
    except PipelineError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


class TeamingIn(BaseModel):
    role: str = Field(min_length=3, max_length=24)
    partner_name: str = Field(min_length=1, max_length=240)
    title: str = Field(min_length=1, max_length=240)
    source: str = Field(default="owner_supplied", max_length=80)
    source_url: str = Field(default="", max_length=800)
    deadline: str = Field(default="", max_length=64)
    notes: str = Field(default="", max_length=500)


@router.get("/teaming")
def commercial_list_teaming(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.sales_ops import list_teaming

    return list_teaming(db, _org(user))


@router.post("/teaming")
def commercial_record_teaming(
    payload: TeamingIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.pipeline import PipelineError
    from app.core.nova.commercial_revenue.sales_ops import record_teaming

    try:
        return record_teaming(db, _org(user), **payload.model_dump())
    except PipelineError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


@router.get("/payment-readiness")
def commercial_payment_readiness(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    from app.core.nova.commercial_revenue.batch2 import payment_readiness

    return payment_readiness()


@router.get("/payment-reconciliation")
def commercial_payment_reconciliation(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.batch2 import reconcile_payments

    return reconcile_payments(db, _org(user))


class WebhookIngestIn(BaseModel):
    payload: str = Field(min_length=2, max_length=20000)
    signature: str = Field(min_length=8, max_length=500)


@router.post("/webhooks/ingest")
def commercial_webhook_ingest(
    payload: WebhookIngestIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.batch2 import Batch2Error, ingest_signed_webhook

    try:
        return ingest_signed_webhook(db, payload.payload.encode("utf-8"), payload.signature)
    except Batch2Error as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


class DeliveryIn(BaseModel):
    offer_id: str = Field(min_length=1, max_length=80)
    inputs: dict = Field(default_factory=dict)
    recover: bool = False


@router.post("/orders/{order_id}/deliver")
def commercial_deliver_order(
    order_id: str,
    payload: DeliveryIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.batch2 import Batch2Error, fulfill_paid_order

    try:
        return fulfill_paid_order(
            db,
            _org(user),
            order_id,
            offer_id=payload.offer_id,
            inputs=payload.inputs,
            recover=payload.recover,
        )
    except Batch2Error as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


class AcceptIn(BaseModel):
    evidence_ref: str = Field(min_length=8, max_length=240)


@router.post("/orders/{order_id}/accept")
def commercial_accept_delivery(
    order_id: str,
    payload: AcceptIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.batch2 import Batch2Error, accept_delivery

    try:
        return accept_delivery(db, _org(user), order_id, accepted=True, evidence_ref=payload.evidence_ref)
    except Batch2Error as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


class LifecycleIn(BaseModel):
    kind: str = Field(min_length=3, max_length=24)
    note: str = Field(default="", max_length=500)


@router.post("/orders/{order_id}/lifecycle")
def commercial_lifecycle_task(
    order_id: str,
    payload: LifecycleIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.batch2 import Batch2Error, queue_lifecycle_task

    try:
        return queue_lifecycle_task(db, _org(user), order_id, kind=payload.kind, note=payload.note)
    except Batch2Error as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


@router.get("/past-performance-vault")
def commercial_past_performance_vault(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.batch2 import past_performance_vault

    return past_performance_vault(db, _org(user))


class VaultAdmitIn(BaseModel):
    customer_name: str = Field(min_length=1, max_length=240)
    title: str = Field(min_length=1, max_length=240)
    evidence_ref: str = Field(min_length=8, max_length=500)
    owner_verified: bool = False


@router.post("/orders/{order_id}/vault")
def commercial_admit_past_performance(
    order_id: str,
    payload: VaultAdmitIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.batch2 import Batch2Error, admit_past_performance

    try:
        return admit_past_performance(
            db,
            _org(user),
            order_id,
            customer_name=payload.customer_name,
            title=payload.title,
            evidence_ref=payload.evidence_ref,
            verified_by=str(getattr(user, "email", "") or ""),
            owner_verified=payload.owner_verified,
        )
    except Batch2Error as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


class ExpenseIn(BaseModel):
    amount_cents: int = Field(gt=0)
    category: str = Field(default="operations", max_length=80)
    evidence_ref: str = Field(min_length=4, max_length=240)
    note: str = Field(default="", max_length=500)


@router.post("/expenses")
def commercial_record_expense(
    payload: ExpenseIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.batch2 import Batch2Error, record_expense

    try:
        return record_expense(
            db,
            _org(user),
            amount_cents=payload.amount_cents,
            category=payload.category,
            evidence_ref=payload.evidence_ref,
            note=payload.note,
        )
    except Batch2Error as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


@router.post("/ops/run")
def commercial_ops_run(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.ops import CommercialOpsError, run_ops_window

    try:
        return run_ops_window(db, _org(user))
    except CommercialOpsError as exc:
        raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


@router.post("/ops/emergency-stop")
def commercial_ops_stop(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.ops import set_emergency_stop

    return set_emergency_stop(db, _org(user), stopped=True)


@router.get("/financial-report")
def commercial_financial_report(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    from app.core.nova.commercial_revenue.batch2 import financial_report

    return financial_report(db, _org(user))


@router.get("/enterprise-status")
def commercial_enterprise_status(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return build_enterprise_strip(db, _org(user))
