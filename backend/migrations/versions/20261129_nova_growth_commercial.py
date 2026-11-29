"""Additive Growth commercial tables. Does not alter Nova Operations.

Revision ID: 20261129_nova_ga_commercial
Revises: 20261112_nova_ga_retention

Creates only Growth subscription, payment-event, and website-inquiry tables.
Existing rows are left in place. Production refuses this revision until
NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED is exactly true. Downgrade is disabled
so commercial records cannot be dropped.
"""

from alembic import op
import sqlalchemy as sa

revision = "20261129_nova_ga_commercial"
down_revision = "20261112_nova_ga_retention"
branch_labels = None
depends_on = None

SUBSCRIPTION_COLUMNS = {
    "stripe_checkout_session_id": sa.String(128),
    "stripe_subscription_id": sa.String(128),
    "stripe_customer_id": sa.String(64),
}
INQUIRY_COLUMNS = {
    "email": sa.String(254),
    "company": sa.String(160),
    "product": sa.String(80),
    "message": sa.String(2000),
    "source": sa.String(40),
}


def _production_schema_locked() -> bool:
    import os

    for name in ("AMICOR_ENVIRONMENT", "ENVIRONMENT", "APP_ENV"):
        if os.getenv(name, "").strip().lower() in {"production", "prod"}:
            return True
    return False


def _schema_release_approved() -> bool:
    import os

    return os.getenv("NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED") == "true"


def _columns(bind, table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(bind).get_columns(table)}


def _add_missing(table: str, specs: dict[str, sa.types.TypeEngine]) -> None:
    bind = op.get_bind()
    present = _columns(bind, table)
    for name, column_type in specs.items():
        if name in present:
            continue
        op.add_column(
            table,
            sa.Column(name, column_type, nullable=True),
        )


def upgrade():
    if _production_schema_locked() and not _schema_release_approved():
        raise RuntimeError(
            "Growth commercial schema migration blocked in production: owner approval required"
        )
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    if "nova_ga_customer_subscriptions" not in existing:
        op.create_table(
            "nova_ga_customer_subscriptions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), nullable=False),
            sa.Column("actor_user_id", sa.String(36), nullable=False),
            sa.Column("package", sa.String(40), nullable=False),
            sa.Column("product", sa.String(80), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("amount_cents", sa.Integer(), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="usd"),
            sa.Column("pricing_status", sa.String(40), nullable=False),
            sa.Column("stripe_price_id", sa.String(128), nullable=True),
            sa.Column("stripe_called", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("charge", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("paid", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("livemode", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("stripe_checkout_session_id", sa.String(128), nullable=True),
            sa.Column("stripe_subscription_id", sa.String(128), nullable=True),
            sa.Column("stripe_customer_id", sa.String(64), nullable=True),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index(
            "ix_nova_ga_subscription_org",
            "nova_ga_customer_subscriptions",
            ["organization_id", "created_at"],
        )
    else:
        _add_missing("nova_ga_customer_subscriptions", SUBSCRIPTION_COLUMNS)
    if "nova_ga_growth_payment_events" not in existing:
        op.create_table(
            "nova_ga_growth_payment_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("stripe_event_id", sa.String(128), nullable=False),
            sa.Column("event_type", sa.String(80), nullable=False),
            sa.Column("organization_id", sa.String(36), nullable=True),
            sa.Column("result", sa.String(40), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("stripe_event_id", name="uq_nova_ga_growth_event"),
        )
    if "nova_ga_website_inquiries" not in existing:
        op.create_table(
            "nova_ga_website_inquiries",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), nullable=False),
            sa.Column("source_key", sa.String(300), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("email", sa.String(254), nullable=False, server_default=""),
            sa.Column("company", sa.String(160), nullable=False, server_default=""),
            sa.Column("product", sa.String(80), nullable=False, server_default=""),
            sa.Column("message", sa.String(2000), nullable=False, server_default=""),
            sa.Column("source", sa.String(40), nullable=False, server_default="owner_review"),
            sa.Column("consent", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("status", sa.String(20), nullable=False, server_default="needs_review"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("organization_id", "source_key", name="uq_nova_ga_inquiry_org_key"),
        )
        op.create_index(
            "ix_nova_ga_inquiry_org",
            "nova_ga_website_inquiries",
            ["organization_id", "status"],
        )
    else:
        _add_missing("nova_ga_website_inquiries", INQUIRY_COLUMNS)


def downgrade():
    raise RuntimeError(
        "Growth commercial schema downgrade is disabled so existing records stay in place"
    )
