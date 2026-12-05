"""Staging-only supplied financial evidence review; ledger stores counts only."""
from .commerce_growth_dispatch import dispatch
from .commerce_growth_financial_pipeline import reconcile_financial_batch

def run_revenue_review(ledger, *, scope, now, records, catalog, enabled=False):
    if enabled is not True:
        return {"status":"DISABLED"}
    if not isinstance(records,(list,tuple)) or len(records)>1000:
        return {"status":"CONFIGURATION_REQUIRED"}
    def handler():
        report=reconcile_financial_batch(records,catalog=catalog)
        observed=report["candidate_count"]+report["held_charge_count"]+report["invalid_record_count"]
        return {"observed":observed,"qualified":0,"held":observed,"errors":0}
    result=dispatch(ledger,scope=scope,job="revenue_review",now=now,handler=handler)
    return {**result,"source_mode":"supplied_unverified","verified_revenue_cents":None,
            "first_external_revenue_verified":False,"external_actions_authorized":False}
