"""Explicit staging-only Work & Revenue scheduled discovery entrypoint.

Safe by default: configuration preflight happens BEFORE creating a database
engine or contacting any opportunity source. Do not add a Render cron until
the owner approves its exact staging service, cost, and verified identity.

Every completed/blocked cycle prints a sanitized
WR_HOSTED_ACCEPTANCE_EVIDENCE_V1 JSON line for Render log retrieval.
"""
from __future__ import annotations

import json
import os
from app.core.nova.v3.autopilot_staging_guard import inspect_configuration
from app.core.nova.v3.hosted_cycle_evidence import (
    build_hosted_acceptance_evidence,
    emit_hosted_acceptance_evidence,
)


def _emit_evidence(*, cycle_result=None, readback=None, config=None) -> None:
    evidence = build_hosted_acceptance_evidence(
        cycle_result=cycle_result,
        readback=readback,
        config=config,
    )
    if (cycle_result or {}).get('status') == 'BLOCKED':
        # Keep blocked CLI stdout a single JSON object; diagnostics remain in stderr logs.
        import sys
        print(emit_hosted_acceptance_evidence(evidence), file=sys.stderr, flush=True)
        return
    print(emit_hosted_acceptance_evidence(evidence), flush=True)
    _publish_hq_evidence(evidence)


def _publish_hq_evidence(evidence) -> None:
    """Publish signed aggregate evidence from the already-completed scheduled run."""
    from app.core.nova.v3.hq_evidence_bridge import publish_hq_evidence

    # Durable outbox + allowlisted URL + bounded cold-start retries live in the bridge.
    publish_hq_evidence(evidence)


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
        _emit_evidence(cycle_result=preflight, config=config)
        return 0
    # This import is intentionally AFTER the staging-only fail-closed guard.
    from app.db.session import engine
    from app.core.nova.v3.scheduled_autopilot import run_staging_cycle
    result = run_staging_cycle(engine, config=config)
    print(json.dumps(result, sort_keys=True, default=str))
    readback_payload = None
    if result.get("status") in {"STAGING_CYCLE_COMPLETED", "SOURCE_UNAVAILABLE", "ALREADY_RECORDED"}:
        from scripts.nova_work_staging_readback import readback
        readback_payload = readback(engine, config, result["period"])
        print(json.dumps(readback_payload, sort_keys=True, default=str))
    _emit_evidence(cycle_result=result, readback=readback_payload, config=config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
