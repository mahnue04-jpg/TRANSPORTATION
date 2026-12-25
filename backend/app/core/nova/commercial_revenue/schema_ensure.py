"""Additive commercial-revenue tables. Does not alter existing product schemas."""

from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.core.nova.commercial_revenue.db_models import (
    NovaCommercialAttribution,
    NovaCommercialConversionRun,
    NovaCommercialFollowUp,
    NovaCommercialFulfillment,
    NovaCommercialHandoff,
    NovaCommercialOpportunity,
    NovaCommercialPastPerformance,
    NovaCommercialDelivery,
    NovaCommercialExpense,
    NovaCommercialLifecycleTask,
    NovaCommercialOpsControl,
    NovaCommercialOpsJob,
    NovaCommercialProposal,
    NovaCommercialQuote,
    NovaCommercialRevenueEntry,
    NovaCommercialTeaming,
)
from app.db.session import Base, engine as default_engine

COMMERCIAL_REVENUE_TABLES = (
    NovaCommercialRevenueEntry.__table__,
    NovaCommercialPastPerformance.__table__,
    NovaCommercialConversionRun.__table__,
    NovaCommercialOpportunity.__table__,
    NovaCommercialHandoff.__table__,
    NovaCommercialFollowUp.__table__,
    NovaCommercialQuote.__table__,
    NovaCommercialFulfillment.__table__,
    NovaCommercialAttribution.__table__,
    NovaCommercialProposal.__table__,
    NovaCommercialTeaming.__table__,
    NovaCommercialDelivery.__table__,
    NovaCommercialExpense.__table__,
    NovaCommercialOpsControl.__table__,
    NovaCommercialOpsJob.__table__,
    NovaCommercialLifecycleTask.__table__,
)


def ensure_nova_commercial_revenue_schema(engine: Engine | None = None) -> None:
    eng = engine or default_engine
    Base.metadata.create_all(bind=eng, tables=list(COMMERCIAL_REVENUE_TABLES))
    inspector = inspect(eng)
    names = set(inspector.get_table_names())
    missing = [table.name for table in COMMERCIAL_REVENUE_TABLES if table.name not in names]
    if missing:
        raise RuntimeError(f"Commercial revenue schema ensure failed; missing tables: {missing}")
    if "nova_commercial_opportunities" in names:
        columns = {column["name"] for column in inspector.get_columns("nova_commercial_opportunities")}
        if "consent_kind" not in columns:
            with eng.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE nova_commercial_opportunities "
                        "ADD COLUMN consent_kind VARCHAR(24) NOT NULL DEFAULT 'none'"
                    )
                )
    if "nova_commercial_deliveries" in names:
        columns = {column["name"] for column in inspector.get_columns("nova_commercial_deliveries")}
        alters = {
            "delivery_class": "ALTER TABLE nova_commercial_deliveries ADD COLUMN delivery_class VARCHAR(40) NOT NULL DEFAULT 'generated_deliverable'",
            "payment_id": "ALTER TABLE nova_commercial_deliveries ADD COLUMN payment_id VARCHAR(48) NOT NULL DEFAULT ''",
            "acceptance_evidence_ref": "ALTER TABLE nova_commercial_deliveries ADD COLUMN acceptance_evidence_ref VARCHAR(240) NOT NULL DEFAULT ''",
        }
        missing_columns = [sql for name, sql in alters.items() if name not in columns]
        if missing_columns:
            with eng.begin() as connection:
                for statement in missing_columns:
                    connection.execute(text(statement))
