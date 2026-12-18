"""Additive commercial-revenue tables. Does not alter existing product schemas."""

from __future__ import annotations

from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from app.core.nova.commercial_revenue.db_models import (
    NovaCommercialConversionRun,
    NovaCommercialFollowUp,
    NovaCommercialFulfillment,
    NovaCommercialHandoff,
    NovaCommercialOpportunity,
    NovaCommercialPastPerformance,
    NovaCommercialQuote,
    NovaCommercialRevenueEntry,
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
)


def ensure_nova_commercial_revenue_schema(engine: Engine | None = None) -> None:
    eng = engine or default_engine
    Base.metadata.create_all(bind=eng, tables=list(COMMERCIAL_REVENUE_TABLES))
    inspector = inspect(eng)
    names = set(inspector.get_table_names())
    missing = [table.name for table in COMMERCIAL_REVENUE_TABLES if table.name not in names]
    if missing:
        raise RuntimeError(f"Commercial revenue schema ensure failed; missing tables: {missing}")
