"""Scoped lead summary prioritization with aggregate execution evidence only."""
from .commerce_growth_dispatch import dispatch
from .commerce_growth_lead_summary import review_lead_summary

def run_lead_summary_review(ledger, *, scope, now, snapshot, enabled=False):
    if enabled is not True:
        return {"status":"DISABLED"}
    try:
        report=review_lead_summary(snapshot)
    except ValueError:
        return {"status":"CONFIGURATION_REQUIRED"}
    def handler():
        return {"observed":report["consented_inquiry_records"],"qualified":0,
                "held":report["consented_inquiry_records"],"errors":0}
    result=dispatch(ledger,scope=scope,job="lead_summary_review",now=now,handler=handler)
    return {**result,"report":report if result["status"]=="SUCCEEDED" else None,
            "source_mode":"supplied_unverified","revenue_verified":False,
            "external_actions_authorized":False}
