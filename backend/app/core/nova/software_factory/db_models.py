"""Durable Software Factory tables. Additive only."""

from __future__ import annotations

from sqlalchemy import Boolean, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class NovaFactoryMission(Base):
    __tablename__ = "nova_factory_missions"
    __table_args__ = (UniqueConstraint("organization_id", "mission_id", name="uq_factory_mission"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    mission_id: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    spec_path: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="registered")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaFactoryWorkOrder(Base):
    __tablename__ = "nova_factory_work_orders"
    __table_args__ = (
        UniqueConstraint("organization_id", "idempotency_key", name="uq_factory_work_order_key"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    mission_id: Mapped[str] = mapped_column(String(80), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    role: Mapped[str] = mapped_column(String(40), nullable=False)
    depends_on: Mapped[str] = mapped_column(String(48), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="queued")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    execution_identity: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    claimed_by: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    lease_expires_at: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaFactoryControl(Base):
    __tablename__ = "nova_factory_controls"
    __table_args__ = (UniqueConstraint("organization_id", name="uq_factory_control_org"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    emergency_stop: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_concurrent: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    heartbeat_at: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaFactoryCheckpoint(Base):
    __tablename__ = "nova_factory_checkpoints"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    work_order_id: Mapped[str] = mapped_column(String(48), nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaFactoryReview(Base):
    __tablename__ = "nova_factory_reviews"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    work_order_id: Mapped[str] = mapped_column(String(48), nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String(40), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    findings_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class NovaFactoryOwnerDecision(Base):
    __tablename__ = "nova_factory_owner_decisions"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    mission_id: Mapped[str] = mapped_column(String(80), nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    decision: Mapped[str] = mapped_column(String(40), nullable=False, default="required")
    note: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
