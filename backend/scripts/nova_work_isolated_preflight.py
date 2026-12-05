"""Read-only staging database preflight. Never creates users or enables discovery."""
import json
import os

EXPECTED_DATABASE = "nova_work_staging_602"


def check_environment(env):
    labels = [env.get(k, "").strip().lower() for k in
              ("APP_ENV", "AMICOR_ENVIRONMENT", "ENVIRONMENT") if env.get(k, "").strip()]
    return (bool(labels) and all(x == "staging" for x in labels)
            and env.get("NOVA_WORK_AUTOPILOT_STAGING_ENABLED", "").lower() == "false"
            and env.get("NOVA_WORK_AUTOPILOT_APPROVED_DATABASE") == EXPECTED_DATABASE
            and bool(env.get("DATABASE_URL")))


def main():
    if not check_environment(os.environ):
        print(json.dumps({"status": "BLOCKED", "reason": "configuration"}))
        return 1
    from sqlalchemy import inspect, text
    from app.db.session import engine
    if engine.dialect.name != "postgresql" or engine.url.database != EXPECTED_DATABASE:
        print(json.dumps({"status": "BLOCKED", "reason": "database_identity"}))
        return 1
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            if conn.execute(text("SELECT current_database()")).scalar_one() != EXPECTED_DATABASE:
                print(json.dumps({"status": "BLOCKED", "reason": "database_identity"}))
                return 1
            tables = set(inspect(conn).get_table_names(schema="public"))
            required = {"platform_users", "nova_work_opportunities", "nova_work_scheduler_jobs"}
            print(json.dumps({"status": "PREFLIGHT_COMPLETE", "database_identity_verified": True,
                              "missing_tables": sorted(required - tables),
                              "owner_verified": False, "discovery_enabled": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
