"""Additive MoneyMaker tables. Does not alter existing product schemas."""

from __future__ import annotations

from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from app.core.nova.moneymaker.db_models import (
    NovaMoneyMakerJob,
    NovaMoneyMakerOffer,
    NovaMoneyMakerOrder,
    NovaMoneyMakerPayment,
    NovaMoneyMakerProspect,
    NovaMoneyMakerSchedule,
    NovaMoneyMakerWebhookEvent,
)
from app.db.session import Base, engine as default_engine

MONEYMAKER_TABLES = (
    NovaMoneyMakerProspect.__table__,
    NovaMoneyMakerOffer.__table__,
    NovaMoneyMakerOrder.__table__,
    NovaMoneyMakerPayment.__table__,
    NovaMoneyMakerWebhookEvent.__table__,
    NovaMoneyMakerJob.__table__,
    NovaMoneyMakerSchedule.__table__,
)


def ensure_nova_moneymaker_schema(engine: Engine | None = None) -> None:
    eng = engine or default_engine
    Base.metadata.create_all(bind=eng, tables=list(MONEYMAKER_TABLES))
    inspector = inspect(eng)
    names = set(inspector.get_table_names())
    missing = [table.name for table in MONEYMAKER_TABLES if table.name not in names]
    if missing:
        raise RuntimeError(f"MoneyMaker schema ensure failed; missing tables: {missing}")
