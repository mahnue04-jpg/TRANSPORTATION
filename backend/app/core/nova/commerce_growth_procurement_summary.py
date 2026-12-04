"""Read-only owner reporting for raw federal discovery records.

The caller authenticates the owner and supplies a scoped inbox. This report
does not qualify opportunities, verify deadlines, dispatch jobs or submit bids.
"""
import re
from datetime import timezone

def procurement_inbox_summary(inbox, *, authorized_scope, now, limit=20):
    if not isinstance(authorized_scope,str) or not authorized_scope.strip():
        raise ValueError("Authenticated scope required")
    if now.utcoffset() is None or type(limit) is not int or not 1<=limit<=20:
        raise ValueError("Invalid report parameters")
    rows=inbox.recent(scope=authorized_scope,limit=limit)
    if not isinstance(rows,list) or len(rows)>limit:
        raise ValueError("Invalid inbox response")
    records=[]
    seen=set()
    for row in rows:
        identifier=row.get("identifier")
        if not isinstance(identifier,str) or not re.fullmatch("[0-9a-f]{32}",identifier) or identifier in seen:
            raise ValueError("Invalid notice identifier")
        seen.add(identifier)
        mode=row.get("source_mode")
        if (mode not in {"sam_public_api","injected_fixture"} or
                row.get("status")!="UNVERIFIED_DISCOVERY" or row.get("capability_score") is not None or
                row.get("submission_authorized") is not False or
                any(row.get(key)!="unknown" for key in ("fee_status","eligibility_status","availability_status"))):
            raise ValueError("Invalid notice status")
        fields={}
        for key,maximum in (("title",500),("issuer",300),("deadline_raw",100),("last_seen",64)):
            value=row.get(key)
            if not isinstance(value,str) or len(value)>maximum or (key in {"title","issuer","last_seen"} and not value.strip()):
                raise ValueError("Invalid notice field")
            fields[key]=value
        records.append({**fields,"identifier":identifier,
                        "source_url":"https://sam.gov/opp/"+identifier+"/view",
                        "source_mode":mode,"status":"UNVERIFIED_DISCOVERY",
                        "qualification_required":True,"capability_score":None,
                        "fee_status":"unknown","eligibility_status":"unknown",
                        "availability_status":"unknown"})
    return {"schema_version":1,"department":"commerce_growth_revenue",
            "mode":"read_only_staging_procurement_inbox",
            "generated_at":now.astimezone(timezone.utc).isoformat(),
            "recent_record_count":len(records),"records":records,
            "fixture_record_count":sum(r["source_mode"]=="injected_fixture" for r in records),
            "api_record_count":sum(r["source_mode"]=="sam_public_api" for r in records),
            "independent_source_verification_performed":False,
            "qualified_opportunity_count":0,"submission_authorized":False,
            "owner_authentication_performed":False,"production_ready":False}
