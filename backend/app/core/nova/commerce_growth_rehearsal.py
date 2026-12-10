"""Offline execution-to-reporting rehearsal; never touches configured runtime storage."""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from .commerce_growth_worker import run_once
from .commerce_growth_ledger import ExecutionLedger
from .commerce_growth_readonly import ReadOnlyLedger, owner_scope
from .commerce_growth_central import central_growth_summary

def rehearse():
    now = datetime(2026, 12, 4, 6, tzinfo=timezone.utc)
    calls = []
    def fixture_fetch(url):
        calls.append(url)
        return 200, "<html><head><title>Synthetic rehearsal</title></head></html>"
    with TemporaryDirectory(prefix="nova-growth-rehearsal-") as directory:
        path = Path(directory) / "rehearsal.sqlite3"
        ExecutionLedger(path)
        env = {
            "APP_ENV":"staging", "AMICOR_ENVIRONMENT":"staging",
            "NOVA_COMMERCE_GROWTH_WORKER_ENABLED":"true",
            "NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED":"true",
            "NOVA_COMMERCE_GROWTH_OWNER_ORG":"synthetic-org",
            "NOVA_COMMERCE_GROWTH_OWNER_USER_ID":"synthetic-owner",
            "NOVA_COMMERCE_GROWTH_LEDGER":str(path),
        }
        first = run_once(env, now=now, fetcher=fixture_fetch)
        duplicate = run_once(env, now=now, fetcher=fixture_fetch)
        second = run_once(env, now=now+timedelta(hours=2), fetcher=fixture_fetch)
        reader = ReadOnlyLedger(path)
        summary = central_growth_summary(reader, authorized_scope=owner_scope("synthetic-org","synthetic-owner"), now=now+timedelta(hours=2))
        isolated = central_growth_summary(reader, authorized_scope=owner_scope("synthetic-org","other-owner"), now=now)
        checks = {
            "first_completed": first["status"]=="SUCCEEDED",
            "duplicate_suppressed": duplicate["status"]=="DUPLICATE_SUPPRESSED",
            "next_period_completed": second["status"]=="SUCCEEDED",
            "exactly_four_fixture_fetches": len(calls)==4,
            "two_successful_ledger_records": summary["execution_counts"]=={"RUNNING":0,"SUCCEEDED":2,"FAILED":0},
            "other_owner_isolated": isolated["recent_record_count"]==0,
            "live_claims_disabled": all(summary[k] is False for k in (
                "live_activity_verified","payment_verification_performed",
                "scheduler_activation_verified","owner_authentication_performed",
                "external_actions_authorized","production_ready")),
        }
        return {"status":"PASS" if all(checks.values()) else "FAIL",
                "checks":checks, "synthetic":True, "network_access_performed":False,
                "scheduler_activation_verified":False, "external_actions_authorized":False,
                "summary":summary}

def main():
    result = rehearse()
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"]=="PASS" else 1

if __name__ == "__main__":
    raise SystemExit(main())
