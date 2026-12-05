"""Owner-scoped search review with persistent aggregate execution evidence."""
from .commerce_growth_dispatch import dispatch
from .commerce_growth_search_console import review_search_console

def run_search_review(ledger, *, scope, now, token="", enabled=False, fetcher=None):
    if enabled is not True:
        return {"status":"DISABLED"}
    if not isinstance(token,str) or not token.strip() or len(token)>8192 or any(c.isspace() for c in token):
        return {"status":"CONFIGURATION_REQUIRED"}
    reports=[]
    def handler():
        report=review_search_console(now=now,token=token,enabled=True,fetcher=fetcher)
        if report["status"]!="OBSERVED":
            return {"errors":1}
        reports.append(report)
        return {"observed":report["observation_count"],"held":len(report["candidates"]),"qualified":0,"errors":0}
    result=dispatch(ledger,scope=scope,job="search_review",now=now,handler=handler)
    return {**result,"reports":reports if result["status"]=="SUCCEEDED" else [],
            "source_mode":"provider_response" if fetcher is None else "injected_fixture",
            "external_action_authorized":False,"spending_authorized":False}
