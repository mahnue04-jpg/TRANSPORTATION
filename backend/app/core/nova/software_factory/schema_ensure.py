"""Additive Software Factory tables."""

from __future__ import annotations

from sqlalchemy.engine import Engine

from sqlalchemy import inspect, text

from app.core.nova.software_factory.db_models import (
    NovaFactoryCheckpoint,
    NovaFactoryControl,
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
    NovaFactoryControl.__table__,
)


def ensure_nova_software_factory_schema(engine: Engine | None = None) -> None:
    eng = engine or default_engine
    Base.metadata.create_all(bind=eng, tables=list(FACTORY_TABLES))
    names = set(inspect(eng).get_table_names())
    missing = [table.name for table in FACTORY_TABLES if table.name not in names]
    if missing:
        raise RuntimeError(f"Software Factory schema ensure failed; missing tables: {missing}")
    if "nova_factory_work_orders" in names:
        columns = {column["name"] for column in inspect(eng).get_columns("nova_factory_work_orders")}
        alters = {
            "execution_identity": "ALTER TABLE nova_factory_work_orders ADD COLUMN execution_identity VARCHAR(80) NOT NULL DEFAULT ''",
            "claimed_by": "ALTER TABLE nova_factory_work_orders ADD COLUMN claimed_by VARCHAR(80) NOT NULL DEFAULT ''",
            "lease_expires_at": "ALTER TABLE nova_factory_work_orders ADD COLUMN lease_expires_at VARCHAR(64) NOT NULL DEFAULT ''",
        }
        missing_columns = [sql for name, sql in alters.items() if name not in columns]
        if missing_columns:
            with eng.begin() as connection:
                for statement in missing_columns:
                    connection.execute(text(statement))
