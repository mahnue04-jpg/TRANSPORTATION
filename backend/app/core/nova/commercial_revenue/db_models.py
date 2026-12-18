"""Additive commercial-revenue tables.

Does not alter Health, Delivery, Freight, Growth, MoneyMaker, or Work & Revenue
schemas. Never stores Stripe secrets or government API keys.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class NovaCommercialRevenueEntry(Base):
    __tablename__ = "nova_commercial_revenue_entries"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "source_product",
            "source_id",
            name="uq_commercial_revenue_source",
        ),
        Index("ix_commercial_revenue_org_lane", "organization_id", "lane"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_product: Mapped[str] = mapped_column(String(64), nullable=False)
    source_id: Mapped[str] = mapped_column(String(80), nullable=False)
    lane: Mapped[str] = mapped_column(String(24), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="usd")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="verified")
    counts_as_actual_revenue: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recorded_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialPastPerformance(Base):
    __tablename__ = "nova_commercial_past_performance"
    __table_args__ = (Index("ix_commercial_pp_org_status", "organization_id", "verification_status"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    customer_name: Mapped[str] = mapped_column(String(240), nullable=False)
    sector: Mapped[str] = mapped_column(String(40), nullable=False, default="private_sector")
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    evidence_ref: Mapped[str] = mapped_column(String(500), nullable=False)
    source_lane: Mapped[str] = mapped_column(String(24), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False, default="verified")
    verified_by: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    public_claim: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    verified_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialConversionRun(Base):
    __tablename__ = "nova_commercial_conversion_runs"
    __table_args__ = (Index("ix_commercial_conv_org", "organization_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")
    revenue_lane: Mapped[str] = mapped_column(String(24), nullable=False, default="SIMULATED")
    prospect_id: Mapped[str] = mapped_column(String(48), nullable=False, default="")
    order_id: Mapped[str] = mapped_column(String(48), nullable=False, default="")
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
