"""Additive Growth engine tables. Does not alter Nova Operations or existing rows.

Revision ID: 20261130_nova_ga_engine
Revises: 20261129_nova_ga_commercial

Creates only the business-development tables. Production refuses this revision
until NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED is exactly true. Downgrade is
disabled so records cannot be dropped.
"""

from alembic import op
import sqlalchemy as sa

revision = "20261130_nova_ga_engine"
down_revision = "20261129_nova_ga_commercial"
branch_labels = None
depends_on = None

ENGINE_TABLES = (
    "nova_ga_engine_settings",
    "nova_ga_engine_prospects",
    "nova_ga_engine_outreach",
    "nova_ga_engine_proposals",
    "nova_ga_engine_runs",
)


def _production_schema_locked() -> bool:
    import os

    for name in ("AMICOR_ENVIRONMENT", "ENVIRONMENT", "APP_ENV"):
        if os.getenv(name, "").strip().lower() in {"production", "prod"}:
            return True
    return False


def _schema_release_approved() -> bool:
    import os

    return os.getenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED") == "true"


def upgrade():
    if _production_schema_locked() and not _schema_release_approved():
        raise RuntimeError(
            "Growth engine schema migration blocked in production: owner approval required"
        )
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    if "nova_ga_engine_settings" not in existing:
        op.create_table(
            "nova_ga_engine_settings",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), nullable=False),
            sa.Column("pilot", sa.String(40), nullable=False, server_default=""),
            sa.Column("services_json", sa.JSON(), nullable=False),
            sa.Column("ideal_customers_json", sa.JSON(), nullable=False),
            sa.Column("geography_json", sa.JSON(), nullable=False),
            sa.Column("daily_cap", sa.Integer(), nullable=False, server_default="20"),
            sa.Column("approved_channels_json", sa.JSON(), nullable=False),
            sa.Column("quiet_hours_json", sa.JSON(), nullable=False),
            sa.Column("spending_limit_usd", sa.Float(), nullable=False, server_default="0"),
            sa.Column("external_actions_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("emergency_paused", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("controls_json", sa.JSON(), nullable=False),
            sa.Column("suppression_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("organization_id", name="uq_nova_ga_engine_settings_org"),
        )
    if "nova_ga_engine_prospects" not in existing:
        op.create_table(
            "nova_ga_engine_prospects",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), nullable=False),
            sa.Column("fingerprint", sa.String(64), nullable=False),
            sa.Column("company_name", sa.String(200), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("source_url", sa.String(500), nullable=False),
            sa.Column("source_name", sa.String(120), nullable=False, server_default=""),
            sa.Column("location", sa.String(120), nullable=False, server_default=""),
            sa.Column("country", sa.String(8), nullable=False, server_default=""),
            sa.Column("summary", sa.String(500), nullable=False, server_default=""),
            sa.Column("email", sa.String(254), nullable=False, server_default=""),
            sa.Column("score", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("fit_reason", sa.String(80), nullable=False, server_default=""),
            sa.Column("priority", sa.String(20), nullable=False, server_default="none"),
            sa.Column("status", sa.String(40), nullable=False, server_default="discovered"),
            sa.Column("contact_id", sa.String(36), nullable=True),
            sa.Column("inbound", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("work_result", sa.String(40), nullable=False, server_default=""),
            sa.Column("reply_text", sa.String(500), nullable=False, server_default=""),
            sa.Column("reply_class", sa.String(40), nullable=False, server_default=""),
            sa.Column("actions_applied", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("appointment_id", sa.String(36), nullable=True),
            sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("organization_id", "fingerprint", name="uq_nova_ga_engine_prospect_fp"),
        )
        op.create_index(
            "ix_nova_ga_engine_prospect_org",
            "nova_ga_engine_prospects",
            ["organization_id", "status"],
        )
    if "nova_ga_engine_outreach" not in existing:
        op.create_table(
            "nova_ga_engine_outreach",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), nullable=False),
            sa.Column("prospect_id", sa.String(36), nullable=False),
            sa.Column("kind", sa.String(40), nullable=False, server_default="initial"),
            sa.Column("channel", sa.String(20), nullable=False, server_default="email"),
            sa.Column("body", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(40), nullable=False, server_default="blocked_unauthorized"),
            sa.Column("scheduled_for", sa.DateTime(), nullable=True),
            sa.Column("messages_sent", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "organization_id",
                "prospect_id",
                "kind",
                name="uq_nova_ga_engine_outreach_kind",
            ),
        )
    if "nova_ga_engine_proposals" not in existing:
        op.create_table(
            "nova_ga_engine_proposals",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), nullable=False),
            sa.Column("prospect_id", sa.String(36), nullable=False),
            sa.Column("summary", sa.String(500), nullable=False),
            sa.Column("status", sa.String(40), nullable=False, server_default="owner_approval_required"),
            sa.Column("price_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("charge", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("handoff_status", sa.String(40), nullable=False, server_default="not_requested"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("organization_id", "prospect_id", name="uq_nova_ga_engine_proposal_prospect"),
        )
    if "nova_ga_engine_runs" not in existing:
        op.create_table(
            "nova_ga_engine_runs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), nullable=False),
            sa.Column("window_key", sa.String(40), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("result_json", sa.JSON(), nullable=False),
            sa.Column("error_code", sa.String(80), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("organization_id", "window_key", name="uq_nova_ga_engine_run_window"),
        )


def downgrade():
    raise RuntimeError(
        "Growth engine schema downgrade is disabled so existing records stay in place"
    )
