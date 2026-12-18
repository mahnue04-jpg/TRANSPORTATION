"""SQLAlchemy persistence for AMICOR MoneyMaker AI.

Isolated tables. Does not alter Health, Delivery, Freight, Growth, Creative,
or customer-payment ledger tables. Never store Stripe secrets.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class NovaMoneyMakerProspect(Base):
    __tablename__ = "nova_moneymaker_prospects"
    __table_args__ = (
        UniqueConstraint("organization_id", "growth_prospect_id", name="uq_mm_prospect_org_growth"),
        Index("ix_mm_prospect_org_status", "organization_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    growth_prospect_id: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    company: Mapped[str] = mapped_column(String(240), nullable=False)
    locality: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    contact_role: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    public_source_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="discovered")
    qualification_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    customer_authorized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consent_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="none")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaMoneyMakerOffer(Base):
    __tablename__ = "nova_moneymaker_offers"
    __table_args__ = (Index("ix_mm_offer_org_status", "organization_id", "status"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    prospect_id: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="prepared")
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=2900)
    draft_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    owner_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    outreach_sent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaMoneyMakerOrder(Base):
    __tablename__ = "nova_moneymaker_orders"
    __table_args__ = (
        UniqueConstraint("stripe_checkout_session_id", name="uq_mm_order_session"),
        Index("ix_mm_order_org_status", "organization_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    offer_id: Mapped[str] = mapped_column(String(48), nullable=False)
    prospect_id: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="checkout_open")
    payment_status: Mapped[str] = mapped_column(String(40), nullable=False, default="unpaid")
    payment_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="simulated")
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=2900)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="usd")
    stripe_checkout_session_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    stripe_payment_intent_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    checkout_url: Mapped[str | None] = mapped_column(String(800), nullable=True)
    fulfillment_json: Mapped[str] = mapped_column(Text, nullable=False, default="null")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaMoneyMakerPayment(Base):
    __tablename__ = "nova_moneymaker_payments"
    __table_args__ = (
        UniqueConstraint("stripe_checkout_session_id", name="uq_mm_pay_session"),
        UniqueConstraint("stripe_payment_intent_id", name="uq_mm_pay_intent"),
        Index("ix_mm_pay_org", "organization_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    order_id: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="verified")
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="usd")
    payment_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="simulated")
    stripe_checkout_session_id: Mapped[str] = mapped_column(String(160), nullable=False)
    stripe_payment_intent_id: Mapped[str] = mapped_column(String(160), nullable=False)
    refund_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    refunded_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    verified_at: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaMoneyMakerWebhookEvent(Base):
    __tablename__ = "nova_moneymaker_webhook_events"
    __table_args__ = (UniqueConstraint("event_id", name="uq_mm_webhook_event"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(160), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    processed_at: Mapped[str] = mapped_column(String(64), nullable=False)
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")


class NovaMoneyMakerJob(Base):
    __tablename__ = "nova_moneymaker_jobs"
    __table_args__ = (
        UniqueConstraint("organization_id", "window_key", name="uq_mm_job_window"),
        Index("ix_mm_job_org_status", "organization_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    window_key: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_expires_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(400), nullable=True)
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaMoneyMakerSchedule(Base):
    __tablename__ = "nova_moneymaker_schedules"
    __table_args__ = (UniqueConstraint("organization_id", name="uq_mm_schedule_org"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    next_run_at: Mapped[str] = mapped_column(String(64), nullable=False)
    last_run_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_status: Mapped[str] = mapped_column(String(40), nullable=False, default="idle")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
