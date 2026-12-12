"""One scheduled tick for the independent staging revenue worker.

No internal loop, no provisioning, and no external submission. The hosting
scheduler must invoke this entry point explicitly.
"""
import json
import os
from datetime import datetime, timezone
from .commerce_growth_worker import run_once
from .commerce_growth_deployment_preflight import check_database

JOBS = ("website_audit", "sam_discovery", "search_review", "lead_summary_review")
FLAGS = {
    "website_audit": "NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED",
    "sam_discovery": "NOVA_COMMERCE_GROWTH_SAM_ENABLED",
    "search_review": "NOVA_COMMERCE_GROWTH_SEARCH_REVIEW_ENABLED",
    "lead_summary_review": "NOVA_COMMERCE_GROWTH_LEAD_SUMMARY_ENABLED",
}

def run_tick(env, *, now=None, runner=run_once, preflight=check_database):
    if (env.get("APP_ENV")!="staging"
            or env.get("AMICOR_ENVIRONMENT")!="staging"
            or env.get("NOVA_COMMERCE_GROWTH_WORKER_ENABLED")!="true"
            or env.get("NOVA_COMMERCE_GROWTH_SCHEDULER_ENABLED")!="true"):
        return {"status":"DISABLED","jobs":[]}
    if env.get("NOVA_COMMERCE_GROWTH_STORAGE")!="postgres":
        return {"status":"CONFIGURATION_REQUIRED","jobs":[]}
    clock=now or datetime.now(timezone.utc)
    if clock.utcoffset() is None:
        raise ValueError("Timezone-aware clock required")
    if any(env.get(FLAGS[job]) == "true" for job in JOBS):
        try:
            ready = preflight(env, reader=False).get("status") == "PASS"
        except Exception:
            ready = False
        if not ready:
            return {"status":"CONFIGURATION_REQUIRED","jobs":[],
                    "database_preflight":"BLOCKED","scheduler_activation_verified":False}
    results=[]
    for job in JOBS:
        if env.get(FLAGS[job])!="true":
            continue
        # Search performance is reviewed at most once per six-hour UTC slot.
        if job=="search_review" and clock.astimezone(timezone.utc).hour % 6 != 0:
            continue
        if job=="lead_summary_review":
            mode=env.get("NOVA_COMMERCE_GROWTH_LEAD_DATA_MODE","live")
            live=env.get("NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED")=="true"
            staging=env.get("NOVA_COMMERCE_GROWTH_LEAD_STAGING_READ_ENABLED")=="true"
            if (env.get("NOVA_COMMERCE_GROWTH_LEAD_MACHINE_FETCH_ENABLED")!="true"
                    or mode not in {"staging","live"}
                    or (mode=="staging" and (not staging or live))
                    or (mode=="live" and (not live or staging))):
                results.append({"job":job,"status":"CONFIGURATION_REQUIRED"})
                continue
        try:
            result=runner({**env,"NOVA_COMMERCE_GROWTH_JOB":job},now=clock)
            status=result["status"]
            if status not in {"SUCCEEDED","DUPLICATE_SUPPRESSED","FAILED","DISABLED","CONFIGURATION_REQUIRED"}:
                status="FAILED"
        except Exception:
            status="FAILED"
        results.append({"job":job,"status":status})
    ok=bool(results) and all(r["status"] in {"SUCCEEDED","DUPLICATE_SUPPRESSED"} for r in results)
    # A configured search-only tick outside its scheduled window is a normal no-op.
    idle = not results and any(env.get(FLAGS[job]) == "true" for job in JOBS)
    central_ops=None
    if env.get("NOVA_CENTRAL_OPS_CYCLE_ENABLED")=="true":
        try:
            from .central_ops_cycle import run_ops_cycle
            from .central_owner_ops import OwnerOpsStore
            org=(env.get("NOVA_CENTRAL_OWNER_ORG") or env.get("NOVA_COMMERCE_GROWTH_OWNER_ORG") or "").strip()
            uid=(env.get("NOVA_CENTRAL_OWNER_USER_ID") or env.get("NOVA_COMMERCE_GROWTH_OWNER_USER_ID") or "").strip()
            db_path=(env.get("NOVA_CENTRAL_OWNER_OPS_DATABASE") or "").strip()
            if org and uid and db_path:
                central_ops=run_ops_cycle(
                    OwnerOpsStore(db_path),
                    organization_id=org,
                    owner_user_id=uid,
                    env=env,
                )
            else:
                central_ops={"status":"CONFIGURATION_REQUIRED"}
        except Exception:
            central_ops={"status":"FAILED"}
    return {"status":"SUCCEEDED" if ok else ("NOT_DUE" if idle else "INCOMPLETE"),"jobs":results,
            "generated_at":clock.astimezone(timezone.utc).isoformat(),
            "external_submission_authorized":False,"spending_authorized":False,
            "scheduler_activation_verified":False,
            "central_ops_cycle":central_ops,
            "new_scheduler_created":False}

def main():
    result=run_tick(os.environ)
    print(json.dumps(result,sort_keys=True))
    return 0 if result["status"] in {"SUCCEEDED", "NOT_DUE"} else 1

if __name__=="__main__":
    raise SystemExit(main())
