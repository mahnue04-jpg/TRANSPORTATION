"""Owner-gated independent execution queue API. Cron reuses existing secrets."""

from __future__ import annotations

import hmac
import os
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import OPERATOR_ACCOUNT_GRANTS, UserContext, get_current_user_context
from app.core.nova.execution_queue.dashboard import build_dashboard_snapshot
from app.core.nova.execution_queue.queue import ExecutionQueue
from app.core.nova.execution_queue.scheduler import run_tick
from app.core.nova.router import require_nova_access
from app.db.session import get_db

router = APIRouter(
    prefix="/api/nova/execution-queue",
    tags=["amicor-execution-queue"],
    dependencies=[Depends(require_nova_access)],
)
cron_router = APIRouter(prefix="/api/nova/execution-queue", tags=["amicor-execution-queue-cron"])


class KillSwitchIn(BaseModel):
    enabled: bool = True
    organization_id: str | None = None


class TickIn(BaseModel):
    organization_id: str | None = None
    max_tasks: int = Field(default=8, ge=1, le=8)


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
    raise HTTPException(status_code=403, detail="AMICOR execution queue owner access required")


def _org(user: UserContext, requested: str | None = None) -> str:
    org = str(getattr(user, "organization_id", "") or "AMICOR-DEFAULT")
    if requested and requested != org:
        raise HTTPException(status_code=403, detail="organization isolation")
    return org


def _cron_secret_ok(provided: str | None) -> bool:
    expected = str(
        os.getenv("AMICOR_EXECUTION_CRON_SECRET")
        or os.getenv("MONEYMAKER_CRON_SECRET")
        or os.getenv("CRON_SECRET")
        or ""
    ).strip()
    got = str(provided or "").strip()
    if not expected or not got:
        return False
    return hmac.compare_digest(expected, got)


@router.get("/status")
def execution_queue_status(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
    organization_id: str | None = None,
) -> dict[str, Any]:
    _require_owner(user)
    return build_dashboard_snapshot(db, _org(user, organization_id))


@router.get("/history")
def execution_queue_history(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
    organization_id: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    _require_owner(user)
    org = _org(user, organization_id)
    queue = ExecutionQueue(db)
    return {"organization_id": org, "history": queue.list_history(org, limit=limit), "tasks": queue.list_tasks(org, limit=limit)}


@router.post("/tick")
def execution_queue_tick(
    payload: TickIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    return run_tick(db, _org(user, payload.organization_id), user=user, max_tasks=payload.max_tasks)


@router.post("/kill-switch")
def execution_queue_kill_switch(
    payload: KillSwitchIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    queue = ExecutionQueue(db)
    return queue.set_kill_switch(_org(user, payload.organization_id), payload.enabled, actor=user.email)


@cron_router.api_route("/cron", methods=["GET", "POST"])
def execution_queue_cron(
    db: Session = Depends(get_db),
    x_cron_secret: str | None = Header(default=None),
    x_moneymaker_cron_secret: str | None = Header(default=None),
    x_execution_cron_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    if not str(
        os.getenv("AMICOR_EXECUTION_CRON_SECRET") or os.getenv("MONEYMAKER_CRON_SECRET") or os.getenv("CRON_SECRET") or ""
    ).strip():
        raise HTTPException(status_code=503, detail={"code": "cron_secret_not_configured"})
    if not _cron_secret_ok(x_execution_cron_secret or x_moneymaker_cron_secret or x_cron_secret):
        raise HTTPException(status_code=401, detail={"code": "cron_unauthorized"})
    org = str(os.getenv("DEFAULT_ORGANIZATION_ID") or "AMICOR-DEFAULT")
    result = run_tick(db, org, worker_id="existing-cron")
    result["unattended"] = True
    result["new_cron_provisioned"] = False
    return result
