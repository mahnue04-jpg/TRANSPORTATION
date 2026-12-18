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


class NovaCommercialOpportunity(Base):
    """Private-sector sales opportunity. Fingerprint blocks duplicate buyers."""

    __tablename__ = "nova_commercial_opportunities"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "fingerprint",
            name="uq_commercial_opportunity_fingerprint",
        ),
        Index("ix_commercial_opp_org_stage", "organization_id", "stage"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    company_name: Mapped[str] = mapped_column(String(240), nullable=False)
    buyer_name: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    offer_id: Mapped[str] = mapped_column(String(80), nullable=False)
    stage: Mapped[str] = mapped_column(String(40), nullable=False, default="discovery")
    source_agent: Mapped[str] = mapped_column(String(40), nullable=False, default="growth")
    need_summary: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    inbound_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consent_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="none")
    payment_lane: Mapped[str] = mapped_column(String(24), nullable=False, default="")
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialHandoff(Base):
    __tablename__ = "nova_commercial_handoffs"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "opportunity_id",
            "from_agent",
            "to_agent",
            "stage",
            name="uq_commercial_handoff",
        ),
        Index("ix_commercial_handoff_org", "organization_id", "opportunity_id"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    opportunity_id: Mapped[str] = mapped_column(String(48), nullable=False)
    from_agent: Mapped[str] = mapped_column(String(40), nullable=False)
    to_agent: Mapped[str] = mapped_column(String(40), nullable=False)
    stage: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="assigned")
    note: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialFollowUp(Base):
    """Owner follow-up task. Recording a task never sends outreach."""

    __tablename__ = "nova_commercial_followups"
    __table_args__ = (Index("ix_commercial_followup_org", "organization_id", "status"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    opportunity_id: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="open")
    channel: Mapped[str] = mapped_column(String(40), nullable=False, default="owner_task")
    note: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    sent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    due_at: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialQuote(Base):
    __tablename__ = "nova_commercial_quotes"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "opportunity_id",
            "offer_id",
            name="uq_commercial_quote",
        ),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    opportunity_id: Mapped[str] = mapped_column(String(48), nullable=False)
    offer_id: Mapped[str] = mapped_column(String(80), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="usd")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="prepared")
    live_charge: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialFulfillment(Base):
    __tablename__ = "nova_commercial_fulfillments"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "opportunity_id",
            name="uq_commercial_fulfillment",
        ),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    opportunity_id: Mapped[str] = mapped_column(String(48), nullable=False)
    assigned_agent: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="assigned")
    delivery_mode: Mapped[str] = mapped_column(String(40), nullable=False, default="simulated")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialAttribution(Base):
    """Inbound campaign or referral record. Never sends outreach."""

    __tablename__ = "nova_commercial_attributions"
    __table_args__ = (Index("ix_commercial_attr_org", "organization_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    medium: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    campaign: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    referral: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    landing_path: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    offer_id: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    lead_recorded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialProposal(Base):
    """Owner-prepared proposal. Preparation never sends the proposal."""

    __tablename__ = "nova_commercial_proposals"
    __table_args__ = (
        UniqueConstraint("organization_id", "opportunity_id", name="uq_commercial_proposal_opp"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    opportunity_id: Mapped[str] = mapped_column(String(48), nullable=False)
    offer_id: Mapped[str] = mapped_column(String(80), nullable=False)
    qualification_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    responsibilities_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    deadline: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    draft: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="prepared")
    sent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialTeaming(Base):
    """Prime, subcontractor, or teaming opportunity. No application fees."""

    __tablename__ = "nova_commercial_teaming"
    __table_args__ = (Index("ix_commercial_teaming_org", "organization_id", "role"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    partner_name: Mapped[str] = mapped_column(String(240), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    source: Mapped[str] = mapped_column(String(80), nullable=False, default="owner_supplied")
    source_url: Mapped[str] = mapped_column(String(800), nullable=False, default="")
    deadline: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="tracked")
    notes: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialDelivery(Base):
    """Durable Operations fulfillment. Duplicate delivery is refused."""

    __tablename__ = "nova_commercial_deliveries"
    __table_args__ = (
        UniqueConstraint("organization_id", "order_id", name="uq_commercial_delivery_order"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    order_id: Mapped[str] = mapped_column(String(48), nullable=False)
    offer_id: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="assigned")
    assigned_agent: Mapped[str] = mapped_column(String(40), nullable=False, default="operations")
    quality_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    deliverable_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    recovery_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    customer_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    delivery_class: Mapped[str] = mapped_column(String(40), nullable=False, default="generated_deliverable")
    payment_id: Mapped[str] = mapped_column(String(48), nullable=False, default="")
    acceptance_evidence_ref: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialExpense(Base):
    """Owner-recorded commercial expense. TEST and simulated amounts are not expenses."""

    __tablename__ = "nova_commercial_expenses"
    __table_args__ = (
        UniqueConstraint("organization_id", "evidence_ref", name="uq_commercial_expense_evidence"),
        Index("ix_commercial_expense_org", "organization_id", "recorded_at"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False, default="operations")
    evidence_ref: Mapped[str] = mapped_column(String(240), nullable=False)
    note: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    recorded_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialOpsControl(Base):
    """Durable commercial Batch 3 operations control. Outreach stays off."""

    __tablename__ = "nova_commercial_ops_controls"
    __table_args__ = (UniqueConstraint("organization_id", name="uq_commercial_ops_control_org"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    emergency_stop: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    heartbeat_at: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialOpsJob(Base):
    """Idempotent commercial operations window with lease and recovery."""

    __tablename__ = "nova_commercial_ops_jobs"
    __table_args__ = (
        UniqueConstraint("organization_id", "window_key", name="uq_commercial_ops_window"),
        Index("ix_commercial_ops_org_status", "organization_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    window_key: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="queued")
    lease_owner: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    lease_expires_at: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaCommercialLifecycleTask(Base):
    """Retention, referral, revision, or renewal owner task. Never sends outreach."""

    __tablename__ = "nova_commercial_lifecycle_tasks"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "order_id",
            "kind",
            name="uq_commercial_lifecycle_task",
        ),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    order_id: Mapped[str] = mapped_column(String(48), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="owner_review")
    sent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    note: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
