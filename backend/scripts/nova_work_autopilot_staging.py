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
    import hashlib
    import hmac
    import re
    import urllib.request
    key = os.getenv("NOVA_WORK_REVENUE_EVIDENCE_KEY", "")
    if os.getenv("NOVA_WORK_REVENUE_EVIDENCE_BRIDGE_ENABLED") != "true":
        return
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        print("WR_HQ_EVIDENCE_CONFIGURATION_REQUIRED", flush=True)
        return
    try:
        db = evidence["database_identity"]
        persisted = evidence["persistent_execution_records"]
        q = evidence["mandatory_qualification_results"]
        counts = q["qualification_counts"] if q["selected_count"] else {}
        external = evidence["external_submission"]
        if (evidence["cycle_status"] != "STAGING_CYCLE_COMPLETED" or not db["verified"] or not db["owner_verified"]
                or persisted["period_marker_count"] != 1 or persisted["period_marker_status"] != "PREPARED"
                or external["enabled"] or external["cycle_external_submission"] or external["env_nova_v3_external_submission_enabled"]):
            print("WR_HQ_EVIDENCE_NOT_ELIGIBLE", flush=True)
            return
        payload = {
            "period": evidence["scheduler_execution_period"], "observed_at": evidence["emitted_at"],
            "source_status": evidence["live_search_status"],
            "stored": persisted["stored_live_opportunities"], "observed": sum(evidence["source_discovery_counts"].values()),
            "selected": q["selected_count"], "qualified": counts.get("QUALIFIED", 0),
            "needs_review": counts.get("NEEDS_OWNER_REVIEW", 0), "ready": q["ready_for_owner_review_count"],
            "persisted": persisted["persisted_rows"], "sam_http": evidence["federal_discovery"]["http_status"],
            "external_submission": False,
        }
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        signature = hmac.new(bytes.fromhex(key), raw, hashlib.sha256).hexdigest()
        url = "https://nova-central-intelligence-staging.onrender.com/api/nova/work/enterprise/work-revenue-evidence"
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        request = urllib.request.Request(url, data=raw, method="POST", headers={"Content-Type": "application/json", "X-Nova-Evidence-Signature": signature})
        # Free-tier HQ may take longer than 15 seconds to start. Retry only
        # explicit pre-delivery failures; ambiguous POST outcomes need receiver
        # idempotency before retrying.
        import time
        import urllib.error
        opener = urllib.request.build_opener(NoRedirect())
        for attempt in range(3):
            try:
                with opener.open(request, timeout=60) as response:
                    result = json.loads(response.read(2048))
                    if response.status != 200 or result.get("accepted") is not True:
                        raise ValueError("not accepted")
                print("WR_HQ_EVIDENCE_ACCEPTED", flush=True)
                break
            except urllib.error.HTTPError as exc:
                print(f"WR_HQ_EVIDENCE_HTTP_{exc.code}", flush=True)
                # Only retry explicit throttling; other errors may be ambiguous.
                if exc.code != 429 or attempt == 2:
                    raise
                time.sleep(2 ** (attempt + 1))
            except urllib.error.URLError as exc:
                if not isinstance(exc.reason, ConnectionRefusedError) or attempt == 2:
                    raise
                time.sleep(2 ** (attempt + 1))
    except Exception:
        # Discovery persists locally before reporting; no secret or request data in logs.
        print("WR_HQ_EVIDENCE_DELIVERY_UNAVAILABLE", flush=True)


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
