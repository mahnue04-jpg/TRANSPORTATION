"""Scoped aggregate funnel review, using supplied evidence only."""
from .commerce_growth_dispatch import dispatch
from .commerce_growth_funnel import funnel_summary

def run_funnel_review(ledger, *, scope, now, events, enabled=False):
    if enabled is not True:
        return {"status":"DISABLED"}
    if not isinstance(events,(list,tuple)) or len(events)>10000:
        return {"status":"CONFIGURATION_REQUIRED"}
    reports=[]
    def handler():
        report=funnel_summary(events,now=now)
        reports.append(report)
        counts=report["session_counts"]
        return {"observed":counts["visit"],"qualified":0,"held":counts["inquiry"],"errors":0}
    result=dispatch(ledger,scope=scope,job="funnel_review",now=now,handler=handler)
    return {**result,"reports":reports if result["status"]=="SUCCEEDED" else [],
            "source_mode":"supplied_unverified","revenue_verified":False,
            "external_actions_authorized":False}
