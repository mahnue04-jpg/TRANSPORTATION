from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.core.nova.v3.autopilot_staging_guard import inspect_configuration, two_hour_period


def config():
    return {
        "APP_ENV": "staging",
        "NOVA_WORK_AUTOPILOT_STAGING_ENABLED": "true",
        "NOVA_WORK_AUTOPILOT_TWO_HOUR_STAGING": "true",
        "NOVA_WORK_AUTOPILOT_APPROVED_DATABASE": "isolated_work_test",
        "NOVA_WORK_AUTOPILOT_OWNER_ORG_ID": "org-test",
        "NOVA_WORK_AUTOPILOT_OWNER_USER_ID": "owner-test",
    }


def test_twelve_unique_slots_and_restart_stability():
    start = datetime(2026, 12, 3, tzinfo=timezone.utc)
    slots = []
    for hour in range(24):
        at = start + timedelta(hours=hour)
        plan = inspect_configuration(config(), at=at)
        assert plan["status"] == "READY_TO_ATTEMPT_STAGING_CYCLE"
        assert plan["local_period"] == two_hour_period(at)
        assert two_hour_period(at) == two_hour_period(at + timedelta(minutes=59))
        slots.append(plan["local_period"])
    assert len(set(slots)) == 12
    assert two_hour_period(start + timedelta(days=1)) not in slots


def test_dst_does_not_change_utc_slot():
    tz = ZoneInfo("America/Chicago")
    for fold in (0, 1):
        local = datetime(2026, 11, 1, 1, 30, tzinfo=tz, fold=fold)
        assert two_hour_period(local) == two_hour_period(local.astimezone(timezone.utc))
    assert two_hour_period(datetime(2026, 11, 1, 5, 59, tzinfo=timezone.utc)) != two_hour_period(datetime(2026, 11, 1, 6, 0, tzinfo=timezone.utc))


def test_naive_timestamp_rejected():
    with pytest.raises(ValueError):
        two_hour_period(datetime(2026, 12, 3))


@pytest.mark.parametrize("key,value", [
    ("APP_ENV", "production"),
    ("NOVA_WORK_AUTOPILOT_STAGING_ENABLED", "false"),
    ("NOVA_WORK_AUTOPILOT_OWNER_USER_ID", ""),
    ("NOVA_WORK_AUTOPILOT_APPROVED_DATABASE", "amicor-prod"),
])
def test_two_hour_mode_never_bypasses_guard(key, value):
    settings = config()
    settings[key] = value
    plan = inspect_configuration(settings, at=datetime(2026, 12, 3, tzinfo=timezone.utc))
    assert plan["status"] == "BLOCKED"
    assert plan["production_release_authorized"] is False
    assert plan["external_submission_allowed"] is False


def test_legacy_schedule_remains_default():
    settings = config()
    del settings["NOVA_WORK_AUTOPILOT_TWO_HOUR_STAGING"]
    at = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
    assert inspect_configuration(settings, at=at)["status"] == "BLOCKED"
    at = datetime(2026, 12, 3, 11, tzinfo=timezone.utc)
    assert inspect_configuration(settings, at=at)["status"] == "READY_TO_ATTEMPT_STAGING_CYCLE"
