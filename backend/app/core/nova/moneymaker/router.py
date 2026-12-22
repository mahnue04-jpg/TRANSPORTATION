"""AMICOR MoneyMaker HTTP API. Owner-gated. No automatic outreach."""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import OPERATOR_ACCOUNT_GRANTS, UserContext, get_current_user_context
from app.core.nova.moneymaker.payments import request_stripe_client, verify_webhook_signature
from app.core.nova.moneymaker.reporting import build_enterprise_strip
from app.core.nova.moneymaker.scheduler import ensure_schedule, run_window, start_worker_if_enabled
from app.core.nova.moneymaker.service import MoneyMakerError, MoneyMakerService
from app.core.nova.router import require_nova_access
from app.db.session import get_db

router = APIRouter(
    prefix="/api/nova/moneymaker",
    tags=["nova-moneymaker"],
    dependencies=[Depends(require_nova_access)],
)
webhook_router = APIRouter(prefix="/api/nova/moneymaker", tags=["nova-moneymaker-webhook"])
public_router = APIRouter(prefix="/api/nova/moneymaker", tags=["nova-moneymaker-public"])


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
    raise HTTPException(status_code=403, detail="AMICOR MoneyMaker owner access required")


def _org(user: UserContext) -> str:
    return str(getattr(user, "organization_id", "") or "AMICOR-DEFAULT")


def _raise(exc: MoneyMakerError) -> None:
    raise HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": exc.message})


def _service(db: Session) -> MoneyMakerService:
    """One Stripe client per request. Concurrent requests do not share an override."""
    return MoneyMakerService(db, stripe_client=request_stripe_client())


class DiscoverIn(BaseModel):
    locality: str | None = None


class OfferIn(BaseModel):
    prospect_id: str = Field(min_length=1)


class ConsentIn(BaseModel):
    prospect_id: str = Field(min_length=1)
    consent: bool
    customer_email: str = Field(min_length=3)


class CheckoutIn(BaseModel):
    offer_id: str = Field(min_length=1)


class VerifyIn(BaseModel):
    session_id: str = Field(min_length=1)


class FulfillIn(BaseModel):
    url: str = Field(min_length=8)
    html: str = ""


class TickIn(BaseModel):
    window_key: str | None = None
    fail_for_tests: bool = False


@router.get("/status")
def moneymaker_status(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    start_worker_if_enabled(_org(user))
    return _service(db).status(_org(user))


@router.post("/discover")
def moneymaker_discover(
    payload: DiscoverIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return _service(db).discover(_org(user), locality=payload.locality)


@router.post("/qualify")
def moneymaker_qualify(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    return _service(db).qualify(_org(user))


@router.post("/offers/prepare")
def moneymaker_prepare_offer(
    payload: OfferIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return _service(db).prepare_offer(_org(user), payload.prospect_id)
    except MoneyMakerError as exc:
        _raise(exc)


@router.post("/offers/{offer_id}/approve")
def moneymaker_approve_offer(
    offer_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return _service(db).approve_offer(_org(user), offer_id)
    except MoneyMakerError as exc:
        _raise(exc)


@router.post("/outreach/automatic")
def moneymaker_refuse_outreach(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    raise HTTPException(
        status_code=403,
        detail={
            "code": "automatic_outreach_refused",
            "automatic_outreach_authorized": False,
            "sent": False,
        },
    )


@router.post("/inbound/authorize")
def moneymaker_inbound_authorize(
    payload: ConsentIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return _service(db).record_inbound_authorization(
            _org(user),
            payload.prospect_id,
            consent=payload.consent,
            customer_email=payload.customer_email,
        )
    except MoneyMakerError as exc:
        _raise(exc)


@router.post("/checkout")
def moneymaker_checkout(
    payload: CheckoutIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return _service(db).create_checkout(_org(user), payload.offer_id)
    except MoneyMakerError as exc:
        _raise(exc)
    except RuntimeError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/payments/complete-simulated")
def moneymaker_complete_simulated(
    payload: VerifyIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        service = _service(db)
        order = service._order(_org(user), payload.session_id) if payload.session_id.startswith("mmord_") else None
        if order is None:
            # session_id field reused: accept order id or checkout session id
            from app.core.nova.moneymaker.db_models import NovaMoneyMakerOrder

            order = (
                db.query(NovaMoneyMakerOrder)
                .filter(
                    NovaMoneyMakerOrder.organization_id == _org(user),
                    NovaMoneyMakerOrder.stripe_checkout_session_id == payload.session_id,
                )
                .one_or_none()
            )
        if order is None:
            raise MoneyMakerError("Order not found.", code="order_not_found", http_status=404)
        return service.complete_simulated_payment(_org(user), order.id)
    except MoneyMakerError as exc:
        _raise(exc)


@router.post("/payments/verify")
def moneymaker_verify_payment(
    payload: VerifyIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return _service(db).verify_payment(_org(user), payload.session_id)
    except MoneyMakerError as exc:
        _raise(exc)


@router.post("/orders/{order_id}/refund")
def moneymaker_refund(
    order_id: str,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return _service(db).refund_order(_org(user), order_id)
    except MoneyMakerError as exc:
        _raise(exc)


@router.post("/orders/{order_id}/fulfill")
def moneymaker_fulfill(
    order_id: str,
    payload: FulfillIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    try:
        return _service(db).fulfill(_org(user), order_id, url=payload.url, html=payload.html)
    except MoneyMakerError as exc:
        _raise(exc)


@router.get("/enterprise-status")
def moneymaker_enterprise_status(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    _service(db).publish_enterprise_report(_org(user))
    return build_enterprise_strip(_org(user))


@router.post("/schedules/tick")
def moneymaker_schedule_tick(
    payload: TickIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    _require_owner(user)
    ensure_schedule(db, _org(user))
    return run_window(
        db,
        _org(user),
        window_key=payload.window_key,
        fail_for_tests=payload.fail_for_tests and bool(os.getenv("PYTEST_CURRENT_TEST")),
    )


def _cron_secret_ok(provided: str | None) -> bool:
    import hmac

    expected = str(os.getenv("MONEYMAKER_CRON_SECRET") or os.getenv("CRON_SECRET") or "").strip()
    got = str(provided or "").strip()
    if not expected or not got:
        return False
    return hmac.compare_digest(expected, got)


@public_router.api_route("/schedules/cron", methods=["GET", "POST"])
def moneymaker_unattended_cron(
    db: Session = Depends(get_db),
    x_moneymaker_cron_secret: str | None = Header(default=None),
    x_cron_secret: str | None = Header(default=None),
):
    if not str(os.getenv("MONEYMAKER_CRON_SECRET") or os.getenv("CRON_SECRET") or "").strip():
        raise HTTPException(status_code=503, detail={"code": "cron_secret_not_configured"})
    if not _cron_secret_ok(x_moneymaker_cron_secret or x_cron_secret):
        raise HTTPException(status_code=401, detail={"code": "cron_unauthorized"})
    from app.core.nova.moneymaker.scheduler import recover_all_stale_jobs

    org = str(os.getenv("DEFAULT_ORGANIZATION_ID") or "AMICOR-DEFAULT")
    recover_all_stale_jobs(db)
    ensure_schedule(db, org)
    result = run_window(db, org)
    result["unattended"] = True
    result["automatic_outreach"] = False
    result["customer_charged_live"] = False
    result["restart_recovery"] = True
    return result


@webhook_router.post("/webhook")
async def moneymaker_webhook(request: Request, db: Session = Depends(get_db)):
    payload = await request.body()
    signature = request.headers.get("stripe-signature") or request.headers.get("x-moneymaker-signature") or ""
    verified = verify_webhook_signature(payload, signature)
    if not verified.get("ok"):
        raise HTTPException(status_code=400, detail=verified)
    event = verified["event"]
    if bool(event.get("livemode")) and str(os.getenv("MONEYMAKER_STRIPE_LIVE_AUTHORIZED") or "").strip().lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        raise HTTPException(status_code=403, detail={"code": "live_stripe_blocked"})
    try:
        return _service(db).process_webhook_event(event)
    except MoneyMakerError as exc:
        _raise(exc)


@router.get("/commercial-products")
def moneymaker_commercial_products_proxy(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    """Central Intelligence commercial snapshot including MoneyMaker."""
    _require_owner(user)
    from app.core.nova.commercial_products import commercial_products_report

    return commercial_products_report(db, _org(user), limit=40)
