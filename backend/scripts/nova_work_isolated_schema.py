"""Explicit isolated schema initialization; no account creation or discovery."""
import json
import os

from scripts.nova_work_isolated_preflight import EXPECTED_DATABASE, check_environment


def main():
    if (not check_environment(os.environ)
            or os.getenv("NOVA_WORK_ISOLATED_SCHEMA_INIT") != "true"
            or os.getenv("NOVA_WORK_ISOLATED_PREFLIGHT_ONLY") != "true"):
        print(json.dumps({"status": "BLOCKED", "reason": "configuration"}))
        return 1
    from sqlalchemy import inspect, text
    from app.db.session import Base, engine
    from app.db.models import User
    from app.core.nova.work_revenue import models  # register Work & Revenue tables

    if engine.dialect.name != "postgresql" or engine.url.database != EXPECTED_DATABASE:
        print(json.dumps({"status": "BLOCKED", "reason": "database_identity"}))
        return 1
    tables = [t for t in Base.metadata.sorted_tables
              if t.name.startswith("nova_work_") or t is User.__table__]
    names = {t.name for t in tables}
    if not {"platform_users", "nova_work_opportunities", "nova_work_scheduler_jobs"} <= names:
        raise RuntimeError("Required model registration missing")
    if any(fk.column.table.name not in names for t in tables for fk in t.foreign_keys):
        raise RuntimeError("Unexpected schema dependency")
    with engine.begin() as conn:
        if conn.execute(text("SELECT current_database()")).scalar_one() != EXPECTED_DATABASE:
            raise RuntimeError("Database identity mismatch")
        conn.execute(text("SET LOCAL lock_timeout = '5s'"))
        conn.execute(text("SET LOCAL statement_timeout = '30s'"))
        conn.execute(text("SET LOCAL search_path = public"))
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('nova-work-isolated-schema-602'))"))
        before = set(inspect(conn).get_table_names(schema="public"))
        if before - names:
            raise RuntimeError("Unexpected existing tables; operator review required")
        Base.metadata.create_all(bind=conn, tables=tables, checkfirst=True)
        after = set(inspect(conn).get_table_names(schema="public"))
        if not names <= after:
            raise RuntimeError("Required tables missing after initialization")
    print(json.dumps({"status": "SCHEMA_INITIALIZED", "created_tables": sorted(after - before),
                      "verified_table_count": len(names), "owner_created": False,
                      "discovery_enabled": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
