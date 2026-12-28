"""Explicitly gated staging business registration and proposal preview."""
import os
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.auth import UserContext, get_current_user_context
from app.db.session import get_db
from app.responses import normalize_success
from .business_registration import register_business
from .business_models import BusinessPilotRecord
import json

router = APIRouter(prefix="/v3/business")
def require_review():
    if os.getenv("AMICOR_ENVIRONMENT") != "staging" or os.getenv("AMICOR_HEALTH_V3_BUSINESS_ENABLED") != "1":
        raise HTTPException(404, "Business review disabled")

class Registration(BaseModel):
    request_key: str = Field(min_length=1, max_length=64)
    segment: str = Field(max_length=32)
    services: list[str] = Field(min_length=1, max_length=4)

@router.post("/register")
def register(payload: Registration, ctx: UserContext = Depends(get_current_user_context), db=Depends(get_db)):
    require_review()
    return normalize_success(data=register_business(db, ctx, **payload.model_dump()))

@router.get("/proposal/{pilot_id}")
def proposal(pilot_id: str, ctx: UserContext = Depends(get_current_user_context), db=Depends(get_db)):
    require_review()
    if not ctx.organization_id or not ctx.user_id:
        raise HTTPException(403, "Organization context required")
    row = db.query(BusinessPilotRecord).filter_by(id=pilot_id, organization_id=ctx.organization_id, created_by=ctx.user_id).first()
    if row is None:
        raise HTTPException(404, "Registration not found")
    return normalize_success(data={"id":row.id,"segment":row.segment,"services":json.loads(row.services_json),
        "proposed_cents":29900,"pricing_approved":False,"proposal_status":"DRAFT",
        "payment_enabled":False,"customer_activated":False,"release_stop":True})
