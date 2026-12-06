"""ORM model for public website lead capture — isolated from ride operations."""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.helpers import now, uuid4

logger = logging.getLogger("amicor.marketing.models")

LEAD_STATUSES = frozenset({"new", "contacted", "qualified", "closed"})


class MarketingWebsiteLead(Base):
    """Provider / contact interest submissions from the public marketing site."""

    __tablename__ = "marketing_website_leads"
    __table_args__ = (
        Index("ix_marketing_leads_type_created", "lead_type", "created_at"),
        Index("ix_marketing_leads_status_created", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    lead_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="new", index=True)
    organization_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    contact_name: Mapped[str] = mapped_column(String(128), nullable=False)
    work_email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    organization_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    estimated_monthly_rides: Mapped[str | None] = mapped_column(String(64), nullable=True)
    service_area: Mapped[str | None] = mapped_column(String(256), nullable=True)
    transportation_needs: Mapped[str | None] = mapped_column(Text, nullable=True)
    preferred_contact_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    lead_source: Mapped[str | None] = mapped_column(String(128), nullable=True)
    service_plan: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_path: Mapped[str | None] = mapped_column(String(256), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    notify_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payment_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Server-written identity only; never accepted from public lead payloads.
    operations_buyer_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    operations_buyer_org_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    stripe_customer_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    stripe_checkout_session_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    starter_paid_session_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    starter_payment_intent_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    starter_entitlement_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    checkout_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


def ensure_marketing_schema() -> None:
    """Create marketing lead table / additive columns when migrations have not run."""
    from app.deployment.operations_production_startup import operations_production_startup_mode

    if operations_production_startup_mode():
        return
    from sqlalchemy import inspect

    from app.db.session import SessionLocal, engine

    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        if MarketingWebsiteLead.__tablename__ not in tables:
            Base.metadata.create_all(bind=engine, tables=[MarketingWebsiteLead.__table__])
            logger.info("marketing schema ensured via create_all")
            return

        existing_cols = {col["name"] for col in inspector.get_columns(MarketingWebsiteLead.__tablename__)}
        # Additive, production-safe column ensures (no destructive alters).
        alters: list[str] = []
        if "status" not in existing_cols:
            alters.append(
                "ALTER TABLE marketing_website_leads ADD COLUMN status VARCHAR(32) NOT NULL DEFAULT 'new'"
            )
        if "lead_source" not in existing_cols:
            alters.append("ALTER TABLE marketing_website_leads ADD COLUMN lead_source VARCHAR(128)")
        if "notify_status" not in existing_cols:
            alters.append("ALTER TABLE marketing_website_leads ADD COLUMN notify_status VARCHAR(32)")
        if "service_plan" not in existing_cols:
            alters.append("ALTER TABLE marketing_website_leads ADD COLUMN service_plan VARCHAR(32)")
        if "payment_status" not in existing_cols:
            alters.append("ALTER TABLE marketing_website_leads ADD COLUMN payment_status VARCHAR(32)")
        if "stripe_customer_id" not in existing_cols:
            alters.append("ALTER TABLE marketing_website_leads ADD COLUMN stripe_customer_id VARCHAR(128)")
        if "stripe_checkout_session_id" not in existing_cols:
            alters.append("ALTER TABLE marketing_website_leads ADD COLUMN stripe_checkout_session_id VARCHAR(128)")
        for column, width in (("starter_paid_session_id", 128), ("starter_payment_intent_id", 128), ("starter_entitlement_state", 32)):
            if column not in existing_cols:
                alters.append(f"ALTER TABLE marketing_website_leads ADD COLUMN {column} VARCHAR({width})")
        for column in ("operations_buyer_user_id", "operations_buyer_org_id"):
            if column not in existing_cols:
                alters.append(f"ALTER TABLE marketing_website_leads ADD COLUMN {column} VARCHAR(64)")
        if "stripe_subscription_id" not in existing_cols:
            alters.append("ALTER TABLE marketing_website_leads ADD COLUMN stripe_subscription_id VARCHAR(128)")
        if "checkout_url" not in existing_cols:
            alters.append("ALTER TABLE marketing_website_leads ADD COLUMN checkout_url TEXT")
        if not alters:
            return
        with engine.begin() as conn:
            for stmt in alters:
                conn.execute(text(stmt))
        logger.info("marketing schema columns ensured: %s", ", ".join(alters))
    except Exception as exc:
        logger.warning("marketing schema ensure skipped: %s", type(exc).__name__)
    finally:
        try:
            SessionLocal().close()
        except Exception:
            pass
