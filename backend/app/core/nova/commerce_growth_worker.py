"""One-shot staging worker. External scheduler must invoke this explicitly."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from .commerce_growth_dispatch import run_website_job
from .commerce_growth_buyer_job import run_buyer_review_job
from .commerce_growth_ledger import ExecutionLedger
from .commerce_growth_readonly import owner_scope

def run_once(env, *, now=None, fetcher=None, supplied_reviews=None):
    if (env.get("APP_ENV") != "staging" or env.get("AMICOR_ENVIRONMENT") != "staging"
            or env.get("NOVA_COMMERCE_GROWTH_WORKER_ENABLED") != "true"):
        return {"status":"DISABLED"}
    job = env.get("NOVA_COMMERCE_GROWTH_JOB", "website_audit")
    if job not in {"website_audit", "buyer_review"}:
        return {"status":"CONFIGURATION_REQUIRED"}
    flag = "NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED" if job == "website_audit" else "NOVA_COMMERCE_GROWTH_BUYER_REVIEW_ENABLED"
    if env.get(flag) != "true":
        return {"status":"DISABLED"}
    org = env.get("NOVA_COMMERCE_GROWTH_OWNER_ORG", "").strip()
    uid = env.get("NOVA_COMMERCE_GROWTH_OWNER_USER_ID", "").strip()
    path = Path(env.get("NOVA_COMMERCE_GROWTH_LEDGER", ""))
    if not org or not uid or not path.is_absolute() or not path.is_file():
        return {"status":"CONFIGURATION_REQUIRED"}
    if job == "buyer_review" and supplied_reviews is None:
        return {"status":"CONFIGURATION_REQUIRED"}
    if job == "website_audit" and fetcher is None and env.get("NOVA_COMMERCE_GROWTH_PUBLIC_FETCH_ENABLED") != "true":
        return {"status":"DISABLED"}
    ledger = ExecutionLedger(path)
    if job == "buyer_review":
        return run_buyer_review_job(ledger, scope=owner_scope(org, uid),
                                    now=now or datetime.now(timezone.utc),
                                    supplied_reviews=supplied_reviews, enabled=True)
    return run_website_job(ledger, scope=owner_scope(org, uid),
                           now=now or datetime.now(timezone.utc),
                           enabled=True, fetcher=fetcher)

def main():
    result = run_once(os.environ)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in {"SUCCEEDED","DUPLICATE_SUPPRESSED"} else 1

if __name__ == "__main__":
    raise SystemExit(main())
