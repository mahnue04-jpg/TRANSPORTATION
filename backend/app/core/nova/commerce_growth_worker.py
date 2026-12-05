"""One-shot staging worker. External scheduler must invoke this explicitly."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from .commerce_growth_dispatch import run_website_job
from .commerce_growth_search_job import run_search_review
from .commerce_growth_funnel_job import run_funnel_review
from .commerce_growth_lead_job import run_lead_summary_review, run_machine_lead_review
from .commerce_growth_revenue_job import run_revenue_review
from .commerce_growth_funnel_evidence import parse_funnel_evidence
from .commerce_growth_advisory_job import run_commercial_review
from .commerce_growth_evidence import parse_commercial_evidence
from .commerce_growth_buyer_job import run_buyer_review_job
from .commerce_growth_procurement_job import run_procurement_job
from .commerce_growth_procurement_queue import ProcurementQueue
from .commerce_growth_sam_job import run_sam_job
from .commerce_growth_sam_inbox import SamNoticeInbox
from .commerce_growth_ledger import ExecutionLedger
from .commerce_growth_readonly import owner_scope
from .commerce_growth_postgres_ledger import PostgresExecutionLedger
from .commerce_growth_postgres_sam import PostgresSamInbox
from .commerce_growth_postgres_runtime import runtime_connection_factory

def run_once(env, *, now=None, fetcher=None, supplied_reviews=None, supplied_procurement=None, supplied_commercial=None, commercial_evidence=None, sam_fetcher=None, search_fetcher=None, supplied_funnel=None, funnel_evidence=None, supplied_lead_summary=None, supplied_financial=None, financial_catalog=None, postgres_connect=None, lead_fetcher=None):
    if (env.get("APP_ENV") != "staging" or env.get("AMICOR_ENVIRONMENT") != "staging"
            or env.get("NOVA_COMMERCE_GROWTH_WORKER_ENABLED") != "true"):
        return {"status":"DISABLED"}
    job = env.get("NOVA_COMMERCE_GROWTH_JOB", "website_audit")
    if job not in {"website_audit", "buyer_review", "procurement_review", "sam_discovery", "product_review", "search_review", "funnel_review", "lead_summary_review", "revenue_review"}:
        return {"status":"CONFIGURATION_REQUIRED"}
    flag = {
        "website_audit": "NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED",
        "buyer_review": "NOVA_COMMERCE_GROWTH_BUYER_REVIEW_ENABLED",
        "procurement_review": "NOVA_COMMERCE_GROWTH_PROCUREMENT_ENABLED",
        "sam_discovery": "NOVA_COMMERCE_GROWTH_SAM_ENABLED",
        "product_review": "NOVA_COMMERCE_GROWTH_COMMERCIAL_REVIEW_ENABLED",
        "search_review": "NOVA_COMMERCE_GROWTH_SEARCH_REVIEW_ENABLED",
        "funnel_review": "NOVA_COMMERCE_GROWTH_FUNNEL_REVIEW_ENABLED",
        "lead_summary_review": "NOVA_COMMERCE_GROWTH_LEAD_SUMMARY_ENABLED",
        "revenue_review": "NOVA_COMMERCE_GROWTH_REVENUE_REVIEW_ENABLED",
    }[job]
    if env.get(flag) != "true":
        return {"status":"DISABLED"}
    org = env.get("NOVA_COMMERCE_GROWTH_OWNER_ORG", "").strip()
    uid = env.get("NOVA_COMMERCE_GROWTH_OWNER_USER_ID", "").strip()
    if commercial_evidence is not None:
        if job != "product_review" or supplied_commercial is not None or not org or not uid:
            return {"status":"CONFIGURATION_REQUIRED"}
        try:
            supplied_commercial = parse_commercial_evidence(commercial_evidence, authorized_scope=owner_scope(org, uid))
        except ValueError:
            return {"status":"CONFIGURATION_REQUIRED"}
    if job == "product_review" and (not isinstance(supplied_commercial, (list, tuple)) or not 1 <= len(supplied_commercial) <= 100):
        return {"status":"CONFIGURATION_REQUIRED"}
    if funnel_evidence is not None:
        if job != "funnel_review" or supplied_funnel is not None or not org or not uid:
            return {"status":"CONFIGURATION_REQUIRED"}
        try:
            supplied_funnel = parse_funnel_evidence(funnel_evidence, authorized_scope=owner_scope(org, uid))
        except ValueError:
            return {"status":"CONFIGURATION_REQUIRED"}
    if supplied_funnel is not None and job != "funnel_review":
        return {"status":"CONFIGURATION_REQUIRED"}
    if job == "funnel_review" and (not org or not uid or not isinstance(supplied_funnel,(list,tuple)) or len(supplied_funnel)>10000):
        return {"status":"CONFIGURATION_REQUIRED"}
    if supplied_lead_summary is not None and job != "lead_summary_review":
        return {"status":"CONFIGURATION_REQUIRED"}
    machine_leads = env.get("NOVA_COMMERCE_GROWTH_LEAD_MACHINE_FETCH_ENABLED") == "true"
    lead_secret = ""
    lead_staging = False
    if lead_fetcher is not None and (job != "lead_summary_review" or not machine_leads):
        return {"status":"CONFIGURATION_REQUIRED"}
    if job == "lead_summary_review":
        if not org or not uid:
            return {"status":"CONFIGURATION_REQUIRED"}
        if machine_leads:
            if supplied_lead_summary is not None:
                return {"status":"CONFIGURATION_REQUIRED"}
            import re
            mode = env.get("NOVA_COMMERCE_GROWTH_LEAD_DATA_MODE", "live")
            if mode not in {"staging", "live"}:
                return {"status":"CONFIGURATION_REQUIRED"}
            lead_staging = mode == "staging"
            if lead_staging:
                lead_secret = env.get("NOVA_COMMERCIAL_STAGING_READ_SECRET", "")
                if lead_secret == env.get("NOVA_COMMERCIAL_LEAD_READ_SECRET"):
                    return {"status":"CONFIGURATION_REQUIRED"}
                if env.get("NOVA_COMMERCE_GROWTH_LEAD_STAGING_READ_ENABLED") != "true":
                    return {"status":"DISABLED"}
                if env.get("NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED") == "true":
                    return {"status":"CONFIGURATION_REQUIRED"}
            else:
                if env.get("NOVA_COMMERCE_GROWTH_LEAD_STAGING_READ_ENABLED") == "true":
                    return {"status":"CONFIGURATION_REQUIRED"}
                lead_secret = env.get("NOVA_COMMERCIAL_LEAD_READ_SECRET", "")
                if lead_secret and lead_secret == env.get("NOVA_COMMERCIAL_STAGING_READ_SECRET"):
                    return {"status":"CONFIGURATION_REQUIRED"}
                if env.get("NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED") != "true":
                    return {"status":"DISABLED"}
            if not isinstance(lead_secret,str) or re.fullmatch(r"[a-f0-9]{64}",lead_secret) is None:
                return {"status":"CONFIGURATION_REQUIRED"}
        elif not isinstance(supplied_lead_summary,dict):
            return {"status":"CONFIGURATION_REQUIRED"}
    if (supplied_financial is not None or financial_catalog is not None) and job != "revenue_review":
        return {"status":"CONFIGURATION_REQUIRED"}
    if job == "revenue_review" and (not org or not uid or not isinstance(supplied_financial,(list,tuple)) or len(supplied_financial)>1000 or not isinstance(financial_catalog,dict)):
        return {"status":"CONFIGURATION_REQUIRED"}
    search_token = ""
    if job == "search_review":
        search_token = env.get("NOVA_COMMERCE_GROWTH_SEARCH_ACCESS_TOKEN", "")
        if not org or not uid or not search_token or len(search_token)>8192 or any(c.isspace() for c in search_token):
            return {"status":"CONFIGURATION_REQUIRED"}
        if search_fetcher is None and env.get("NOVA_COMMERCE_GROWTH_SEARCH_LIVE_FETCH_ENABLED") != "true":
            return {"status":"DISABLED"}
    storage = env.get("NOVA_COMMERCE_GROWTH_STORAGE", "sqlite")
    if storage not in {"sqlite", "postgres"}:
        return {"status":"CONFIGURATION_REQUIRED"}
    if storage == "postgres":
        if (not org or not uid or env.get("NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED") != "true"
                or job not in {"sam_discovery", "website_audit", "buyer_review", "product_review", "search_review", "funnel_review", "lead_summary_review", "revenue_review"}):
            return {"status":"CONFIGURATION_REQUIRED"}
        if job == "buyer_review" and supplied_reviews is None:
            return {"status":"CONFIGURATION_REQUIRED"}
        if job == "website_audit" and fetcher is None and env.get("NOVA_COMMERCE_GROWTH_PUBLIC_FETCH_ENABLED") != "true":
            return {"status":"DISABLED"}
        key = env.get("NOVA_COMMERCE_GROWTH_SAM_API_KEY", "")
        if job == "sam_discovery":
            if not key.strip():
                return {"status":"CONFIGURATION_REQUIRED"}
            if sam_fetcher is None and env.get("NOVA_COMMERCE_GROWTH_SAM_LIVE_FETCH_ENABLED") != "true":
                return {"status":"DISABLED"}
        if postgres_connect is None:
            try:
                postgres_connect = runtime_connection_factory(env)
            except ValueError:
                return {"status":"CONFIGURATION_REQUIRED"}
        if not callable(postgres_connect):
            return {"status":"CONFIGURATION_REQUIRED"}
        ledger = PostgresExecutionLedger(postgres_connect, staging_confirmed=True)
        scope = owner_scope(org, uid)
        clock = now or datetime.now(timezone.utc)
        if job == "sam_discovery":
            return run_sam_job(ledger, PostgresSamInbox(postgres_connect, staging_confirmed=True),
                               scope=scope, now=clock, api_key=key, enabled=True, fetcher=sam_fetcher)
        if job == "revenue_review":
            return run_revenue_review(ledger, scope=scope, now=clock, records=supplied_financial, catalog=financial_catalog, enabled=True)
        if job == "lead_summary_review":
            if machine_leads:
                return run_machine_lead_review(ledger, scope=scope, now=clock, secret=lead_secret,
                                               enabled=True, allow_live_read=not lead_staging, fetcher=lead_fetcher,
                                               staging=lead_staging, allow_staging_read=lead_staging)
            return run_lead_summary_review(ledger, scope=scope, now=clock, snapshot=supplied_lead_summary, enabled=True)
        if job == "funnel_review":
            return run_funnel_review(ledger, scope=scope, now=clock, events=supplied_funnel, enabled=True)
        if job == "search_review":
            return run_search_review(ledger, scope=scope, now=clock, token=search_token, enabled=True, fetcher=search_fetcher)
        if job == "product_review":
            return run_commercial_review(ledger, scope=scope, now=clock, supplied_reviews=supplied_commercial, enabled=True)
        if job == "buyer_review":
            return run_buyer_review_job(ledger, scope=scope, now=clock,
                                        supplied_reviews=supplied_reviews, enabled=True)
        return run_website_job(ledger, scope=scope, now=clock, enabled=True, fetcher=fetcher)
    path = Path(env.get("NOVA_COMMERCE_GROWTH_LEDGER", ""))
    if not org or not uid or not path.is_absolute() or not path.is_file():
        return {"status":"CONFIGURATION_REQUIRED"}
    if job == "buyer_review" and supplied_reviews is None:
        return {"status":"CONFIGURATION_REQUIRED"}
    if job == "website_audit" and fetcher is None and env.get("NOVA_COMMERCE_GROWTH_PUBLIC_FETCH_ENABLED") != "true":
        return {"status":"DISABLED"}
    if job == "sam_discovery":
        inbox_path = Path(env.get("NOVA_COMMERCE_GROWTH_SAM_INBOX", ""))
        key = env.get("NOVA_COMMERCE_GROWTH_SAM_API_KEY", "")
        if not key.strip() or not inbox_path.is_absolute() or not inbox_path.is_file() or inbox_path.resolve() == path.resolve():
            return {"status":"CONFIGURATION_REQUIRED"}
        if sam_fetcher is None and env.get("NOVA_COMMERCE_GROWTH_SAM_LIVE_FETCH_ENABLED") != "true":
            return {"status":"DISABLED"}
        return run_sam_job(ExecutionLedger(path), SamNoticeInbox(inbox_path),
                           scope=owner_scope(org, uid), now=now or datetime.now(timezone.utc),
                           api_key=key, enabled=True, fetcher=sam_fetcher)
    if job == "procurement_review":
        queue_path = Path(env.get("NOVA_COMMERCE_GROWTH_PROCUREMENT_QUEUE", ""))
        if (supplied_procurement is None or not queue_path.is_absolute()
                or not queue_path.is_file() or queue_path.resolve() == path.resolve()):
            return {"status":"CONFIGURATION_REQUIRED"}
        return run_procurement_job(ExecutionLedger(path), ProcurementQueue(queue_path),
                                   scope=owner_scope(org, uid),
                                   now=now or datetime.now(timezone.utc),
                                   supplied_records=supplied_procurement, enabled=True)
    ledger = ExecutionLedger(path)
    if job == "revenue_review":
        return run_revenue_review(ledger, scope=owner_scope(org, uid), now=now or datetime.now(timezone.utc), records=supplied_financial, catalog=financial_catalog, enabled=True)
    if job == "lead_summary_review":
        if machine_leads:
            return run_machine_lead_review(ledger, scope=owner_scope(org, uid), now=now or datetime.now(timezone.utc),
                                           secret=lead_secret, enabled=True, allow_live_read=not lead_staging, fetcher=lead_fetcher,
                                               staging=lead_staging, allow_staging_read=lead_staging)
        return run_lead_summary_review(ledger, scope=owner_scope(org, uid), now=now or datetime.now(timezone.utc), snapshot=supplied_lead_summary, enabled=True)
    if job == "funnel_review":
        return run_funnel_review(ledger, scope=owner_scope(org, uid), now=now or datetime.now(timezone.utc), events=supplied_funnel, enabled=True)
    if job == "search_review":
        return run_search_review(ledger, scope=owner_scope(org, uid), now=now or datetime.now(timezone.utc), token=search_token, enabled=True, fetcher=search_fetcher)
    if job == "product_review":
        return run_commercial_review(ledger, scope=owner_scope(org, uid), now=now or datetime.now(timezone.utc), supplied_reviews=supplied_commercial, enabled=True)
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
