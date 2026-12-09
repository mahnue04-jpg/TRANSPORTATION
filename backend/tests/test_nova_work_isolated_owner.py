import pytest

from scripts.nova_work_isolated_owner import enrollment_config


def valid_env():
    return {
        "APP_ENV": "staging",
        "AMICOR_ENVIRONMENT": "staging",
        "DATABASE_URL": "postgresql://example.invalid/nova_work_staging_602",
        "NOVA_WORK_AUTOPILOT_APPROVED_DATABASE": "nova_work_staging_602",
        "NOVA_WORK_AUTOPILOT_STAGING_ENABLED": "false",
        "NOVA_WORK_ISOLATED_PREFLIGHT_ONLY": "true",
        "NOVA_WORK_ISOLATED_SCHEMA_INIT": "false",
        "NOVA_WORK_OWNER_ENROLLMENT_APPROVED": "true",
        "NOVA_WORK_OWNER_ENROLLMENT_EMAIL": "mahnue04@gmail.com",
        "NOVA_WORK_AUTOPILOT_OWNER_ORG_ID": "10000000-0000-4000-8000-000000000001",
        "NOVA_WORK_AUTOPILOT_OWNER_USER_ID": "10000000-0000-4000-8000-000000000002",
    }


def test_approved_enrollment_configuration():
    env = valid_env()
    assert enrollment_config(env) == (
        env["NOVA_WORK_OWNER_ENROLLMENT_EMAIL"],
        env["NOVA_WORK_AUTOPILOT_OWNER_ORG_ID"],
        env["NOVA_WORK_AUTOPILOT_OWNER_USER_ID"],
    )


@pytest.mark.parametrize("key,value", [
    ("ENVIRONMENT", "production"),
    ("NOVA_WORK_AUTOPILOT_STAGING_ENABLED", "true"),
    ("NOVA_WORK_ISOLATED_PREFLIGHT_ONLY", "false"),
    ("NOVA_WORK_ISOLATED_SCHEMA_INIT", "true"),
    ("NOVA_WORK_OWNER_ENROLLMENT_APPROVED", "false"),
    ("NOVA_WORK_OWNER_ENROLLMENT_EMAIL", "unauthorized@example.invalid"),
    ("NOVA_WORK_AUTOPILOT_APPROVED_DATABASE", "production"),
    ("NOVA_WORK_AUTOPILOT_OWNER_ORG_ID", "global"),
    ("NOVA_WORK_AUTOPILOT_OWNER_USER_ID", "not-a-uuid"),
    ("NOVA_WORK_AUTOPILOT_OWNER_USER_ID", "00000000-0000-0000-0000-000000000000"),
    ("NOVA_WORK_AUTOPILOT_OWNER_USER_ID", "10000000-0000-4000-8000-000000000001"),
    ("DATABASE_URL", ""),
])
def test_reject_unsafe_configuration(key, value):
    env = valid_env()
    env[key] = value
    with pytest.raises(ValueError):
        enrollment_config(env)


def test_missing_approval():
    env = valid_env()
    del env["NOVA_WORK_OWNER_ENROLLMENT_APPROVED"]
    with pytest.raises(ValueError):
        enrollment_config(env)
