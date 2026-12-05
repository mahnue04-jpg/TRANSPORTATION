"""Record operator-attested mailbox confirmation in the isolated staging database.

The mailbox challenge is checked outside this process by the authorized operator.
The receipt identifier is audit metadata, not a secret or an authentication token.
Deployment approval is required before recording the attestation.
"""
import json
import os

from scripts.nova_work_isolated_preflight import EXPECTED_DATABASE, check_environment

OWNER_ID = "9cf2a583-7b16-4c72-b214-6ab4d9386022"
ORG_ID = "7ed9a152-0f34-4cb9-a5ec-f87e8c2a6021"
EMAIL = "mahnue04@gmail.com"
RECEIPT = "1a2484816a76b12c"


def authorized(env):
    return (check_environment(env)
            and env.get("NOVA_WORK_ISOLATED_PREFLIGHT_ONLY") == "true"
            and env.get("NOVA_WORK_ISOLATED_SCHEMA_INIT") == "false"
            and env.get("NOVA_WORK_OWNER_ENROLLMENT_APPROVED") == "false"
            and env.get("NOVA_WORK_OWNER_VERIFICATION_ATTESTED") == "true"
            and env.get("NOVA_WORK_OWNER_VERIFICATION_RECEIPT") == RECEIPT
            and env.get("NOVA_WORK_OWNER_ENROLLMENT_EMAIL") == EMAIL
            and env.get("NOVA_WORK_AUTOPILOT_OWNER_USER_ID") == OWNER_ID
            and env.get("NOVA_WORK_AUTOPILOT_OWNER_ORG_ID") == ORG_ID)


def main():
    if not authorized(os.environ):
        print(json.dumps({"status": "BLOCKED", "reason": "verification_configuration"}))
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
            table.c.id == OWNER_ID, table.c.email == EMAIL,
            table.c.organization_id == ORG_ID)).with_for_update()).mappings().all()
        if len(rows) != 1:
            raise RuntimeError("Missing or conflicting owner identity")
        row = rows[0]
        if (row["id"] != OWNER_ID or row["email"] != EMAIL
                or row["organization_id"] != ORG_ID
                or row["organization_name"] != "AMICOR HEALTH ISF LLC"
                or row["hashed_password"] != "!disabled-staging-enrollment"
                or row["role"] != "staff" or row["session_role"] != "staff"
                or bool(row["is_active"]) != bool(row["is_verified"])):
            raise RuntimeError("Unexpected owner record; operator review required")
        already = bool(row["is_verified"])
        if not already:
            result = conn.execute(table.update().where(
                table.c.id == OWNER_ID, table.c.organization_id == ORG_ID,
                table.c.is_active.is_(False), table.c.is_verified.is_(False)
            ).values(is_active=True, is_verified=True))
            if result.rowcount != 1:
                raise RuntimeError("Verification update did not affect exactly one row")
        saved = conn.execute(select(table).where(table.c.id == OWNER_ID)).mappings().one()
        if not (saved["is_active"] and saved["is_verified"]
                and saved["hashed_password"] == "!disabled-staging-enrollment"):
            raise RuntimeError("Verification readback failed")
    print(json.dumps({"status": "OWNER_VERIFICATION_RECORDED",
                      "owner_user_id": OWNER_ID, "organization_id": ORG_ID,
                      "owner_verified": True, "password_login_enabled": False,
                      "already_recorded": already, "discovery_enabled": False,
                      "verification_method": "operator_attested_mailbox_confirmation",
                      "receipt": RECEIPT}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
