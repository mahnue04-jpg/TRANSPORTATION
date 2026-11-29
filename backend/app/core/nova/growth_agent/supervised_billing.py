"""Supervised Growth checkout. Separate from Nova Operations billing.

The $79 monthly amount is a proposal for owner approval. This module builds
the Stripe checkout shape and records a Growth subscription, but it does not
create a Stripe price or contact Stripe.
"""

from __future__ import annotations

import os
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.nova.growth_agent.customer_access import SUPERVISED_PACKAGE, growth_sales_enabled
from app.core.nova.growth_agent.errors import GrowthAgentError, TenantRequiredError
from app.core.nova.growth_agent.models import GaCustomerSubscription
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema

GROWTH_PRODUCT = "nova_growth_supervised_intake"
PROPOSED_AMOUNT_CENTS = 7900
PRICING_STATUS = "pending_owner_approval"


def stripe_submission_allowed() -> bool:
    """Live submission stays closed until sales, a price id, and live Stripe are approved."""
    from app.core.nova.growth_agent.flags import REAL_STRIPE_CHARGES

    price = (os.getenv("NOVA_GROWTH_SUPERVISED_PRICE_ID") or "").strip()
    return bool(
        REAL_STRIPE_CHARGES is True
        and growth_sales_enabled()
        and price.startswith("price_")
        and os.getenv("NOVA_STRIPE_LIVE_ENABLED") == "true"
    )


def checkout_payload(*, organization_id: str) -> dict:
    """Stripe-shaped payload. It is stored for review and is not submitted."""
    metadata = {
        "nova_product": GROWTH_PRODUCT,
        "nova_growth_package": SUPERVISED_PACKAGE,
        "organization_id": organization_id,
        "pricing_status": PRICING_STATUS,
    }
    return {
        "mode": "subscription",
        "line_items": [
            {
                "price_data": {
                    "currency": "usd",
                    "unit_amount": PROPOSED_AMOUNT_CENTS,
                    "recurring": {"interval": "month"},
                    "product_data": {
                        "name": "AMICOR Nova Growth — Supervised Intake",
                        "metadata": {
                            "nova_product": GROWTH_PRODUCT,
                            "pricing_status": PRICING_STATUS,
                        },
                    },
                },
                "quantity": 1,
            }
        ],
        "metadata": metadata,
    }


def submit_checkout(payload: dict) -> dict:
    """Refuse Stripe submission. Owner pricing approval has not been given."""
    if stripe_submission_allowed():
        raise RuntimeError("Growth price submission is waiting for owner approval")
    if payload.get("mode") != "subscription":
        raise GrowthAgentError("VALIDATION", "Supervised checkout must be a subscription", http_status=422)
    return {"stripe_called": False, "charge": False, "url": None}


class SupervisedCommercial:
    def __init__(self, db: Session) -> None:
        self.db = db
        ensure_growth_agent_schema(bind=db.get_bind())

    def _org(self, organization_id: str | None) -> str:
        organization_id = str(organization_id or "").strip()
        if not organization_id or organization_id == "global":
            raise TenantRequiredError("Growth checkout requires the signed-in organization")
        return organization_id

    def latest(self, organization_id: str) -> GaCustomerSubscription | None:
        org = self._org(organization_id)
        return (
            self.db.query(GaCustomerSubscription)
            .filter_by(organization_id=org, package=SUPERVISED_PACKAGE)
            .order_by(GaCustomerSubscription.created_at.desc(), GaCustomerSubscription.id.desc())
            .first()
        )

    def public_row(self, row: GaCustomerSubscription, *, duplicate: bool) -> dict:
        return {
            "package": row.package,
            "product": row.product,
            "status": row.status,
            "checkout_id": row.id,
            "duplicate": duplicate,
            "charge": False,
            "paid": False,
            "stripe_called": False,
            "livemode": False,
            "amount_cents": PROPOSED_AMOUNT_CENTS,
            "currency": "usd",
            "interval": "month",
            "pricing_status": PRICING_STATUS,
            "proposed_monthly_price_usd": 79,
            "stripe_price_id": None,
            "sales_enabled": growth_sales_enabled(),
            "external_messaging": False,
            "url": None,
        }

    def prepare_checkout(self, organization_id: str | None, actor_user_id: str) -> dict:
        org = self._org(organization_id)
        current = self.latest(org)
        if current is not None and current.status in {"prepared", "active"}:
            return self.public_row(current, duplicate=True)
        payload = checkout_payload(organization_id=org)
        submitted = submit_checkout(payload)
        row = GaCustomerSubscription(
            id=uuid4().hex,
            organization_id=org,
            actor_user_id=str(actor_user_id or "")[:36],
            package=SUPERVISED_PACKAGE,
            product=GROWTH_PRODUCT,
            status="prepared",
            amount_cents=PROPOSED_AMOUNT_CENTS,
            currency="usd",
            pricing_status=PRICING_STATUS,
            stripe_price_id=None,
            stripe_called=False,
            charge=False,
            paid=False,
            livemode=False,
            payload_json={
                "mode": payload["mode"],
                "amount_cents": PROPOSED_AMOUNT_CENTS,
                "product": GROWTH_PRODUCT,
                "pricing_status": PRICING_STATUS,
                "stripe_called": submitted["stripe_called"],
            },
        )
        self.db.add(row)
        self.db.commit()
        return self.public_row(row, duplicate=False)

    def activate(self, organization_id: str | None, actor_user_id: str) -> dict:
        org = self._org(organization_id)
        current = self.latest(org)
        if current is None or current.status not in {"prepared", "active"}:
            raise GrowthAgentError(
                "CHECKOUT_REQUIRED",
                "Activate the supervised package from its prepared checkout",
                http_status=409,
            )
        if current.stripe_called or current.charge or current.paid or current.livemode:
            raise GrowthAgentError("CHARGE_BLOCKED", "This checkout cannot create a charge", http_status=409)
        if current.status == "active":
            return self.public_row(current, duplicate=True)
        current.status = "active"
        current.actor_user_id = str(actor_user_id or "")[:36]
        self.db.commit()
        return self.public_row(current, duplicate=False)

    def cancel(self, organization_id: str | None, actor_user_id: str) -> dict:
        org = self._org(organization_id)
        current = self.latest(org)
        if current is None:
            raise GrowthAgentError("NOT_FOUND", "No supervised subscription is open", http_status=404)
        if current.status == "canceled":
            return self.public_row(current, duplicate=True)
        if current.status not in {"prepared", "active"}:
            raise GrowthAgentError("NOT_FOUND", "No supervised subscription is open", http_status=404)
        current.status = "canceled"
        current.actor_user_id = str(actor_user_id or "")[:36]
        self.db.commit()
        return self.public_row(current, duplicate=False)
