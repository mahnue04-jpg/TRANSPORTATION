"""Prepare-only review of supplied opportunity records; no source discovery or outreach."""
from itertools import islice
from .commerce_growth_dispatch import dispatch
from .commerce_growth_decisions import review_opportunities

MAX_BATCH = 1000

def run_buyer_review_job(ledger, *, scope, now, supplied_reviews, enabled=False):
    if not enabled:
        return {"status":"DISABLED","external_actions_authorized":False}
    report = None
    def handler():
        nonlocal report
        records = list(islice(iter(supplied_reviews), MAX_BATCH + 1))
        if len(records) > MAX_BATCH:
            raise ValueError("Review batch exceeds limit")
        report = review_opportunities(records, now=now)
        return {
            "observed":len(records),
            "qualified":len(report["review_queue"])+report["deferred_count"],
            "held":len(report["held_or_excluded"]),
            "errors":0,
        }
    result = dispatch(ledger,scope=scope,job="buyer_review",now=now,handler=handler)
    return {
        **result,
        "review_report":report if result["status"]=="SUCCEEDED" else None,
        "source_mode":"supplied_unverified_records",
        "source_authentication_performed":False,
        "live_discovery_performed":False,
        "external_actions_authorized":False,
        "spending_authorized":False,
    }
