"""Prepare-only dispatcher for explicitly registered jobs. No background loop."""
from datetime import timezone
from .commerce_growth_ledger import ExecutionLedger
from .commerce_growth_fetch import APPROVED_PAGES, audit_approved_page

def two_hour_period(now):
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")
    utc = now.astimezone(timezone.utc)
    return utc.replace(hour=utc.hour - utc.hour % 2, minute=0, second=0, microsecond=0).isoformat()

def dispatch(ledger, *, scope, job, now, handler):
    if job not in {
        "website_audit",
        "buyer_review",
        "product_review",
        "revenue_review",
        "procurement_review",
        "sam_discovery",
        "search_review",
        "funnel_review",
        "lead_summary_review",
        "growth_audit_review",
        "growth_audit_intake",
        "growth_audit_delivery",
        "growth_creative_bridge",
        "growth_hosted_audit_delivery",
    }:
        raise ValueError("Unregistered job")
    period = two_hour_period(now)
    run_id = ledger.claim(scope=scope, job=job, period=period)
    if run_id is None:
        # A duplicate claim is not proof that the previous execution succeeded.
        rows = ledger.recent(scope=scope, limit=100)
        matches = [row for row in rows if row.get("job") == job and row.get("period") == period]
        if len(matches) == 1 and matches[0].get("status") == "SUCCEEDED":
            return {"status": "DUPLICATE_SUPPRESSED", "period": period}
        return {"status": "FAILED", "period": period, "reason": "Prior execution not confirmed successful"}
    try:
        counts = handler()
        succeeded = isinstance(counts, dict) and counts.get("errors", 0) == 0
        ledger.finish(scope=scope, run_id=run_id, succeeded=succeeded, counts=counts)
    except Exception:
        ledger.finish(scope=scope, run_id=run_id, succeeded=False, counts={"errors": 1})
        return {"status": "FAILED", "run_id": run_id, "period": period}
    return {"status": "SUCCEEDED" if succeeded else "FAILED", "run_id": run_id, "period": period, "counts": counts}

def run_website_job(ledger, *, scope, now, enabled=False, approved_purchase_urls=(), fetcher=None):
    if not enabled:
        return {"status": "DISABLED", "network_access_performed": False}
    def handler():
        results = [audit_approved_page(url, approved_purchase_urls, enabled=True, fetcher=fetcher)
                   for url in sorted(APPROVED_PAGES)]
        return {"observed": sum(r["status"] == "OBSERVED" for r in results),
                "errors": sum(r["status"] != "OBSERVED" for r in results)}
    result = dispatch(ledger, scope=scope, job="website_audit", now=now, handler=handler)
    return {**result, "source_mode": "public_fetch" if fetcher is None else "injected_fixture"}
