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
from app.core.nova.commercial_revenue.government_monitor import government_monitoring_status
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


@router.get("/enterprise-status")
def commercial_enterprise_status(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return build_enterprise_strip(db, _org(user))
