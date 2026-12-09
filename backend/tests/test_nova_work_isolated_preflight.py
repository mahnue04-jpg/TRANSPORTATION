from scripts.nova_work_isolated_preflight import check_environment


def valid_environment():
    return {
        "APP_ENV": "staging",
        "AMICOR_ENVIRONMENT": "staging",
        "NOVA_WORK_AUTOPILOT_STAGING_ENABLED": "false",
        "NOVA_WORK_AUTOPILOT_APPROVED_DATABASE": "nova_work_staging_602",
        "DATABASE_URL": "postgresql://example.invalid/nova_work_staging_602",
    }


def test_valid_staging():
    assert check_environment(valid_environment())


def test_conflicting_environment():
    env = valid_environment()
    env["ENVIRONMENT"] = "production"
    assert not check_environment(env)


def test_missing_environment_labels():
    env = valid_environment()
    env.pop("APP_ENV")
    env.pop("AMICOR_ENVIRONMENT")
    assert not check_environment(env)


def test_discovery_enabled():
    env = valid_environment()
    env["NOVA_WORK_AUTOPILOT_STAGING_ENABLED"] = "true"
    assert not check_environment(env)


def test_discovery_switch_missing():
    env = valid_environment()
    env.pop("NOVA_WORK_AUTOPILOT_STAGING_ENABLED")
    assert not check_environment(env)


def test_wrong_database():
    env = valid_environment()
    env["NOVA_WORK_AUTOPILOT_APPROVED_DATABASE"] = "amicor-prod"
    assert not check_environment(env)


def test_missing_database_url():
    env = valid_environment()
    env.pop("DATABASE_URL")
    assert not check_environment(env)
