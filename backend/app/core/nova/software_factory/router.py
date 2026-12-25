"""Owner-gated Software Factory API."""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import OPERATOR_ACCOUNT_GRANTS, UserContext, get_current_user_context
from app.core.nova.router import require_nova_access
from app.core.nova.software_factory.engine import (
    FactoryError,
    factory_status,
    load_registry,
    record_heartbeat,
    require_owner_decision,
    route_model,
    run_internal_demo,
    set_emergency_stop,
    sync_registry,
)
from app.core.nova.software_factory.inventory import inventory_existing_systems
from app.core.nova.software_factory.reporting import build_enterprise_strip
from app.db.session import get_db

router = APIRouter(
    prefix="/api/nova/software-factory",
    tags=["nova-software-factory"],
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
    raise HTTPException(status_code=403, detail="AMICOR Software Factory owner access required")


def _org(user: UserContext) -> str:
    return str(getattr(user, "organization_id", "") or "AMICOR-DEFAULT")


def _raise(exc: FactoryError) -> None:
    raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message}) from exc


@router.get("/status")
def factory_owner_status(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return factory_status(db, _org(user))


@router.get("/registry")
def factory_registry(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return sync_registry(db, _org(user))


@router.get("/inventory")
def factory_inventory(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return inventory_existing_systems()


@router.get("/interfaces")
def factory_interfaces(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return {"interfaces": inventory_existing_systems()["interfaces"], "secrets_returned": False}


@router.post("/demo/internal-inventory")
def factory_demo(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return run_internal_demo(db, _org(user))
    except FactoryError as exc:
        _raise(exc)


@router.get("/cost-route")
def factory_cost_route(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return route_model(task_kind="inventory")


@router.get("/owner-decision/{action}")
def factory_owner_decision(action: str, user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    try:
        return require_owner_decision(action)
    except FactoryError as exc:
        _raise(exc)


@router.get("/enterprise-status")
def factory_enterprise_status(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return build_enterprise_strip(db, _org(user))


@router.get("/registry-file")
def factory_registry_file(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return load_registry()


@router.post("/heartbeat")
def factory_heartbeat(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return record_heartbeat(db, _org(user))


@router.post("/emergency-stop")
def factory_emergency_stop(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return set_emergency_stop(db, _org(user), stopped=True)
