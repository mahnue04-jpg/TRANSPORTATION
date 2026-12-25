"""Isolated persistence for the independent execution queue.

Does not alter Health, Delivery, Freight, Growth, Creative Studio, MoneyMaker,
or Work & Revenue tables.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class AmicorExecTask(Base):
    __tablename__ = "amicor_exec_tasks"
    __table_args__ = (
        UniqueConstraint("organization_id", "idempotency_key", name="uq_exec_task_org_idem"),
        Index("ix_exec_task_org_status_priority", "organization_id", "status", "priority"),
        Index("ix_exec_task_org_slot", "organization_id", "slot_key"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    product: Mapped[str] = mapped_column(String(40), nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    slot_key: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_attempt_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_expires_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(400), nullable=True)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class AmicorExecHistory(Base):
    __tablename__ = "amicor_exec_history"
    __table_args__ = (Index("ix_exec_history_org_created", "organization_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    task_id: Mapped[str] = mapped_column(String(48), nullable=False, default="")
    event: Mapped[str] = mapped_column(String(40), nullable=False)
    detail_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class AmicorExecControl(Base):
    __tablename__ = "amicor_exec_control"

    organization_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kill_switch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    heartbeat_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    heartbeat_owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    last_slot_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    next_run_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_status: Mapped[str] = mapped_column(String(40), nullable=False, default="idle")
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class AmicorExecQuota(Base):
    __tablename__ = "amicor_exec_quota"
    __table_args__ = (UniqueConstraint("organization_id", "provider", name="uq_exec_quota_org_provider"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    remaining: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exhausted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reset_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_reason: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class AmicorExecSlot(Base):
    __tablename__ = "amicor_exec_slots"
    __table_args__ = (UniqueConstraint("organization_id", "slot_key", name="uq_exec_slot_org_key"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    slot_key: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    recovered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    completed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
