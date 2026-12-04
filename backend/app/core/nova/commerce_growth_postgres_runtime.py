"""Fail-closed runtime connection factory for a dedicated staging database."""
from urllib.parse import urlsplit

def runtime_connection_factory(env):
    if (env.get("APP_ENV")!="staging" or env.get("AMICOR_ENVIRONMENT")!="staging"
            or env.get("NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED")!="true"):
        raise ValueError("Staging authorization required")
    dsn=env.get("NOVA_COMMERCE_GROWTH_POSTGRES_DSN","")
    expected_host=env.get("NOVA_COMMERCE_GROWTH_POSTGRES_HOST","")
    expected_db=env.get("NOVA_COMMERCE_GROWTH_POSTGRES_DATABASE","")
    expected_user=env.get("NOVA_COMMERCE_GROWTH_POSTGRES_USER","")
    if not all(isinstance(v,str) and v.strip() for v in (dsn,expected_host,expected_db,expected_user)):
        raise ValueError("Dedicated database configuration required")
    try:
        from psycopg.conninfo import conninfo_to_dict
        from psycopg import connect
        parts=conninfo_to_dict(dsn)
        if (parts.get("host")!=expected_host or parts.get("dbname")!=expected_db
                or parts.get("user")!=expected_user or parts.get("sslmode")!="verify-full"
                or not expected_db.startswith("nova_commerce_staging")
                or not expected_user.startswith("nova_commerce_staging")
                or any(k in parts for k in ("service","servicefile","hostaddr","options","passfile"))
                or "," in expected_host):
            raise ValueError("Database identity mismatch")
    except Exception:
        raise ValueError("Invalid dedicated database configuration") from None

    def factory():
        db=None
        try:
            db=connect(dsn,connect_timeout=5,autocommit=False)
            with db.cursor() as cur:
                cur.execute("SELECT current_database(), current_user")
                if cur.fetchone()!=(expected_db,expected_user):
                    raise ValueError("Database identity mismatch")
            db.rollback()
            return db
        except Exception:
            if db is not None:
                db.close()
            raise RuntimeError("Dedicated staging database unavailable") from None
    return factory
