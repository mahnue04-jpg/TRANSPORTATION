"""Explicit staging-only Work & Revenue scheduled discovery entrypoint.

Safe by default: configuration preflight happens BEFORE creating a database
engine or contacting any opportunity source. Do not add a Render cron until
the owner approves its exact staging service, cost, and verified identity.
"""
from __future__ import annotations

import json
import os
from app.core.nova.v3.autopilot_staging_guard import inspect_configuration


def main() -> int:
    if os.environ.get('NOVA_WORK_OWNER_VERIFICATION_ATTESTED') == 'true':
        from scripts.nova_work_isolated_owner_verify import main as verification_main
        return verification_main()
    if os.environ.get('NOVA_WORK_OWNER_ENROLLMENT_APPROVED') == 'true':
        from scripts.nova_work_isolated_owner import main as enrollment_main
        return enrollment_main()
    if os.environ.get('NOVA_WORK_ISOLATED_SCHEMA_INIT') == 'true':
        from scripts.nova_work_isolated_schema import main as schema_main
        return schema_main()
    if os.environ.get('NOVA_WORK_ISOLATED_PREFLIGHT_ONLY') == 'true':
        from scripts.nova_work_isolated_preflight import main as preflight_main
        return preflight_main()
    config = {
        key: str(os.environ.get(key) or "") for key in (
            "APP_ENV", "AMICOR_ENVIRONMENT", "ENVIRONMENT",
            "NOVA_WORK_AUTOPILOT_STAGING_ENABLED",
            "NOVA_WORK_AUTOPILOT_TWO_HOUR_STAGING",
            "NOVA_WORK_AUTOPILOT_APPROVED_DATABASE",
            "NOVA_WORK_AUTOPILOT_OWNER_ORG_ID",
            "NOVA_WORK_AUTOPILOT_OWNER_USER_ID",
        )
    }
    preflight = inspect_configuration(config)
    if preflight["status"] == "BLOCKED":
        print(json.dumps(preflight, sort_keys=True))
        return 0
    # This import is intentionally AFTER the staging-only fail-closed guard.
    from app.db.session import engine
    from app.core.nova.v3.scheduled_autopilot import run_staging_cycle
    result = run_staging_cycle(engine, config=config)
    print(json.dumps(result, sort_keys=True))
    if result.get("status") in {"STAGING_CYCLE_COMPLETED", "SOURCE_UNAVAILABLE", "ALREADY_RECORDED"}:
        from scripts.nova_work_staging_readback import readback
        evidence = readback(engine, config, result["period"])
        print(json.dumps(evidence, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
