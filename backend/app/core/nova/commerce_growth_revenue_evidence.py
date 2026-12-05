"""Read-only reconciliation of supplied normalized payment evidence.

No Stripe calls, database writes, owner identity inference or revenue certification.
The existing billing ledger is a discovery source, not proof of live settlement.
"""
from datetime import datetime, timezone, timedelta

PRICES = {"starter":999,"starter_49":4900,"launch_99":9900,"business_299":29900}
FIELDS = {"payment_id","product","currency","paid_cents","refunded_cents","disputed_cents",
          "livemode","settled","external_customer_confirmed","observed_at"}

def review_payment_evidence(records, *, now):
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("Aware clock required")
    if not isinstance(records,(list,tuple)) or len(records)>1000:
        raise ValueError("Bounded payment batch required")
    # Require a canonical charge ID. Payment intents must be resolved to
    # their charge by a trusted provider adapter before entering this function.
    # Mixed charge/intent identifiers cannot safely be added together.
    seen = {}
    conflict = set()
    invalid = 0
    for row in records:
        try:
            if not isinstance(row,dict) or set(row)!=FIELDS:
                raise ValueError("Invalid shape")
            pid=row["payment_id"]
            if (not isinstance(pid,str) or not pid.startswith("ch_") or
                    not 4<=len(pid)<=128 or not pid.isascii() or
                    not all(c.isalnum() or c=="_" for c in pid)):
                raise ValueError("Invalid payment identifier")
            if row["product"] not in PRICES or row["currency"]!="usd":
                raise ValueError("Unknown product or currency")
            paid,refunded,disputed=(row[k] for k in ("paid_cents","refunded_cents","disputed_cents"))
            if (any(type(v) is not int or v<0 for v in (paid,refunded,disputed))
                    or paid!=PRICES[row["product"]] or refunded+disputed>paid):
                raise ValueError("Invalid amounts")
            if any(type(row[k]) is not bool for k in ("livemode","settled","external_customer_confirmed")):
                raise ValueError("Invalid evidence flags")
            stamp=row["observed_at"]
            if not isinstance(stamp,datetime) or stamp.utcoffset() is None or not now-timedelta(hours=24)<=stamp<=now:
                raise ValueError("Stale or invalid evidence")
            if pid in seen and seen[pid]!=row:
                conflict.add(pid)
            seen[pid]=dict(row)
        except (ValueError,TypeError,KeyError):
            invalid+=1
            # A malformed duplicate must not silently leave an earlier valid row eligible.
            if isinstance(row,dict) and isinstance(row.get("payment_id"),str):
                conflict.add(row["payment_id"])
    candidates=0
    gross=refunds=disputes=0
    for pid,row in seen.items():
        if pid in conflict or not all(row[k] for k in ("livemode","settled","external_customer_confirmed")):
            continue
        candidates+=1
        gross+=row["paid_cents"]
        refunds+=row["refunded_cents"]
        disputes+=row["disputed_cents"]
    return {"source_mode":"supplied_unverified","candidate_payment_count":candidates,
            "candidate_gross_cents":gross,"candidate_refund_cents":refunds,
            "candidate_disputed_cents":disputes,"candidate_net_cents":gross-refunds-disputes,
            "invalid_record_count":invalid,"conflicting_payment_count":len(conflict),
            "verified_revenue_cents":None,"first_external_revenue_verified":False,
            "provider_authentication_performed":False,"external_actions_authorized":False}
