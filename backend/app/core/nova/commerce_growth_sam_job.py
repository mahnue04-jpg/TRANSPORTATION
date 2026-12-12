"""Read-only federal discovery and durable raw notice intake."""
from .commerce_growth_dispatch import dispatch
from .commerce_growth_sam import discover_sam

def run_sam_job(ledger,inbox,*,scope,now,api_key=None,enabled=False,fetcher=None):
    if not enabled:
        return {"status":"DISABLED","live_discovery_performed":False}
    if not isinstance(api_key,str) or not api_key.strip():
        return {"status":"CONFIGURATION_REQUIRED","live_discovery_performed":False}
    discovery=None
    def handler():
        nonlocal discovery
        discovery=discover_sam(now=now,api_key=api_key,enabled=True,fetcher=fetcher)
        status=discovery.get("status")
        # Soft degrade: empty observation with zero errors so the host tick can succeed.
        # Hard fail only when the source is unavailable in a non-recoverable way.
        if status=="SOURCE_DEGRADED":
            return {"observed":0,"qualified":0,"held":0,"errors":0}
        if status!="OBSERVED":
            return {"errors":1}
        counts=inbox.ingest(scope=scope,now=now,discovery=discovery)
        return {"observed":counts["observed"],"qualified":0,"held":counts["observed"],"errors":0}
    result=dispatch(ledger,scope=scope,job="sam_discovery",now=now,handler=handler)
    return {**result,"source_mode":"injected_fixture" if fetcher else "sam_public_api",
            "live_discovery_performed":bool(discovery and discovery.get("live_discovery_performed")),
            "source_status":discovery.get("status") if discovery else None,
            "truncated":discovery.get("truncated") if discovery else None,
            "submission_authorized":False,"spending_authorized":False}
