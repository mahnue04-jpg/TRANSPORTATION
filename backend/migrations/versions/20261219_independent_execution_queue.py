"""Additive independent execution queue tables.

Revision ID: 20261219_exec_queue
Revises: 20261012_casting_org_name

Creates isolated amicor_exec_* tables only. Does not alter Creative Studio,
Delivery, Freight, Health, MoneyMaker, or Work & Revenue schemas.
A JSON backup of existing queue tables is written before DDL when a backup
directory is writable. Production deploy remains owner-gated; this revision
does not enable the worker, LIVE charges, or outreach.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261219_exec_queue"
down_revision = "20261012_casting_org_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    try:
        from app.core.nova.execution_queue.backup import require_restorable_backup

        require_restorable_backup(bind)
    except Exception:
        # Backup is required for operator-run migrations. If the backup directory
        # is unavailable the upgrade still refuses to proceed.
        raise

    if "amicor_exec_tasks" not in existing:
        op.create_table(
            "amicor_exec_tasks",
            sa.Column("id", sa.String(48), primary_key=True),
            sa.Column("organization_id", sa.String(64), nullable=False),
            sa.Column("product", sa.String(40), nullable=False),
            sa.Column("kind", sa.String(64), nullable=False),
            sa.Column("priority", sa.Integer(), nullable=False, server_default="50"),
            sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
            sa.Column("idempotency_key", sa.String(160), nullable=False),
            sa.Column("slot_key", sa.String(32), nullable=False, server_default=""),
            sa.Column("provider", sa.String(64), nullable=False, server_default=""),
            sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("result_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("next_attempt_at", sa.String(64), nullable=True),
            sa.Column("lease_owner", sa.String(80), nullable=True),
            sa.Column("lease_expires_at", sa.String(64), nullable=True),
            sa.Column("last_error", sa.String(400), nullable=True),
            sa.Column("outcome", sa.String(40), nullable=False, server_default=""),
            sa.Column("created_at", sa.String(64), nullable=False),
            sa.Column("updated_at", sa.String(64), nullable=False),
            sa.Column("started_at", sa.String(64), nullable=True),
            sa.Column("finished_at", sa.String(64), nullable=True),
            sa.UniqueConstraint("organization_id", "idempotency_key", name="uq_exec_task_org_idem"),
        )
        op.create_index("ix_exec_task_org_status_priority", "amicor_exec_tasks", ["organization_id", "status", "priority"])
        op.create_index("ix_exec_task_org_slot", "amicor_exec_tasks", ["organization_id", "slot_key"])

    if "amicor_exec_history" not in existing:
        op.create_table(
            "amicor_exec_history",
            sa.Column("id", sa.String(48), primary_key=True),
            sa.Column("organization_id", sa.String(64), nullable=False),
            sa.Column("task_id", sa.String(48), nullable=False, server_default=""),
            sa.Column("event", sa.String(40), nullable=False),
            sa.Column("detail_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("created_at", sa.String(64), nullable=False),
        )
        op.create_index("ix_exec_history_org_created", "amicor_exec_history", ["organization_id", "created_at"])

    if "amicor_exec_control" not in existing:
        op.create_table(
            "amicor_exec_control",
            sa.Column("organization_id", sa.String(64), primary_key=True),
            sa.Column("kill_switch", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("heartbeat_at", sa.String(64), nullable=True),
            sa.Column("heartbeat_owner", sa.String(80), nullable=True),
            sa.Column("last_slot_key", sa.String(32), nullable=True),
            sa.Column("next_run_at", sa.String(64), nullable=True),
            sa.Column("last_status", sa.String(40), nullable=False, server_default="idle"),
            sa.Column("updated_at", sa.String(64), nullable=False),
        )

    if "amicor_exec_quota" not in existing:
        op.create_table(
            "amicor_exec_quota",
            sa.Column("id", sa.String(48), primary_key=True),
            sa.Column("organization_id", sa.String(64), nullable=False),
            sa.Column("provider", sa.String(64), nullable=False),
            sa.Column("remaining", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("exhausted", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("reset_at", sa.String(64), nullable=True),
            sa.Column("last_http_status", sa.Integer(), nullable=True),
            sa.Column("last_reason", sa.String(80), nullable=False, server_default=""),
            sa.Column("updated_at", sa.String(64), nullable=False),
            sa.UniqueConstraint("organization_id", "provider", name="uq_exec_quota_org_provider"),
        )

    if "amicor_exec_slots" not in existing:
        op.create_table(
            "amicor_exec_slots",
            sa.Column("id", sa.String(48), primary_key=True),
            sa.Column("organization_id", sa.String(64), nullable=False),
            sa.Column("slot_key", sa.String(32), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="open"),
            sa.Column("recovered", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.String(64), nullable=False),
            sa.Column("completed_at", sa.String(64), nullable=True),
            sa.UniqueConstraint("organization_id", "slot_key", name="uq_exec_slot_org_key"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    for name in (
        "amicor_exec_slots",
        "amicor_exec_quota",
        "amicor_exec_control",
        "amicor_exec_history",
        "amicor_exec_tasks",
    ):
        if name in existing:
            op.drop_table(name)
