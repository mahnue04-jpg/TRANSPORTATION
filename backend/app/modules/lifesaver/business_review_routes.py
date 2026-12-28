"""Explicitly gated, isolated staging business registration and proposal preview."""
import os
import sqlite3
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.auth import UserContext, get_current_user_context
from app.responses import normalize_success
from .staging import environment_name, lifesaver_staging_isolated, validate_isolated_runtime
from . import business_review_store as store

router = APIRouter(prefix="/v3/business")


def require_review():
    if (environment_name() not in {"staging", "lifesaver_staging", "lifesaver_isolated_staging"}
            or not lifesaver_staging_isolated()
            or os.getenv("AMICOR_HEALTH_V3_BUSINESS_ENABLED") != "1"):
        raise HTTPException(404, "Business review disabled")
    if validate_isolated_runtime():
        raise HTTPException(503, "Isolated staging configuration incomplete")


class Registration(BaseModel):
    request_key: str = Field(min_length=1, max_length=64)
    segment: str = Field(max_length=32)
    services: list[str] = Field(min_length=1, max_length=4)


def _execute(operation, *args, **kwargs):
    try:
        return normalize_success(data=operation(store.review_db_path(), *args, **kwargs))
    except store.ReviewError as exc:
        raise HTTPException(exc.status, exc.detail) from exc
    except (OSError, sqlite3.Error) as exc:
        raise HTTPException(503, "Isolated business review store unavailable") from exc


@router.post("/register")
def register(payload: Registration, ctx: UserContext = Depends(get_current_user_context)):
    require_review()
    return _execute(store.register, ctx, **payload.model_dump())


@router.get("/proposal/{pilot_id}")
def proposal(pilot_id: str, ctx: UserContext = Depends(get_current_user_context)):
    require_review()
    return _execute(store.proposal, ctx, pilot_id)
