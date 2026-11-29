"""Growth $79 test subscription. Separate from Nova Operations billing.

Public sales stay closed. A Stripe test checkout is created only for an
authenticated staging organization, with no trial and no live price.
"""

from __future__ import annotations

import os
from typing import Any
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.nova.growth_agent.customer_access import SUPERVISED_PACKAGE, growth_sales_enabled
from app.core.nova.growth_agent.errors import CrossTenantError, GrowthAgentError, TenantRequiredError
from app.core.nova.growth_agent.models import GaCustomerSubscription, GaGrowthPaymentEvent
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.signup.stripe_client import is_live_stripe_key, sanitize_stripe_error, stripe_secret_key

GROWTH_PRODUCT = "nova_growth_supervised_intake"
PROPOSED_AMOUNT_CENTS = 7900
PRICING_STATUS = "approved_test"
LOOKUP_KEY = "nova_growth_supervised_intake_monthly_79"
LIVE_PRICE_ID = "price_1UhF8rBCDlIbm4gm9w6RN9JJ"


def stripe_submission_allowed() -> bool:
    """Live Stripe submission is not part of this test subscription."""
    return False


def approved_test_price_id() -> str:
    price = (os.getenv("NOVA_GROWTH_SUPERVISED_PRICE_ID") or "").strip()
    if price.startswith("price_") and price.isascii() and len(price) <= 128:
        return price
    return ""


def approved_live_price_id() -> str:
    price = (os.getenv("NOVA_GROWTH_LIVE_PRICE_ID") or "").strip()
    if price == LIVE_PRICE_ID:
        return price
    return ""


def growth_live_secret() -> str:
    """Dedicated Growth credential. Restricted live keys only; never the Operations secret."""
    secret = (os.getenv("STRIPE_GROWTH_LIVE_SECRET_KEY") or "").strip()
    if secret.startswith("rk_live_"):
        return secret
    return ""


def authenticated_live_checkout_allowed() -> bool:
    """Signed-in production checkout only. Public sales and the test key stay untouched."""
    return bool(
        os.getenv("APP_ENV") == "production"
        and os.getenv("AMICOR_ENVIRONMENT") == "production"
        and os.getenv("NOVA_STRIPE_LIVE_ENABLED") == "false"
        and growth_sales_enabled() is False
        and growth_live_secret()
        and approved_live_price_id()
    )


def test_checkout_allowed() -> bool:
    """Authenticated staging checkout only. Live mode and public sales stay closed."""
    secret = stripe_secret_key()
    return bool(
        os.getenv("APP_ENV") == "staging"
        and os.getenv("AMICOR_ENVIRONMENT") == "staging"
        and os.getenv("NOVA_STRIPE_LIVE_ENABLED") == "false"
        and growth_sales_enabled() is False
        and secret.startswith(("sk_test_", "rk_test_"))
        and not is_live_stripe_key(secret)
        and approved_test_price_id()
    )


def checkout_payload(*, organization_id: str, email: str = "") -> dict[str, Any]:
    price = approved_test_price_id()
    metadata = {
        "nova_product": GROWTH_PRODUCT,
        "nova_growth_package": SUPERVISED_PACKAGE,
        "organization_id": organization_id,
        "pricing_status": PRICING_STATUS,
        "stripe_price_id": price,
        "trial_days": "0",
    }
    base = (os.getenv("AMICOR_PUBLIC_URL") or "http://127.0.0.1:8000").rstrip("/")
    payload: dict[str, Any] = {
        "mode": "subscription",
        "line_items": [{"price": price, "quantity": 1}] if price else [{
            "price_data": {
                "currency": "usd",
                "unit_amount": PROPOSED_AMOUNT_CENTS,
                "recurring": {"interval": "month"},
                "product_data": {"name": "AMICOR Nova Growth — Supervised Intake"},
            },
            "quantity": 1,
        }],
        "metadata": metadata,
        "subscription_data": {"metadata": metadata},
        "payment_method_collection": "always",
        "success_url": f"{base}/nova/growth?checkout=success&session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{base}/nova/growth?checkout=cancelled",
    }
    if email:
        payload["customer_email"] = email
    return payload


def live_checkout_payload(*, organization_id: str, email: str = "") -> dict[str, Any]:
    price = approved_live_price_id()
    metadata = {
        "nova_product": GROWTH_PRODUCT,
        "nova_growth_package": SUPERVISED_PACKAGE,
        "organization_id": organization_id,
        "pricing_status": "approved_live",
        "stripe_price_id": price,
        "trial_days": "0",
    }
    base = (os.getenv("AMICOR_PUBLIC_URL") or "http://127.0.0.1:8000").rstrip("/")
    payload: dict[str, Any] = {
        "mode": "subscription",
        "line_items": [{"price": price, "quantity": 1}],
        "metadata": metadata,
        "subscription_data": {"metadata": metadata},
        "success_url": f"{base}/nova/growth?checkout=success&session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{base}/nova/growth?checkout=cancelled",
    }
    if email:
        payload["customer_email"] = email
    return payload


def _metadata(session: dict[str, Any]) -> dict[str, Any]:
    metadata = session.get("metadata")
    return metadata if isinstance(metadata, dict) else {}


def _assess_live_session(session: dict[str, Any], *, organization_id: str) -> str:
    if not str(session.get("id") or "").startswith("cs_live_"):
        raise GrowthAgentError("LIVE_PAYMENT_REJECTED", "Growth live checkout id was not recognized", http_status=409)
    metadata = _metadata(session)
    if metadata.get("nova_product") != GROWTH_PRODUCT or metadata.get("nova_growth_package") != SUPERVISED_PACKAGE:
        raise GrowthAgentError("PRODUCT_MISMATCH", "Payment is not for the Growth subscription", http_status=409)
    if metadata.get("organization_id") != organization_id:
        raise CrossTenantError("Payment belongs to a different organization")
    if metadata.get("stripe_price_id") != LIVE_PRICE_ID or metadata.get("trial_days") not in {None, "0", 0}:
        raise GrowthAgentError("PRICE_MISMATCH", "Payment price does not match the approved live price", http_status=409)
    subscription = session.get("subscription") if isinstance(session.get("subscription"), dict) else {}
    if subscription.get("trial_end") or subscription.get("trial_start"):
        raise GrowthAgentError("TRIAL_REJECTED", "The Growth subscription has no trial", http_status=409)
    amount = session.get("amount_total")
    if type(amount) is not int or amount != PROPOSED_AMOUNT_CENTS or session.get("currency") not in {None, "usd"}:
        raise GrowthAgentError("AMOUNT_MISMATCH", "Payment amount must be $79.00", http_status=409)
    if session.get("mode") != "subscription":
        raise GrowthAgentError("VALIDATION", "Growth checkout must be a subscription", http_status=422)
    if session.get("payment_status") == "paid":
        return "paid"
    return "failed"


def assess_checkout_session(session: dict[str, Any], *, organization_id: str) -> str:
    """Return paid or failed. Live sessions must use the approved Growth price."""
    if not isinstance(session, dict):
        raise GrowthAgentError("LIVE_PAYMENT_REJECTED", "Live Growth payments are not accepted", http_status=409)
    if session.get("livemode") is True:
        return _assess_live_session(session, organization_id=organization_id)
    if session.get("livemode") is not False:
        raise GrowthAgentError("LIVE_PAYMENT_REJECTED", "Live Growth payments are not accepted", http_status=409)
    if not str(session.get("id") or "").startswith("cs_test_"):
        raise GrowthAgentError("LIVE_PAYMENT_REJECTED", "Growth checkout must be a test session", http_status=409)
    metadata = session.get("metadata") if isinstance(session.get("metadata"), dict) else {}
    if metadata.get("nova_product") != GROWTH_PRODUCT or metadata.get("nova_growth_package") != SUPERVISED_PACKAGE:
        raise GrowthAgentError("PRODUCT_MISMATCH", "Payment is not for the Growth subscription", http_status=409)
    if metadata.get("organization_id") != organization_id:
        raise CrossTenantError("Payment belongs to a different organization")
    if metadata.get("trial_days") not in {None, "0", 0}:
        raise GrowthAgentError("TRIAL_REJECTED", "The Growth subscription has no trial", http_status=409)
    subscription = session.get("subscription") if isinstance(session.get("subscription"), dict) else {}
    if subscription.get("trial_end") or subscription.get("trial_start"):
        raise GrowthAgentError("TRIAL_REJECTED", "The Growth subscription has no trial", http_status=409)
    price = approved_test_price_id() or str(metadata.get("stripe_price_id") or "")
    if price and metadata.get("stripe_price_id") not in {None, "", price}:
        raise GrowthAgentError("PRICE_MISMATCH", "Payment price does not match the approved test price", http_status=409)
    amount = session.get("amount_total")
    if type(amount) is not int or amount != PROPOSED_AMOUNT_CENTS or session.get("currency") not in {None, "usd"}:
        raise GrowthAgentError("AMOUNT_MISMATCH", "Payment amount must be $79.00", http_status=409)
    if session.get("mode") != "subscription":
        raise GrowthAgentError("VALIDATION", "Growth checkout must be a subscription", http_status=422)
    if session.get("payment_status") == "paid":
        return "paid"
    return "failed"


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

    def public_row(self, row: GaCustomerSubscription, *, duplicate: bool) -> dict[str, Any]:
        payload = row.payload_json or {}
        live = row.livemode is True and row.stripe_price_id == LIVE_PRICE_ID
        paid = row.paid is True and (row.livemode is False or live)
        return {
            "package": row.package,
            "product": row.product,
            "status": row.status,
            "checkout_id": row.id,
            "duplicate": duplicate,
            "charge": False,
            "paid": paid,
            "stripe_called": row.stripe_called is True,
            "livemode": live,
            "amount_cents": PROPOSED_AMOUNT_CENTS,
            "currency": "usd",
            "interval": "month",
            "trial_days": 0,
            "pricing_status": "approved_live" if live else PRICING_STATUS,
            "proposed_monthly_price_usd": 79,
            "monthly_price_usd": 79,
            "stripe_price_id": LIVE_PRICE_ID if live else None,
            "sales_enabled": growth_sales_enabled(),
            "external_messaging": False,
            "url": payload.get("url") if row.status in {"prepared", "open"} and row.paid is not True else None,
        }

    def prepare_checkout(self, organization_id: str | None, actor_user_id: str, email: str = "") -> dict[str, Any]:
        org = self._org(organization_id)
        current = self.latest(org)
        if current is not None and current.status == "active" and current.paid is True:
            return self.public_row(current, duplicate=True)
        if current is not None and current.status in {"prepared", "open"} and current.paid is not True:
            if test_checkout_allowed() and not (current.payload_json or {}).get("url"):
                created = self._create_test_session(checkout_payload(organization_id=org, email=email), current.id)
                current.stripe_called = True
                current.status = "open"
                current.stripe_checkout_session_id = created["id"]
                current.payload_json = {
                    **(current.payload_json or {}),
                    "url": created["url"],
                    "stripe_checkout_session_id": created["id"],
                }
                self.db.commit()
            elif authenticated_live_checkout_allowed() and not (current.payload_json or {}).get("url"):
                created = self._create_live_session(live_checkout_payload(organization_id=org, email=email), current.id)
                current.stripe_called = True
                current.status = "open"
                current.livemode = True
                current.stripe_price_id = LIVE_PRICE_ID
                current.stripe_checkout_session_id = created["id"]
                current.payload_json = {
                    **(current.payload_json or {}),
                    "url": created["url"],
                    "stripe_checkout_session_id": created["id"],
                    "stripe_price_id": LIVE_PRICE_ID,
                }
                self.db.commit()
            return self.public_row(current, duplicate=True)
        payload = checkout_payload(organization_id=org, email=email)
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
            stripe_price_id=approved_test_price_id() or None,
            stripe_called=False,
            charge=False,
            paid=False,
            livemode=False,
            payload_json={"mode": "subscription", "amount_cents": PROPOSED_AMOUNT_CENTS, "product": GROWTH_PRODUCT},
        )
        self.db.add(row)
        self.db.flush()
        if test_checkout_allowed():
            created = self._create_test_session(payload, row.id)
            row.stripe_called = True
            row.status = "open"
            row.stripe_checkout_session_id = created["id"]
            row.payload_json = {
                **row.payload_json,
                "url": created["url"],
                "stripe_checkout_session_id": created["id"],
                "stripe_price_id": approved_test_price_id(),
            }
        elif authenticated_live_checkout_allowed():
            created = self._create_live_session(live_checkout_payload(organization_id=org, email=email), row.id)
            row.stripe_called = True
            row.status = "open"
            row.livemode = True
            row.stripe_price_id = LIVE_PRICE_ID
            row.stripe_checkout_session_id = created["id"]
            row.payload_json = {
                **row.payload_json,
                "url": created["url"],
                "stripe_checkout_session_id": created["id"],
                "stripe_price_id": LIVE_PRICE_ID,
            }
        self.db.commit()
        return self.public_row(row, duplicate=False)

    def _create_test_session(self, payload: dict[str, Any], checkout_id: str) -> dict[str, str]:
        secret = stripe_secret_key()
        if not secret.startswith(("sk_test_", "rk_test_")) or is_live_stripe_key(secret):
            raise GrowthAgentError("CHECKOUT_UNAVAILABLE", "Growth test checkout is not configured", http_status=503)
        try:
            import stripe
            client = stripe.StripeClient(secret)
            created = client.v1.checkout.sessions.create(
                payload,
                {"idempotency_key": f"growth-{checkout_id}"},
            )
        except GrowthAgentError:
            raise
        except Exception as exc:
            raise GrowthAgentError(
                "CHECKOUT_UNAVAILABLE",
                sanitize_stripe_error(exc),
                http_status=503,
            ) from exc
        session_id = str(getattr(created, "id", "") or "")
        url = str(getattr(created, "url", "") or "")
        if not session_id.startswith("cs_test_") or "checkout.stripe.com" not in url:
            raise GrowthAgentError("CHECKOUT_UNAVAILABLE", "Stripe did not return a test checkout", http_status=503)
        return {"id": session_id, "url": url}

    def _create_live_session(self, payload: dict[str, Any], checkout_id: str) -> dict[str, str]:
        secret = growth_live_secret()
        if not secret:
            raise GrowthAgentError("CHECKOUT_UNAVAILABLE", "Growth live checkout is not configured", http_status=503)
        try:
            import stripe
            client = stripe.StripeClient(secret)
            created = client.v1.checkout.sessions.create(
                payload,
                {"idempotency_key": f"growth-live-{checkout_id}"},
            )
        except Exception as exc:
            raise GrowthAgentError(
                "CHECKOUT_UNAVAILABLE",
                sanitize_stripe_error(exc),
                http_status=503,
            ) from exc
        session_id = str(getattr(created, "id", "") or "")
        url = str(getattr(created, "url", "") or "")
        if not session_id.startswith("cs_live_") or "checkout.stripe.com" not in url:
            raise GrowthAgentError("CHECKOUT_UNAVAILABLE", "Stripe did not return the approved live checkout", http_status=503)
        return {"id": session_id, "url": url}

    def activate(self, organization_id: str | None, actor_user_id: str) -> dict[str, Any]:
        del actor_user_id
        self._org(organization_id)
        raise GrowthAgentError(
            "PAYMENT_REQUIRED",
            "The Growth workspace opens after the $79 test subscription is paid",
            http_status=409,
        )

    def confirm_checkout(self, organization_id: str | None, session_id: str, actor_user_id: str) -> dict[str, Any]:
        org = self._org(organization_id)
        if str(session_id or "").startswith("cs_live_"):
            session = self._retrieve_live_session(session_id)
            return self.apply_checkout_session(org, session, actor_user_id=actor_user_id, event_id=f"confirm:{session_id}")
        if not str(session_id or "").startswith("cs_test_"):
            raise GrowthAgentError("LIVE_PAYMENT_REJECTED", "Only a test checkout can be confirmed", http_status=409)
        session = self._retrieve_test_session(session_id)
        return self.apply_checkout_session(org, session, actor_user_id=actor_user_id, event_id=f"confirm:{session_id}")

    def _retrieve_test_session(self, session_id: str) -> dict[str, Any]:
        secret = stripe_secret_key()
        if not test_checkout_allowed():
            raise GrowthAgentError("CHECKOUT_UNAVAILABLE", "Growth test checkout is not configured", http_status=503)
        try:
            import stripe
            client = stripe.StripeClient(secret)
            created = client.v1.checkout.sessions.retrieve(session_id, {"expand": ["subscription"]})
            payload = created.to_dict() if hasattr(created, "to_dict") else dict(created)
        except Exception as exc:
            raise GrowthAgentError("CHECKOUT_UNAVAILABLE", sanitize_stripe_error(exc), http_status=503) from exc
        if not isinstance(payload, dict):
            raise GrowthAgentError("CHECKOUT_UNAVAILABLE", "Stripe checkout could not be read", http_status=503)
        return payload

    def _retrieve_live_session(self, session_id: str) -> dict[str, Any]:
        secret = growth_live_secret()
        if not authenticated_live_checkout_allowed():
            raise GrowthAgentError("CHECKOUT_UNAVAILABLE", "Growth live checkout is not configured", http_status=503)
        try:
            import stripe
            client = stripe.StripeClient(secret)
            created = client.v1.checkout.sessions.retrieve(session_id, {"expand": ["subscription"]})
            payload = created.to_dict() if hasattr(created, "to_dict") else dict(created)
        except Exception as exc:
            raise GrowthAgentError("CHECKOUT_UNAVAILABLE", sanitize_stripe_error(exc), http_status=503) from exc
        if not isinstance(payload, dict):
            raise GrowthAgentError("CHECKOUT_UNAVAILABLE", "Stripe checkout could not be read", http_status=503)
        return payload

    def apply_checkout_session(
        self,
        organization_id: str,
        session: dict[str, Any],
        *,
        actor_user_id: str,
        event_id: str,
    ) -> dict[str, Any]:
        org = self._org(organization_id)
        outcome = assess_checkout_session(session, organization_id=org)
        if self._event_seen(event_id):
            current = self._row_for_session(str(session.get("id") or "")) or self.latest(org)
            if current is None:
                raise GrowthAgentError("NOT_FOUND", "Checkout was not found", http_status=404)
            return self.public_row(current, duplicate=True)
        row = self._row_for_session(str(session.get("id") or "")) or self.latest(org)
        if row is None or row.organization_id != org:
            raise GrowthAgentError("NOT_FOUND", "Checkout was not found", http_status=404)
        if outcome == "paid":
            row.status = "active"
            row.paid = True
        else:
            row.status = "payment_failed"
            row.paid = False
        row.livemode = session.get("livemode") is True
        if row.livemode:
            row.stripe_price_id = LIVE_PRICE_ID
        row.charge = False
        row.stripe_called = True
        row.actor_user_id = str(actor_user_id or row.actor_user_id or "")[:36]
        row.stripe_checkout_session_id = str(session.get("id") or "")[:128]
        customer = session.get("customer")
        subscription = session.get("subscription")
        if isinstance(customer, dict):
            customer = customer.get("id")
        if isinstance(subscription, dict):
            row.stripe_subscription_id = str(subscription.get("id") or "")[:128] or None
            customer = customer or subscription.get("customer")
        elif subscription:
            row.stripe_subscription_id = str(subscription)[:128]
        if customer:
            row.stripe_customer_id = str(customer)[:64]
        self._remember_event(event_id, "checkout.session.completed", org, outcome)
        self.db.commit()
        return self.public_row(row, duplicate=False)

    def _recognized_live_growth(self, event_type: str, obj: dict[str, Any]) -> bool:
        metadata = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        if metadata.get("nova_product") not in {None, "", GROWTH_PRODUCT}:
            return False
        if metadata.get("nova_product") == GROWTH_PRODUCT or metadata.get("stripe_price_id") == LIVE_PRICE_ID:
            return metadata.get("stripe_price_id") in {None, "", LIVE_PRICE_ID}
        lines = obj.get("lines") if isinstance(obj.get("lines"), dict) else {}
        for line in lines.get("data") or []:
            if not isinstance(line, dict):
                continue
            price = line.get("price")
            price_id = price.get("id") if isinstance(price, dict) else price
            if price_id == LIVE_PRICE_ID:
                return True
        subscription_id = str(obj.get("subscription") or (obj.get("id") if event_type == "customer.subscription.deleted" else "") or "")
        if subscription_id.startswith("sub_"):
            row = self._row_for_subscription(subscription_id)
            if row is not None and row.product == GROWTH_PRODUCT:
                return True
        customer_id = str(obj.get("customer") or "")
        if event_type == "charge.refunded" and customer_id.startswith("cus_"):
            row = self._row_for_customer(customer_id)
            return row is not None and row.product == GROWTH_PRODUCT
        return False

    def apply_webhook(self, event: dict[str, Any]) -> dict[str, Any]:
        event_id = str(event.get("id") or "").strip()
        event_type = str(event.get("type") or "")
        if not event_id.startswith("evt_"):
            raise GrowthAgentError("WEBHOOK_INVALID", "Webhook event id is required", http_status=400)
        if self._event_seen(event_id):
            return {"duplicate": True, "result": "ignored", "charge": False}
        obj = event.get("data", {}).get("object", {}) if isinstance(event.get("data"), dict) else {}
        if not isinstance(obj, dict):
            obj = {}
        live = event.get("livemode") is True or obj.get("livemode") is True
        if live and not self._recognized_live_growth(event_type, obj):
            raise GrowthAgentError("LIVE_PAYMENT_REJECTED", "Unrelated live events cannot grant Growth access", http_status=409)
        result = "ignored"
        org = str((obj.get("metadata") or {}).get("organization_id") or "") if isinstance(obj.get("metadata"), dict) else ""
        row = None
        if event_type == "checkout.session.completed":
            if not org:
                raise GrowthAgentError("PRODUCT_MISMATCH", "Growth checkout organization is missing", http_status=409)
            applied = self.apply_checkout_session(org, obj, actor_user_id="webhook", event_id=event_id)
            return {"duplicate": applied["duplicate"], "result": applied["status"], "charge": False, "paid": applied["paid"]}
        if event_type == "invoice.paid":
            row = self._row_for_subscription(str(obj.get("subscription") or ""))
            amount = obj.get("amount_paid")
            if row is not None and row.product == GROWTH_PRODUCT and type(amount) is int and amount == PROPOSED_AMOUNT_CENTS:
                row.status = "active"
                row.paid = True
                if live:
                    row.livemode = True
                    row.stripe_price_id = LIVE_PRICE_ID
                result = "renewed"
                org = row.organization_id
        elif event_type == "invoice.payment_failed":
            row = self._row_for_subscription(str(obj.get("subscription") or ""))
            if row is not None and row.product == GROWTH_PRODUCT:
                row.status = "payment_failed"
                row.paid = False
                result = "payment_failed"
                org = row.organization_id
        elif event_type == "customer.subscription.deleted":
            row = self._row_for_subscription(str(obj.get("id") or ""))
            metadata = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
            if row is not None and row.product == GROWTH_PRODUCT and metadata.get("nova_product") in {None, "", GROWTH_PRODUCT}:
                row.status = "canceled"
                row.paid = False
                result = "canceled"
                org = row.organization_id
        elif event_type == "charge.refunded":
            row = self._row_for_customer(str(obj.get("customer") or ""))
            amount = obj.get("amount_refunded")
            if (
                row is not None
                and row.product == GROWTH_PRODUCT
                and obj.get("refunded") is True
                and type(amount) is int
                and amount >= PROPOSED_AMOUNT_CENTS
            ):
                row.status = "refunded"
                row.paid = False
                result = "refunded"
                org = row.organization_id
        self._remember_event(event_id, event_type or "unknown", org or None, result)
        self.db.commit()
        return {"duplicate": False, "result": result, "charge": False}

    def cancel(self, organization_id: str | None, actor_user_id: str) -> dict[str, Any]:
        org = self._org(organization_id)
        current = self.latest(org)
        if current is None:
            raise GrowthAgentError("NOT_FOUND", "No supervised subscription is open", http_status=404)
        if current.status in {"canceled", "refunded"}:
            return self.public_row(current, duplicate=True)
        self._cancel_test_subscription(current)
        current.status = "canceled"
        current.paid = False
        current.actor_user_id = str(actor_user_id or "")[:36]
        self.db.commit()
        return self.public_row(current, duplicate=False)

    def _cancel_test_subscription(self, row: GaCustomerSubscription) -> None:
        subscription_id = row.stripe_subscription_id or ""
        if not subscription_id.startswith("sub_"):
            return
        if not test_checkout_allowed():
            return
        secret = stripe_secret_key()
        try:
            import stripe
            client = stripe.StripeClient(secret)
            client.v1.subscriptions.cancel(subscription_id)
        except Exception as exc:
            raise GrowthAgentError("CANCEL_UNAVAILABLE", sanitize_stripe_error(exc), http_status=503) from exc

    def verify_webhook(self, payload: bytes, signature: str | None) -> dict[str, Any]:
        secret = (os.getenv("STRIPE_GROWTH_WEBHOOK_SECRET") or "").strip()
        if os.getenv("APP_ENV") == "production":
            live_secret = (os.getenv("STRIPE_GROWTH_LIVE_WEBHOOK_SECRET") or "").strip()
            if live_secret.startswith("whsec_"):
                secret = live_secret
        if not secret.startswith("whsec_") or not signature:
            raise GrowthAgentError("WEBHOOK_INVALID", "Growth webhook signature is required", http_status=400)
        try:
            import stripe
            event = stripe.Webhook.construct_event(payload, signature, secret)
        except Exception as exc:
            raise GrowthAgentError("WEBHOOK_INVALID", "Growth webhook signature was rejected", http_status=400) from exc
        rendered = event.to_dict() if hasattr(event, "to_dict") else event
        if not isinstance(rendered, dict):
            raise GrowthAgentError("WEBHOOK_INVALID", "Growth webhook payload was rejected", http_status=400)
        return rendered

    def _event_seen(self, event_id: str) -> bool:
        return (
            self.db.query(GaGrowthPaymentEvent)
            .filter_by(stripe_event_id=event_id)
            .one_or_none()
            is not None
        )

    def _remember_event(self, event_id: str, event_type: str, organization_id: str | None, result: str) -> None:
        self.db.add(
            GaGrowthPaymentEvent(
                id=uuid4().hex,
                stripe_event_id=event_id[:128],
                event_type=event_type[:80],
                organization_id=(organization_id or None),
                result=result[:40],
            )
        )
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise GrowthAgentError("DUPLICATE_EVENT", "Payment event was already processed", http_status=409) from exc

    def _row_for_session(self, session_id: str) -> GaCustomerSubscription | None:
        if not session_id:
            return None
        return (
            self.db.query(GaCustomerSubscription)
            .filter_by(stripe_checkout_session_id=session_id, package=SUPERVISED_PACKAGE)
            .one_or_none()
        )

    def _row_for_subscription(self, subscription_id: str) -> GaCustomerSubscription | None:
        if not subscription_id.startswith("sub_"):
            return None
        return (
            self.db.query(GaCustomerSubscription)
            .filter_by(stripe_subscription_id=subscription_id, product=GROWTH_PRODUCT)
            .order_by(GaCustomerSubscription.created_at.desc())
            .first()
        )

    def _row_for_customer(self, customer_id: str) -> GaCustomerSubscription | None:
        if not customer_id.startswith("cus_"):
            return None
        rows = (
            self.db.query(GaCustomerSubscription)
            .filter_by(stripe_customer_id=customer_id, product=GROWTH_PRODUCT)
            .order_by(GaCustomerSubscription.created_at.desc())
            .all()
        )
        for row in rows:
            if row.status == "active" and row.paid is True:
                return row
        return rows[0] if rows else None
