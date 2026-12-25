"""Additive Software Factory tables."""

from __future__ import annotations

from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from app.core.nova.software_factory.db_models import (
    NovaFactoryCheckpoint,
    NovaFactoryMission,
    NovaFactoryOwnerDecision,
    NovaFactoryReview,
    NovaFactoryWorkOrder,
)
from app.db.session import Base, engine as default_engine

FACTORY_TABLES = (
    NovaFactoryMission.__table__,
    NovaFactoryWorkOrder.__table__,
    NovaFactoryCheckpoint.__table__,
    NovaFactoryReview.__table__,
    NovaFactoryOwnerDecision.__table__,
)


def ensure_nova_software_factory_schema(engine: Engine | None = None) -> None:
    eng = engine or default_engine
    Base.metadata.create_all(bind=eng, tables=list(FACTORY_TABLES))
    names = set(inspect(eng).get_table_names())
    missing = [table.name for table in FACTORY_TABLES if table.name not in names]
    if missing:
        raise RuntimeError(f"Software Factory schema ensure failed; missing tables: {missing}")
