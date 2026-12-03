"""Nova Operations customer registration.

Creates one verified customer in a new organization. It does not verify
platform accounts, and it does not attach a customer to an organization
that already exists.
"""
from __future__ import annotations

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import (
    ROLE_OPERATIONS_CUSTOMER,
    ROLE_DEFAULT_AUTHORIZED,
    SEED_USERS,
    _serialize_authorized_roles,
    _validate_email,
    _validate_password,
    active_seed_emails,
    check_rate_limit,
    hash_password,
)
from app.core.nova.signup.isolation import _operator_owner_emails
from app.core.nova.tenants.provision import (
    TenantProvisionError,
    _allocate_org_code,
    _require_isolated_name,
)
from app.db.models import User as UserModel
from app.modules.health_isf.models import HealthISFOrganization, ensure_health_isf_schema


class OperationsCustomerRegistration(BaseModel):
    email: str
    password: str
    display_name: str | None = None
    organization_name: str = Field(min_length=1, max_length=128)


def _blocked_customer_emails() -> set[str]:
    blocked = set(_operator_owner_emails())
    blocked.update(str(item.get("email") or "").strip().lower() for item in SEED_USERS)
    blocked.update(str(email).strip().lower() for email in active_seed_emails())
    blocked.discard("")
    return blocked


def register_operations_customer(
    db: Session,
    request: Request,
    body: OperationsCustomerRegistration,
) -> dict[str, str]:
    """Register one Operations customer. The caller cannot choose a role or an existing organization."""
    check_rate_limit(
        f"operations-register:{request.client.host if request.client else 'unknown'}",
        limit=5,
        window_s=300,
    )
    email = _validate_email(body.email)
    _validate_password(body.password)
    if email in _blocked_customer_emails():
        raise HTTPException(status_code=403, detail="Owner accounts cannot register as Operations customers")
    try:
        organization_name = _require_isolated_name(body.organization_name)
    except TenantProvisionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    ensure_health_isf_schema()
    existing_user = db.query(UserModel).filter(func.lower(UserModel.email) == email).first()
    if existing_user is not None:
        raise HTTPException(status_code=409, detail="Email already registered")
    existing_org = (
        db.query(HealthISFOrganization)
        .filter(func.lower(HealthISFOrganization.name) == organization_name.lower())
        .first()
    )
    if existing_org is not None:
        raise HTTPException(status_code=409, detail="An Operations customer cannot join an existing organization")

    try:
        code = _allocate_org_code(db, organization_name)
    except TenantProvisionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    organization = HealthISFOrganization(name=organization_name, code=code, is_active=True)
    db.add(organization)
    db.flush()
    user = UserModel(
        email=email,
        hashed_password=hash_password(body.password),
        display_name=(body.display_name or "").strip() or None,
        role=ROLE_OPERATIONS_CUSTOMER,
        authorized_roles=_serialize_authorized_roles(ROLE_DEFAULT_AUTHORIZED[ROLE_OPERATIONS_CUSTOMER]),
        session_role=ROLE_OPERATIONS_CUSTOMER,
        organization_name=organization.name,
        organization_id=str(organization.id),
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {
        "user_id": str(user.id),
        "email": user.email,
        "organization_id": str(user.organization_id),
        "status": "created",
    }
