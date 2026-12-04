"""Read-only deployment preflight for the dedicated Commerce staging database."""
from .commerce_growth_postgres_runtime import runtime_connection_factory

def check_database(env, *, reader=False):
    config=dict(env)
    if reader:
        for key in ("HOST","DATABASE","USER","DSN","CONFIRMED"):
            config["NOVA_COMMERCE_GROWTH_POSTGRES_"+key]=env.get("NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_"+key,"")
    try:
        factory=runtime_connection_factory(config)
        with factory() as db, db.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("""SELECT
              to_regclass('nova_commerce_staging.execution_runs') IS NOT NULL,
              to_regclass('nova_commerce_staging.sam_notices') IS NOT NULL,
              current_setting('transaction_read_only') = 'on'""")
            ledger,inbox,readonly=cur.fetchone()
            if not all((ledger,inbox,readonly)):
                return {"status":"BLOCKED","reason":"Required schema or read-only transaction unavailable"}
            cur.execute("""SELECT
              has_schema_privilege(current_user,'nova_commerce_staging','USAGE'),
              has_table_privilege(current_user,'nova_commerce_staging.execution_runs','SELECT'),
              has_table_privilege(current_user,'nova_commerce_staging.sam_notices','SELECT'),
              has_table_privilege(current_user,'nova_commerce_staging.execution_runs','INSERT'),
              has_table_privilege(current_user,'nova_commerce_staging.execution_runs','UPDATE'),
              has_table_privilege(current_user,'nova_commerce_staging.execution_runs','DELETE'),
              has_table_privilege(current_user,'nova_commerce_staging.sam_notices','INSERT'),
              has_table_privilege(current_user,'nova_commerce_staging.sam_notices','UPDATE'),
              has_table_privilege(current_user,'nova_commerce_staging.sam_notices','DELETE'),
              has_schema_privilege(current_user,'nova_commerce_staging','CREATE'),
              has_table_privilege(current_user,'nova_commerce_staging.execution_runs','TRUNCATE'),
              has_table_privilege(current_user,'nova_commerce_staging.sam_notices','TRUNCATE')""")
            usage,select_runs,select_notices,insert_runs,update_runs,delete_runs,insert_notices,update_notices,delete_notices,create_schema,truncate_runs,truncate_notices=cur.fetchone()
            if not all((usage,select_runs,select_notices)):
                return {"status":"BLOCKED","reason":"Required read permissions missing"}
            if any((delete_runs,delete_notices,create_schema,truncate_runs,truncate_notices)):
                return {"status":"BLOCKED","reason":"Excess database privileges"}
            writes=(insert_runs,update_runs,insert_notices,update_notices)
            if (reader and any(writes)) or (not reader and not all(writes)):
                return {"status":"BLOCKED","reason":"Role privileges do not match assignment"}
        return {"status":"PASS","role":"reader" if reader else "worker","read_only_probe":True,
                "scheduler_activation_verified":False,"live_discovery_verified":False}
    except Exception:
        return {"status":"BLOCKED","reason":"Dedicated database configuration or connection unavailable"}


def main():
    """Run a single role preflight without requiring both secrets in one runtime."""
    import argparse
    import json
    import os
    parser = argparse.ArgumentParser(description="Commerce staging database readiness")
    parser.add_argument("--role", choices=("worker", "reader"), required=True)
    args = parser.parse_args()
    result = check_database(os.environ, reader=args.role == "reader")
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1

if __name__ == "__main__":
    raise SystemExit(main())
