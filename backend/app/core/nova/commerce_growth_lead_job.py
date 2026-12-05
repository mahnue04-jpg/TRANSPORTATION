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


def run_machine_lead_review(ledger, *, scope, now, secret="", enabled=False,
                            allow_live_read=False, fetcher=None, staging=False, allow_staging_read=False):
    """Claim the existing lead-review slot before making any network request."""
    import re
    from .commerce_growth_lead_client import observe_leads
    if enabled is not True:
        return {"status":"DISABLED"}
    if type(staging) is not bool:
        return {"status":"CONFIGURATION_REQUIRED"}
    if ((allow_staging_read is not True if staging else allow_live_read is not True) or not isinstance(secret,str)
            or re.fullmatch(r"[a-f0-9]{64}",secret) is None):
        return {"status":"CONFIGURATION_REQUIRED"}
    reports=[]
    def handler():
        report=observe_leads(secret=secret,enabled=True,allow_live_read=allow_live_read,fetcher=fetcher,
                             staging=staging,allow_staging_read=allow_staging_read)
        if report["status"]!="OBSERVED":
            return {"observed":0,"qualified":0,"held":0,"errors":1}
        reports.append(report)
        return {"observed":report["consented_inquiry_records"],"qualified":0,
                "held":report["consented_inquiry_records"],"errors":0}
    result=dispatch(ledger,scope=scope,job="lead_summary_review",now=now,handler=handler)
    return {**result,"report":reports[0] if result["status"]=="SUCCEEDED" and reports else None,
            "source_mode":("staging_endpoint_response" if staging else "machine_endpoint_response") if fetcher is None else "injected_fixture",
            "staging_data":staging,
            "source_authentication_performed":bool(result["status"]=="SUCCEEDED" and reports and reports[0]["source_authentication_performed"]),
            "unique_buyers_verified":False,"revenue_verified":False,
            "external_actions_authorized":False}
