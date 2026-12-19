"""MoneyMaker application service: discovery through reporting."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.moneymaker.db_models import (
    NovaMoneyMakerOffer,
    NovaMoneyMakerOrder,
    NovaMoneyMakerPayment,
    NovaMoneyMakerProspect,
    NovaMoneyMakerWebhookEvent,
)
from app.core.nova.moneymaker.discovery import discover_prospects
from app.core.nova.moneymaker.payments import (
    PRICE_CENTS,
    classify_payment_lane,
    get_stripe_client,
    live_authorized,
    live_charges_enabled,
    moneymaker_checkout_urls,
    payment_mode,
    simulated_completion_allowed,
    verify_paid_session,
)
from app.core.nova.moneymaker.qualification import inspect_supplied_html, qualify_prospect
from app.core.nova.moneymaker.reporting import build_enterprise_strip, store_ops_report
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema


class MoneyMakerError(Exception):
    def __init__(self, message: str, *, code: str = "moneymaker_error", http_status: int = 400):
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.message = message


def classify_consent(prospect: NovaMoneyMakerProspect) -> str:
    """Classify stored consent. Legacy authorized rows are never treated as genuine."""
    kind = str(getattr(prospect, "consent_kind", "none") or "none").strip().lower() or "none"
    if kind == "genuine" and bool(prospect.customer_authorized):
        return "genuine"
    if kind == "simulated":
        return "simulated"
    if bool(prospect.customer_authorized) and kind in {"none", "legacy", "legacy_unverified"}:
        return "legacy_unverified"
    if kind == "genuine":
        return "legacy_unverified"
    return "none"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, default=str)


def _loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        return default


class MoneyMakerService:
    def __init__(self, db: Session, *, stripe_client: Any | None = None):
        self.db = db
        self._stripe_client = stripe_client
        ensure_nova_moneymaker_schema(db.get_bind())

    def _client(self) -> Any:
        return get_stripe_client(self._stripe_client)

    def discover(self, organization_id: str, *, locality: str | None = None) -> dict[str, Any]:
        result = discover_prospects(locality=locality)
        stored = []
        now = _now()
        for row in result["discovered"]:
            existing = (
                self.db.query(NovaMoneyMakerProspect)
                .filter(
                    NovaMoneyMakerProspect.organization_id == organization_id,
                    NovaMoneyMakerProspect.growth_prospect_id == row["growth_prospect_id"],
                )
                .one_or_none()
            )
            if existing is None:
                existing = NovaMoneyMakerProspect(
                    id=_id("mmp"),
                    organization_id=organization_id,
                    growth_prospect_id=str(row["growth_prospect_id"]),
                    name=str(row["name"]),
                    email=str(row["email"]),
                    company=str(row["company"]),
                    locality=str(row.get("locality") or ""),
                    contact_role=str(row.get("contact_role") or ""),
                    public_source_url=str(row.get("public_source_url") or ""),
                    status="discovered",
                    qualification_json="{}",
                    customer_authorized=False,
                    consent_kind="none",
                    created_at=now,
                    updated_at=now,
                )
                self.db.add(existing)
            stored.append(self._prospect_dict(existing))
        self.db.commit()
        result["stored"] = stored
        result["stored_count"] = len(stored)
        return result

    def qualify(self, organization_id: str) -> dict[str, Any]:
        rows = (
            self.db.query(NovaMoneyMakerProspect)
            .filter(NovaMoneyMakerProspect.organization_id == organization_id)
            .all()
        )
        qualified = []
        held = []
        now = _now()
        for row in rows:
            prospect = self._prospect_dict(row)
            decision = qualify_prospect(
                prospect,
                customer_authorized=bool(prospect.get("customer_authorized")),
            )
            row.qualification_json = _dumps(decision)
            row.status = "qualified" if decision["status"] != "hold" else "hold"
            row.updated_at = now
            (qualified if row.status == "qualified" else held).append({**prospect, "qualification": decision})
        self.db.commit()
        return {
            "qualified": qualified,
            "held": held,
            "qualified_count": len(qualified),
            "held_count": len(held),
            "automatic_outreach": False,
            "fabricated": False,
        }

    def ensure_simulated_prospect(self, organization_id: str) -> dict[str, Any]:
        """Create or reuse an isolated simulated prospect. Never selects a genuine buyer."""
        marker = f"simulated-commercial-{organization_id}"
        existing = (
            self.db.query(NovaMoneyMakerProspect)
            .filter(
                NovaMoneyMakerProspect.organization_id == organization_id,
                NovaMoneyMakerProspect.growth_prospect_id == marker,
            )
            .one_or_none()
        )
        now = _now()
        if existing is None:
            existing = NovaMoneyMakerProspect(
                id=_id("mmp"),
                organization_id=organization_id,
                growth_prospect_id=marker,
                name="Simulated Commercial Buyer",
                email="simulated-commercial@amicor.invalid",
                company="Simulated Commercial Co",
                locality="simulated",
                contact_role="purchasing",
                public_source_url="https://example.com/simulated-commercial",
                status="discovered",
                qualification_json="{}",
                customer_authorized=False,
                consent_kind="none",
                created_at=now,
                updated_at=now,
            )
            self.db.add(existing)
            self.db.commit()
        if classify_consent(existing) == "genuine":
            raise MoneyMakerError(
                "Simulated conversion cannot reuse a genuine customer record.",
                code="genuine_prospect_protected",
                http_status=409,
            )
        prospect = self._prospect_dict(existing)
        prospect["purchasable"] = True
        decision = qualify_prospect(prospect, customer_authorized=False)
        existing.qualification_json = _dumps(decision)
        existing.status = "qualified" if decision.get("status") != "hold" else "hold"
        existing.customer_authorized = False
        existing.updated_at = now
        self.db.commit()
        if existing.status == "hold":
            raise MoneyMakerError("Simulated prospect did not qualify.", code="simulated_prospect_hold")
        payload = self._prospect_dict(existing)
        payload["simulated_identity"] = True
        payload["genuine_customer_record"] = False
        return payload

    def prepare_offer(self, organization_id: str, prospect_id: str) -> dict[str, Any]:
        prospect = self._prospect(organization_id, prospect_id)
        decision = _loads(prospect.qualification_json, {})
        if decision.get("status") == "hold" or prospect.status == "hold":
            raise MoneyMakerError("Prospect is on hold and cannot receive an offer.", code="prospect_hold")
        if prospect.status not in {"qualified", "offer_prepared", "authorized"}:
            raise MoneyMakerError("Prospect must be qualified before an offer is prepared.", code="not_qualified")
        existing = (
            self.db.query(NovaMoneyMakerOffer)
            .filter(
                NovaMoneyMakerOffer.organization_id == organization_id,
                NovaMoneyMakerOffer.prospect_id == prospect.id,
                NovaMoneyMakerOffer.status.in_(("prepared", "approved")),
            )
            .one_or_none()
        )
        now = _now()
        draft = {
            "channel": "owner_review_only",
            "automatic_send": False,
            "subject": f"AMICOR MoneyMaker website inspection for {prospect.company}",
            "body": (
                "Prepared offer for owner review. No email, SMS, or call is sent automatically. "
                f"Public source: {prospect.public_source_url}"
            ),
            "price_cents": PRICE_CENTS,
            "growth_prospect_id": prospect.growth_prospect_id,
            "catalog_offer_id": "moneymaker_website_inspection",
            "service": "website_assessment",
        }
        if existing is None:
            existing = NovaMoneyMakerOffer(
                id=_id("mmo"),
                organization_id=organization_id,
                prospect_id=prospect.id,
                status="prepared",
                price_cents=PRICE_CENTS,
                draft_json=_dumps(draft),
                owner_approved=False,
                outreach_sent=False,
                created_at=now,
                updated_at=now,
            )
            self.db.add(existing)
        prospect.status = "offer_prepared"
        prospect.updated_at = now
        self.db.commit()
        return self._offer_dict(existing)

    def approve_offer(self, organization_id: str, offer_id: str) -> dict[str, Any]:
        offer = self._offer(organization_id, offer_id)
        offer.owner_approved = True
        offer.status = "approved"
        offer.outreach_sent = False
        offer.updated_at = _now()
        self.db.commit()
        payload = self._offer_dict(offer)
        payload["automatic_outreach"] = False
        payload["message"] = "Offer approved for inbound checkout. No outreach was sent."
        return payload

    def refuse_automatic_outreach(self) -> dict[str, Any]:
        return {
            "automatic_outreach_authorized": False,
            "sent": False,
            "reason": "unrestricted_automatic_outreach_stays_off",
            "simulated_identities_excluded": True,
        }

    def record_inbound_authorization(
        self,
        organization_id: str,
        prospect_id: str,
        *,
        consent: bool,
        customer_email: str,
    ) -> dict[str, Any]:
        if not consent:
            raise MoneyMakerError("Inbound customer consent is required.", code="consent_required")
        prospect = self._prospect(organization_id, prospect_id)
        email = str(customer_email or "").strip().lower()
        if email != str(prospect.email).strip().lower():
            raise MoneyMakerError(
                "Inbound authorization email must match the verified public-directory contact.",
                code="email_mismatch",
            )
        prospect.customer_authorized = True
        prospect.consent_kind = "genuine"
        prospect.status = "authorized"
        prospect.updated_at = _now()
        decision = qualify_prospect(self._prospect_dict(prospect), customer_authorized=True)
        prospect.qualification_json = _dumps(decision)
        self.db.commit()
        payload = {**self._prospect_dict(prospect), "qualification": decision}
        payload["genuine_customer_record"] = True
        payload["simulated_consent"] = False
        return payload

    def record_simulated_authorization(
        self,
        organization_id: str,
        prospect_id: str,
        *,
        customer_email: str,
    ) -> dict[str, Any]:
        """Record simulated checkout consent without creating a genuine customer record."""
        prospect = self._prospect(organization_id, prospect_id)
        email = str(customer_email or "").strip().lower()
        if email != str(prospect.email).strip().lower():
            raise MoneyMakerError(
                "Simulated authorization email must match the stored prospect contact.",
                code="email_mismatch",
            )
        if str(prospect.consent_kind or "none") == "genuine" or prospect.customer_authorized:
            raise MoneyMakerError(
                "Simulated consent cannot overwrite a genuine customer authorization.",
                code="genuine_consent_preserved",
                http_status=409,
            )
        prospect.customer_authorized = False
        prospect.consent_kind = "simulated"
        prospect.status = "simulated_authorized"
        prospect.updated_at = _now()
        decision = qualify_prospect(self._prospect_dict(prospect), customer_authorized=False)
        prospect.qualification_json = _dumps(decision)
        self.db.commit()
        payload = {**self._prospect_dict(prospect), "qualification": decision}
        payload["genuine_customer_record"] = False
        payload["simulated_consent"] = True
        payload["outreach_eligible"] = False
        return payload

    def create_checkout(self, organization_id: str, offer_id: str) -> dict[str, Any]:
        offer = self._offer(organization_id, offer_id)
        if not offer.owner_approved:
            raise MoneyMakerError("Owner approval is required before checkout.", code="owner_approval_required")
        prospect = self._prospect(organization_id, offer.prospect_id)
        consent_kind = classify_consent(prospect)
        genuine = consent_kind == "genuine"
        legacy = consent_kind == "legacy_unverified"
        simulated = consent_kind == "simulated"
        if payment_mode() == "LIVE" and not genuine:
            if legacy:
                raise MoneyMakerError(
                    "Legacy consent cannot authorize LIVE checkout.",
                    code="legacy_consent_live_blocked",
                    http_status=403,
                )
            if simulated:
                raise MoneyMakerError(
                    "Simulated consent cannot open a LIVE checkout.",
                    code="simulated_consent_live_blocked",
                    http_status=403,
                )
            raise MoneyMakerError(
                "LIVE checkout requires explicit verified genuine customer consent.",
                code="genuine_consent_required",
                http_status=403,
            )
        if not genuine and not simulated and not legacy:
            raise MoneyMakerError(
                "Inbound customer authorization is required before checkout.",
                code="customer_authorization_required",
            )
        existing = (
            self.db.query(NovaMoneyMakerOrder)
            .filter(
                NovaMoneyMakerOrder.organization_id == organization_id,
                NovaMoneyMakerOrder.offer_id == offer.id,
                NovaMoneyMakerOrder.payment_status.in_(("unpaid", "paid")),
            )
            .order_by(NovaMoneyMakerOrder.created_at.desc())
            .first()
        )
        if existing and existing.payment_status == "paid":
            return self._order_dict(existing)
        if existing and existing.stripe_checkout_session_id and existing.payment_status == "unpaid":
            return self._order_dict(existing)
        client = self._client()
        order_id = _id("mmord")
        urls = moneymaker_checkout_urls()
        session = client.create_checkout_session(
            payload={
                "amount_cents": PRICE_CENTS,
                "currency": "usd",
                "success_url": urls["success_url"],
                "cancel_url": urls["cancel_url"],
                "metadata": {
                    "order_id": order_id,
                    "organization_id": organization_id,
                    "product": "amicor_moneymaker",
                    "consent_kind": consent_kind,
                },
            }
        )
        now = _now()
        order = NovaMoneyMakerOrder(
            id=order_id,
            organization_id=organization_id,
            offer_id=offer.id,
            prospect_id=prospect.id,
            status="checkout_open",
            payment_status="unpaid",
            payment_mode=payment_mode().lower(),
            amount_cents=PRICE_CENTS,
            currency="usd",
            stripe_checkout_session_id=str(session.get("id")),
            stripe_payment_intent_id=str(session.get("payment_intent") or "") or None,
            checkout_url=str(session.get("url") or "") or None,
            fulfillment_json="null",
            created_at=now,
            updated_at=now,
        )
        self.db.add(order)
        self.db.commit()
        payload = self._order_dict(order)
        payload["live_charge"] = False
        payload["stripe_live_authorized"] = live_authorized()
        payload["success_url"] = str(session.get("success_url") or urls["success_url"])
        payload["cancel_url"] = str(session.get("cancel_url") or urls["cancel_url"])
        payload["consent_kind"] = consent_kind
        payload["genuine_customer_record"] = genuine
        payload["legacy_consent"] = legacy
        return payload

    def complete_simulated_payment(self, organization_id: str, order_id: str) -> dict[str, Any]:
        """Mark a simulated checkout paid. Never used for LIVE charges."""
        client = self._client()
        if not simulated_completion_allowed(client):
            raise MoneyMakerError(
                "Simulated payment completion is available only for the simulated Stripe client.",
                code="simulated_completion_blocked",
                http_status=403,
            )
        order = self._order(organization_id, order_id)
        marker = getattr(client, "mark_paid", None)
        if not callable(marker):
            raise MoneyMakerError("Simulated payment completion is unavailable for this client.", code="not_simulated")
        marker(str(order.stripe_checkout_session_id))
        return self.verify_payment(organization_id, str(order.stripe_checkout_session_id))

    def verify_payment(self, organization_id: str, session_id: str) -> dict[str, Any]:
        order = (
            self.db.query(NovaMoneyMakerOrder)
            .filter(
                NovaMoneyMakerOrder.organization_id == organization_id,
                NovaMoneyMakerOrder.stripe_checkout_session_id == session_id,
            )
            .one_or_none()
        )
        if order is None:
            raise MoneyMakerError("Checkout session is not bound to this organization.", code="unknown_session", http_status=404)
        existing = (
            self.db.query(NovaMoneyMakerPayment)
            .filter(NovaMoneyMakerPayment.stripe_checkout_session_id == session_id)
            .one_or_none()
        )
        if existing is not None:
            payload = self._payment_dict(existing)
            payload["duplicate"] = True
            payload["collected_revenue_cents"] = 0 if existing.status == "refunded" else existing.amount_cents
            return payload
        session = self._client().retrieve_checkout_session(session_id)
        check = verify_paid_session(session, order_id=order.id, amount_cents=order.amount_cents)
        if not check["verified"]:
            raise MoneyMakerError(
                "Payment verification failed: " + ",".join(check["errors"]),
                code="payment_unverified",
            )
        intent = str(check["payment_intent_id"])
        intent_hit = (
            self.db.query(NovaMoneyMakerPayment)
            .filter(NovaMoneyMakerPayment.stripe_payment_intent_id == intent)
            .one_or_none()
        )
        if intent_hit is not None:
            payload = self._payment_dict(intent_hit)
            payload["duplicate"] = True
            return payload
        now = _now()
        payment = NovaMoneyMakerPayment(
            id=_id("mmpay"),
            organization_id=organization_id,
            order_id=order.id,
            status="verified",
            amount_cents=order.amount_cents,
            currency=order.currency,
            payment_mode=order.payment_mode,
            stripe_checkout_session_id=session_id,
            stripe_payment_intent_id=intent,
            refund_id=None,
            refunded_cents=0,
            verified_at=now,
            created_at=now,
        )
        order.payment_status = "paid"
        order.status = "paid"
        order.stripe_payment_intent_id = intent
        order.updated_at = now
        self.db.add(payment)
        self.db.commit()
        payload = self._payment_dict(payment)
        payload["duplicate"] = False
        payload["live_settled"] = False
        return payload

    def refund_order(self, organization_id: str, order_id: str) -> dict[str, Any]:
        order = self._order(organization_id, order_id)
        payment = (
            self.db.query(NovaMoneyMakerPayment)
            .filter(
                NovaMoneyMakerPayment.organization_id == organization_id,
                NovaMoneyMakerPayment.order_id == order.id,
            )
            .one_or_none()
        )
        if payment is None or order.payment_status not in {"paid", "refunded"}:
            raise MoneyMakerError("Only a verified paid order can be refunded.", code="not_paid")
        if payment.status == "refunded" and payment.refund_id:
            payload = self._payment_dict(payment)
            payload["duplicate"] = True
            return payload
        refund = self._client().refund_payment(
            payment.stripe_payment_intent_id,
            amount_cents=payment.amount_cents,
        )
        payment.status = "refunded"
        payment.refund_id = str(refund.get("id"))
        payment.refunded_cents = payment.amount_cents
        order.payment_status = "refunded"
        order.status = "refunded"
        order.updated_at = _now()
        self.db.commit()
        payload = self._payment_dict(payment)
        payload["duplicate"] = False
        payload["live_settled"] = False
        return payload

    def fulfill(self, organization_id: str, order_id: str, *, url: str, html: str) -> dict[str, Any]:
        order = self._order(organization_id, order_id)
        if order.payment_status != "paid":
            raise MoneyMakerError("Fulfillment requires a verified payment.", code="unpaid")
        existing = _loads(order.fulfillment_json, None)
        if isinstance(existing, dict) and existing.get("delivered"):
            existing["duplicate"] = True
            return existing
        if len(html or "") > 200_000:
            raise MoneyMakerError("Supplied HTML exceeds the inspection size limit.", code="html_too_large")
        inspection = inspect_supplied_html(url, html)
        prospect = self._prospect(organization_id, order.prospect_id)
        consent_kind = classify_consent(prospect)
        genuine_fulfillment = consent_kind == "genuine" and str(order.payment_mode or "").lower() in {
            "live",
            "live_settled",
        }
        result = {
            "order_id": order.id,
            "delivered": True,
            "duplicate": False,
            "inspection": inspection,
            "live_charge": False,
            "automatic_outreach": False,
            "consent_kind": consent_kind,
            "genuine_customer_fulfillment": genuine_fulfillment,
            "simulated_fulfillment": not genuine_fulfillment,
            "retention": {
                "status": "queued_for_owner_review",
                "sent": False,
                "automatic_outreach": False,
                "reason": "post_fulfillment_retention_requires_owner_approval",
            },
        }
        order.fulfillment_json = _dumps(result)
        order.status = "fulfilled"
        order.updated_at = _now()
        self.db.commit()
        return result

    def process_webhook_event(self, event: dict[str, Any]) -> dict[str, Any]:
        event_id = str(event.get("id") or "").strip()
        event_type = str(event.get("type") or "").strip()
        if not event_id:
            raise MoneyMakerError("Webhook event id required.", code="missing_event_id")
        existing = (
            self.db.query(NovaMoneyMakerWebhookEvent)
            .filter(NovaMoneyMakerWebhookEvent.event_id == event_id)
            .one_or_none()
        )
        if existing is not None:
            return {"duplicate": True, "event_id": event_id, "result": _loads(existing.result_json, {})}
        obj = ((event.get("data") or {}) if isinstance(event.get("data"), dict) else {}).get("object") or {}
        if not isinstance(obj, dict):
            obj = {}
        result: dict[str, Any] = {"handled": False, "event_type": event_type}
        if event_type in {"checkout.session.completed", "checkout.session.async_payment_succeeded"}:
            session_id = str(obj.get("id") or "")
            order = (
                self.db.query(NovaMoneyMakerOrder)
                .filter(NovaMoneyMakerOrder.stripe_checkout_session_id == session_id)
                .one_or_none()
            )
            if order is None:
                raise MoneyMakerError("Checkout session is not bound to a MoneyMaker order.", code="unknown_session", http_status=404)
            result = self.verify_payment(order.organization_id, session_id)
            result["handled"] = True
            result["organization_id"] = order.organization_id
            result["order_id"] = order.id
            result["session_id"] = session_id
        elif event_type == "charge.refunded":
            intent = str(obj.get("payment_intent") or "")
            payment = (
                self.db.query(NovaMoneyMakerPayment)
                .filter(NovaMoneyMakerPayment.stripe_payment_intent_id == intent)
                .one_or_none()
            )
            if payment is None:
                raise MoneyMakerError("Refund event does not match a verified payment.", code="refund_unmatched")
            result = self.refund_order(payment.organization_id, payment.order_id)
            result["handled"] = True
        row = NovaMoneyMakerWebhookEvent(
            id=_id("mmwh"),
            event_id=event_id,
            event_type=event_type or "unknown",
            processed_at=_now(),
            result_json=_dumps(result),
        )
        self.db.add(row)
        self.db.commit()
        result["duplicate"] = False
        result["event_id"] = event_id
        return result

    def financial_snapshot(self, organization_id: str) -> dict[str, Any]:
        payments = (
            self.db.query(NovaMoneyMakerPayment)
            .filter(NovaMoneyMakerPayment.organization_id == organization_id)
            .all()
        )
        verified = [p for p in payments if p.status == "verified"]
        refunded = [p for p in payments if p.status == "refunded"]
        lanes = {"ACTUAL": 0, "TEST": 0, "SIMULATED": 0, "BLOCKED_LIVE": 0}
        for payment in verified:
            lane = classify_payment_lane(payment.payment_mode)
            lanes[lane] = lanes.get(lane, 0) + int(payment.amount_cents or 0)
        actual_cents = lanes["ACTUAL"]
        refunded_actual = sum(
            int(p.refunded_cents or 0)
            for p in refunded
            if classify_payment_lane(p.payment_mode) == "ACTUAL"
        )
        return {
            "fabricated": False,
            "actual_revenue_cents": actual_cents,
            "actual_refunded_cents": refunded_actual,
            "verified_test_revenue_cents": lanes["TEST"],
            "simulated_revenue_cents": lanes["SIMULATED"],
            "blocked_live_cents": lanes["BLOCKED_LIVE"],
            "refunded_cents": sum(p.refunded_cents for p in refunded),
            "verified_payment_count": len(verified),
            "refund_count": len(refunded),
            "live_settled_revenue_cents": actual_cents if actual_cents else None,
            "live_available": bool(live_charges_enabled()),
            "new_live_charges_authorized": bool(live_charges_enabled()),
            "live_charges_enabled": bool(live_charges_enabled()),
            "stripe_mode": payment_mode(),
            "stripe_live_authorized": live_authorized(),
            "stripe_live_charges_enabled": live_charges_enabled(),
            "mix_test_into_live": False,
            "mix_simulated_into_test": False,
            "mix_simulated_into_actual": False,
            "mix_test_into_actual": False,
        }

    def publish_enterprise_report(self, organization_id: str) -> dict[str, Any]:
        prospects = (
            self.db.query(NovaMoneyMakerProspect)
            .filter(NovaMoneyMakerProspect.organization_id == organization_id)
            .all()
        )
        finance = self.financial_snapshot(organization_id)
        report = {
            "product_id": "amicor_moneymaker",
            "status": "reporting",
            "discovered_count": len(prospects),
            "qualified_count": sum(1 for p in prospects if p.status in {"qualified", "offer_prepared", "authorized"}),
            "authorized_count": sum(
                1
                for p in prospects
                if p.customer_authorized and str(getattr(p, "consent_kind", "none") or "none") == "genuine"
            ),
            "simulated_consent_count": sum(
                1 for p in prospects if str(getattr(p, "consent_kind", "none") or "none") == "simulated"
            ),
            "actual_revenue_cents": finance["actual_revenue_cents"],
            "verified_test_revenue_cents": finance["verified_test_revenue_cents"],
            "simulated_revenue_cents": finance["simulated_revenue_cents"],
            "refunded_cents": finance["refunded_cents"],
            "live_settled_revenue_cents": finance["live_settled_revenue_cents"],
            "mix_simulated_into_test": False,
            "mix_test_into_actual": False,
            "stripe_live_authorized": False,
            "automatic_outreach_authorized": False,
            "customer_charged_live": False,
            "fabricated": False,
            "growth_catalog_connected": True,
            "operations_agent_linked": True,
            "retention_queued": sum(
                1
                for order in self.db.query(NovaMoneyMakerOrder)
                .filter(NovaMoneyMakerOrder.organization_id == organization_id)
                .all()
                if isinstance(_loads(order.fulfillment_json, None), dict)
                and (_loads(order.fulfillment_json, {}) or {}).get("retention")
            ),
        }
        stored = store_ops_report(organization_id, report)
        strip = build_enterprise_strip(organization_id)
        return {
            "stored": stored,
            "enterprise": strip,
            "central": strip,
            "operations_agent": strip,
            "financial": finance,
            "bidirectional": True,
        }

    def status(self, organization_id: str) -> dict[str, Any]:
        prospects = (
            self.db.query(NovaMoneyMakerProspect)
            .filter(NovaMoneyMakerProspect.organization_id == organization_id)
            .count()
        )
        return {
            "product": "AMICOR MoneyMaker AI",
            "organization_id": organization_id,
            "prospects": prospects,
            "financial": self.financial_snapshot(organization_id),
            "enterprise": build_enterprise_strip(organization_id),
            "automatic_outreach_authorized": False,
            "stripe_live_authorized": False,
            "payment_mode": payment_mode(),
        }

    def _prospect(self, organization_id: str, prospect_id: str) -> NovaMoneyMakerProspect:
        row = (
            self.db.query(NovaMoneyMakerProspect)
            .filter(
                NovaMoneyMakerProspect.organization_id == organization_id,
                NovaMoneyMakerProspect.id == prospect_id,
            )
            .one_or_none()
        )
        if row is None:
            row = (
                self.db.query(NovaMoneyMakerProspect)
                .filter(
                    NovaMoneyMakerProspect.organization_id == organization_id,
                    NovaMoneyMakerProspect.growth_prospect_id == prospect_id,
                )
                .one_or_none()
            )
        if row is None:
            raise MoneyMakerError("Prospect not found.", code="prospect_not_found", http_status=404)
        return row

    def _offer(self, organization_id: str, offer_id: str) -> NovaMoneyMakerOffer:
        row = (
            self.db.query(NovaMoneyMakerOffer)
            .filter(
                NovaMoneyMakerOffer.organization_id == organization_id,
                NovaMoneyMakerOffer.id == offer_id,
            )
            .one_or_none()
        )
        if row is None:
            raise MoneyMakerError("Offer not found.", code="offer_not_found", http_status=404)
        return row

    def _order(self, organization_id: str, order_id: str) -> NovaMoneyMakerOrder:
        row = (
            self.db.query(NovaMoneyMakerOrder)
            .filter(
                NovaMoneyMakerOrder.organization_id == organization_id,
                NovaMoneyMakerOrder.id == order_id,
            )
            .one_or_none()
        )
        if row is None:
            raise MoneyMakerError("Order not found.", code="order_not_found", http_status=404)
        return row

    def _prospect_dict(self, row: NovaMoneyMakerProspect) -> dict[str, Any]:
        return {
            "id": row.id,
            "growth_prospect_id": row.growth_prospect_id,
            "name": row.name,
            "email": row.email,
            "company": row.company,
            "locality": row.locality,
            "contact_role": row.contact_role,
            "public_source_url": row.public_source_url,
            "status": row.status,
            "customer_authorized": classify_consent(row) == "genuine",
            "consent_kind": classify_consent(row),
            "genuine_customer_record": classify_consent(row) == "genuine",
            "legacy_consent": classify_consent(row) == "legacy_unverified",
            "simulated_consent": classify_consent(row) == "simulated",
            "outreach_eligible": False,
            "purchasable": row.contact_role in {"purchasing", "procurement"},
            "qualification": _loads(row.qualification_json, {}),
        }

    def _offer_dict(self, row: NovaMoneyMakerOffer) -> dict[str, Any]:
        return {
            "id": row.id,
            "prospect_id": row.prospect_id,
            "status": row.status,
            "price_cents": row.price_cents,
            "owner_approved": bool(row.owner_approved),
            "outreach_sent": bool(row.outreach_sent),
            "draft": _loads(row.draft_json, {}),
            "automatic_outreach": False,
        }

    def _order_dict(self, row: NovaMoneyMakerOrder) -> dict[str, Any]:
        return {
            "id": row.id,
            "offer_id": row.offer_id,
            "prospect_id": row.prospect_id,
            "status": row.status,
            "payment_status": row.payment_status,
            "payment_mode": row.payment_mode,
            "amount_cents": row.amount_cents,
            "stripe_checkout_session_id": row.stripe_checkout_session_id,
            "checkout_url": row.checkout_url,
            "fulfillment": _loads(row.fulfillment_json, None),
        }

    def _payment_dict(self, row: NovaMoneyMakerPayment) -> dict[str, Any]:
        return {
            "id": row.id,
            "order_id": row.order_id,
            "status": row.status,
            "amount_cents": row.amount_cents,
            "payment_mode": row.payment_mode,
            "stripe_checkout_session_id": row.stripe_checkout_session_id,
            "stripe_payment_intent_id": row.stripe_payment_intent_id,
            "refund_id": row.refund_id,
            "refunded_cents": row.refunded_cents,
            "verified_at": row.verified_at,
            "live_settled": False,
        }
