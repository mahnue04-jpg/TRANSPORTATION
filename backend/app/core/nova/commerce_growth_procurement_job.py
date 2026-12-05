"""Bounded procurement intake with persistent verification queue; no external discovery."""
from itertools import islice
from .commerce_growth_dispatch import dispatch
from .commerce_growth_procurement import screen_procurement

MAX_BATCH = 1000

def run_procurement_job(ledger, queue, *, scope, now, supplied_records, enabled=False):
    if not enabled:
        return {"status":"DISABLED","external_actions_authorized":False}
    def handler():
        records = list(islice(iter(supplied_records), MAX_BATCH+1))
        if len(records)>MAX_BATCH:
            raise ValueError("Procurement batch exceeds limit")
        # Validate the complete batch before persisting observations.
        for record in records:
            screen_procurement(record,now=now)
        for record in records:
            queue.observe(scope=scope,record=record,now=now)
        return {"observed":len(records),"qualified":0,
                "held":sum(screen_procurement(r,now=now)["status"]=="VERIFY_BEFORE_PURSUING" for r in records),
                "errors":0}
    result=dispatch(ledger,scope=scope,job="procurement_review",now=now,handler=handler)
    return {**result,"source_mode":"supplied_unverified_records",
            "source_authentication_performed":False,"live_discovery_performed":False,
            "external_actions_authorized":False,"spending_authorized":False}
