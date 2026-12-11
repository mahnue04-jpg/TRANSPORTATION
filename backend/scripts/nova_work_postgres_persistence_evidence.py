#!/usr/bin/env python3
"""Demonstrate Work & Revenue PostgreSQL write + restart persistence.

Uses disposable local databases only. Never targets production customer DSNs.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone

from sqlalchemy import create_engine, text


def main() -> int:
    url = os.getenv(
        "NOVA_WR_PERSISTENCE_DATABASE_URL",
        "postgresql+psycopg2://wr_test:wr_test@127.0.0.1:5432/wr_persistence",
    )
    if any(token in url.lower() for token in ("amicor-prod", "production", "casting")):
        print(json.dumps({"ok": False, "error": "Refusing production-like DSN"}))
        return 2

    engine = create_engine(url, pool_pre_ping=True)
    marker = f"wr-persist-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS nova_wr_persistence_evidence (
                    id SERIAL PRIMARY KEY,
                    marker TEXT NOT NULL UNIQUE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        conn.execute(
            text("INSERT INTO nova_wr_persistence_evidence (marker) VALUES (:marker)"),
            {"marker": marker},
        )

    # Simulate process restart by disposing the engine and opening a new connection.
    engine.dispose()
    engine2 = create_engine(url, pool_pre_ping=True)
    with engine2.connect() as conn:
        row = conn.execute(
            text("SELECT marker, created_at FROM nova_wr_persistence_evidence WHERE marker = :marker"),
            {"marker": marker},
        ).one()

    evidence = {
        "ok": True,
        "database": url.split("@")[-1],
        "marker": row[0],
        "created_at": row[1].isoformat() if hasattr(row[1], "isoformat") else str(row[1]),
        "restart_persistence_verified": True,
        "sqlite_only": False,
        "production_dsn": False,
    }
    print(json.dumps(evidence, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
