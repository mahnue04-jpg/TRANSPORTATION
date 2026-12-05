"""Create a pending, non-login staging owner record only after explicit approval."""
import json
import os
from uuid import UUID

from scripts.nova_work_isolated_preflight import EXPECTED_DATABASE, check_environment


def enrollment_config(env):
    if (not check_environment(env)
            or env.get("NOVA_WORK_ISOLATED_PREFLIGHT_ONLY") != "true"
            or env.get("NOVA_WORK_ISOLATED_SCHEMA_INIT") != "false"
            or env.get("NOVA_WORK_OWNER_ENROLLMENT_APPROVED") != "true"):
        raise ValueError("Enrollment configuration not authorized")
    email = env.get("NOVA_WORK_OWNER_ENROLLMENT_EMAIL", "").strip().lower()
    if email != "mahnue04@gmail.com":
        raise ValueError("Owner not in approved operator allowlist")
    org = str(UUID(env.get("NOVA_WORK_AUTOPILOT_OWNER_ORG_ID", "")))
    owner = str(UUID(env.get("NOVA_WORK_AUTOPILOT_OWNER_USER_ID", "")))
    if org == owner or UUID(org).int == 0 or UUID(owner).int == 0:
        raise ValueError("Invalid distinct staging identities")
    return email, org, owner


def main():
    try:
        email, org, owner = enrollment_config(os.environ)
    except ValueError:
        print(json.dumps({"status": "BLOCKED", "reason": "enrollment_configuration"}))
        return 1
    from sqlalchemy import select, text, or_
    from app.db.session import engine
    from app.db.models import User

    if engine.dialect.name != "postgresql" or engine.url.database != EXPECTED_DATABASE:
        raise RuntimeError("Database identity mismatch")
    table = User.__table__
    with engine.begin() as conn:
        if conn.execute(text("SELECT current_database()")).scalar_one() != EXPECTED_DATABASE:
            raise RuntimeError("Database identity mismatch")
        conn.execute(text("SET LOCAL lock_timeout = '5s'"))
        conn.execute(text("SET LOCAL statement_timeout = '30s'"))
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('nova-work-owner-enrollment-602'))"))
        rows = conn.execute(select(table).where(or_(
            table.c.id == owner, table.c.email == email,
            table.c.organization_id == org))).mappings().all()
        if rows:
            if (len(rows) != 1 or rows[0]["id"] != owner
                    or rows[0]["email"] != email or rows[0]["organization_id"] != org
                    or rows[0]["is_active"] or rows[0]["is_verified"]):
                raise RuntimeError("Existing identity conflict; operator review required")
        else:
            conn.execute(table.insert().values(
                id=owner, email=email, organization_id=org,
                organization_name="AMICOR HEALTH ISF LLC",
                display_name="AMICOR staging owner enrollment",
                hashed_password="!disabled-staging-enrollment",
                role="staff", session_role="staff", auth_version=0,
                is_active=False, is_verified=False))
    print(json.dumps({"status": "OWNER_ENROLLMENT_PENDING_VERIFICATION",
                      "owner_user_id": owner, "organization_id": org,
                      "owner_verified": False, "login_enabled": False,
                      "discovery_enabled": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
