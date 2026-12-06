"""Authenticated checkout connector for the four Operations packages.

Public sales stay off unless both live-sales flags are exactly true. This
module never reads a price or email from the request body, and it does not
execute fulfillment.
"""

from __future__ import annotations

import os
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import UserContext, get_current_user_context
from app.core.nova.work_revenue.operations_acceptance import (
    acceptance_checkout_active,
    acceptance_checkout_scope,
)
from app.core.nova.work_revenue.operations_customer_fulfillment import (
    customer_fulfillment,
    package_fulfillment_available,
)
from app.core.nova.billing.operations_catalog import LIVE_OPERATIONS_PACKAGES
from app.core.nova.work_revenue.operations_customer_registration import (
    OperationsCustomerRegistration,
    register_operations_customer,
)
from app.db.session import get_db

router = APIRouter(prefix="/api/nova/operations", tags=["nova-operations-checkout"])

AUTHENTICATED_PACKAGES = {
    key: {
        "label": spec["label"],
        "amount_cents": int(spec["amount_cents"]),
        "lane": spec["lane"],
        "billing_plan_key": key,
    }
    for key, spec in LIVE_OPERATIONS_PACKAGES.items()
}

_ACCOUNT_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class OperationsCheckoutRequest(BaseModel):
    package: str = Field(min_length=3, max_length=32)


def public_sales_enabled() -> bool:
    return (
        os.getenv("NOVA_STRIPE_LIVE_ENABLED") == "true"
        and os.getenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED") == "true"
    )


def checkout_permitted() -> bool:
    """Public sales, or the single acceptance customer inside this request."""
    return public_sales_enabled() or acceptance_checkout_active()


def require_verified_customer(db: Session, user: UserContext) -> UserContext:
    """Bind checkout to the signed-in account, never to a body field."""
    from app.auth import ROLE_OPERATIONS_CUSTOMER, get_user_authorized_roles
    from app.core.nova.signup.isolation import _operator_owner_emails
    from app.db.models import User as PlatformUser

    user_id = str(getattr(user, "user_id", "") or "")
    email = str(getattr(user, "email", "") or "").strip()
    organization_id = str(getattr(user, "organization_id", "") or "")
    if email.casefold() in _operator_owner_emails():
        raise HTTPException(status_code=403, detail="Owner accounts cannot open customer checkout")
    if (
        not _ACCOUNT_ID.fullmatch(user_id)
        or not _ACCOUNT_ID.fullmatch(organization_id)
        or "@" not in email
        or len(email) > 320
        or any(character.isspace() for character in email)
    ):
        raise HTTPException(status_code=403, detail="Verified customer account required")
    row = db.get(PlatformUser, user_id)
    row_email = str(getattr(row, "email", "") or "").strip()
    if (
        row is None
        or row.is_active is not True
        or row.is_verified is not True
        or row_email.casefold() != email.casefold()
        or str(getattr(row, "organization_id", "") or "") != organization_id
    ):
        raise HTTPException(status_code=403, detail="Verified customer account required")
    if (
        str(getattr(row, "role", "") or "") != ROLE_OPERATIONS_CUSTOMER
        or get_user_authorized_roles(row) != {ROLE_OPERATIONS_CUSTOMER}
    ):
        raise HTTPException(status_code=403, detail="Operations customer account required")
    return user


def checkout_intent(package: str) -> dict:
    spec = AUTHENTICATED_PACKAGES.get(package)
    if spec is None:
        raise HTTPException(status_code=422, detail="Unknown Operations package")
    return {
        "package": package,
        "label": spec["label"],
        "amount_cents": spec["amount_cents"],
        "lane": spec["lane"],
        "authenticated": True,
        "sales_enabled": public_sales_enabled(),
        "acceptance_checkout": acceptance_checkout_active(),
        "fulfillment_available": package_fulfillment_available(package),
        "stripe_session_created": False,
        "executes_work": False,
        "checkout_method": "POST",
        "checkout_path": "/api/nova/operations/checkout",
        "fulfillment": customer_fulfillment(package),
    }


def _with_session_flag(result: dict, package: str) -> dict:
    body = dict(result)
    body["sales_enabled"] = public_sales_enabled()
    body["acceptance_checkout"] = acceptance_checkout_active()
    body["stripe_session_created"] = bool(body.get("checkout_url") or body.get("checkout_session_id"))
    body["fulfillment_available"] = package_fulfillment_available(package)
    body["executes_work"] = False
    body["fulfillment"] = customer_fulfillment(package)
    return body


def start_saas_checkout(db: Session, user: UserContext):
    from app.core.nova.billing.service import BillingError, start_checkout

    require_verified_customer(db, user)
    try:
        result = start_checkout(
            db,
            user=user,
            plan_key="starter",
            operations_customer_purchase=True,
        )
    except BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return _with_session_flag(result, "starter")


def start_marketing_checkout(db: Session, user: UserContext, package: str, request: Request):
    from app.modules.marketing.models import MarketingWebsiteLead, ensure_marketing_schema
    from app.modules.marketing.routes import create_nova_agent_checkout

    email = str(user.email or "").strip()
    ensure_marketing_schema()
    lead = MarketingWebsiteLead(
        lead_type="anonymous_operations",
        status="new",
        contact_name=(email.split("@", 1)[0] or "Customer")[:128],
        operations_buyer_user_id=str(user.user_id),
        operations_buyer_org_id=str(user.organization_id),
        work_email=email,
        consent=True,
        service_plan=package,
        message="Authenticated Operations checkout",
        lead_source="authenticated-checkout",
        source_path=f"nova-user:{user.user_id}"[:256],
        payment_status="pending",
    )
    db.add(lead)
    db.flush()
    try:
        created = create_nova_agent_checkout(lead.id, request, db)
    except HTTPException:
        db.rollback()
        raise
    return _with_session_flag(created, package)


def start_package_checkout(db: Session, user: UserContext, package: str, request: Request):
    if not checkout_permitted():
        raise HTTPException(status_code=403, detail="Public Operations sales are disabled")
    from .operations_email_verification import has_email_ownership
    if not has_email_ownership(db, user):
        raise HTTPException(403, "Confirm email ownership before checkout")
    if not package_fulfillment_available(package):
        raise HTTPException(status_code=503, detail="Operations fulfillment is unavailable for this package")
    spec = AUTHENTICATED_PACKAGES.get(package)
    if spec is None:
        raise HTTPException(status_code=422, detail="Unknown Operations package")
    if spec["lane"] == "saas":
        return start_saas_checkout(db, user)
    return start_marketing_checkout(db, user, package, request)


@router.get("/checkout")
def get_operations_checkout_intent(
    package: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    require_verified_customer(db, user)
    with acceptance_checkout_scope(str(user.email or "")):
        return checkout_intent(package)


@router.get("/fulfillment")
def get_operations_fulfillment(
    package: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    require_verified_customer(db, user)
    if package not in AUTHENTICATED_PACKAGES:
        raise HTTPException(status_code=422, detail="Unknown Operations package")
    report = customer_fulfillment(package)
    report["authenticated"] = True
    report["sales_enabled"] = public_sales_enabled()
    return report


@router.post("/register", status_code=201)
def post_operations_customer_registration(
    body: OperationsCustomerRegistration,
    request: Request,
    db: Session = Depends(get_db),
):
    return register_operations_customer(db, request, body)


class OperationsEmailCode(BaseModel):
    code: str = Field(min_length=43, max_length=43)


@router.get("/email-verification")
def operations_email_verification_status(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    from .operations_email_verification import has_email_ownership
    return {"verified": has_email_ownership(db, user)}


@router.post("/email-verification/request")
def operations_request_email_verification(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    from .operations_email_verification import request_email_proof
    if os.getenv("NOVA_OPERATIONS_EMAIL_VERIFICATION_ENABLED") != "true":
        raise HTTPException(503, "Email verification unavailable")
    return request_email_proof(db, user)


@router.post("/email-verification/confirm")
def operations_confirm_email_verification(
    body: OperationsEmailCode,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    from .operations_email_verification import confirm_email_proof
    if os.getenv("NOVA_OPERATIONS_EMAIL_VERIFICATION_ENABLED") != "true":
        raise HTTPException(503, "Email verification unavailable")
    return confirm_email_proof(db, user, body.code)


@router.post("/checkout")
def post_operations_checkout(
    body: OperationsCheckoutRequest,
    request: Request,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    if body.package not in AUTHENTICATED_PACKAGES:
        raise HTTPException(status_code=422, detail="Unknown Operations package")
    require_verified_customer(db, user)
    with acceptance_checkout_scope(str(user.email or "")):
        return start_package_checkout(db, user, body.package, request)
