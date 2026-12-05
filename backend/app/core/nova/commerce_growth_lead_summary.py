"""Validate aggregate website inquiry snapshots; no contact data or authentication claims."""
PRODUCTS=frozenset(["Nova Operations Agent","Autonomous Operations Agent","Nova Growth Agent","Work & Revenue","AMICOR Nova Work & Revenue","VoiceLedger Pro","CFSS Budget Co-Pilot","Business Services","Ask Nova","Nova Creative Studio","Nova Casting & Auditions","Nova Snap","Nova Today","AMICOR Health","AMICOR Delivery","Lifesaver AI Care Cloud","Home Hub","AMICOR Farm App","Partnership","Other","AMICOR Nova Today","AMICOR Nova Create","AMICOR Deliver","unclassified"])
FIELDS={"ok","source","mode","listed_keys","selected_keys","unreadable_records","consented_inquiry_records","product_counts","coverage_complete","unique_buyers_verified","payment_verified","external_actions_authorized"}

def review_lead_summary(snapshot):
    if not isinstance(snapshot,dict) or set(snapshot)!=FIELDS or snapshot["ok"] is not True or snapshot["source"]!="AMICOR_LEADS" or snapshot["mode"]!="owner_authenticated_aggregate":
        raise ValueError("Invalid summary envelope")
    for key in ("unique_buyers_verified","payment_verified","external_actions_authorized"):
        if snapshot[key] is not False:raise ValueError("Unsupported verification claim")
    listed,selected,unreadable,consented=(snapshot[k] for k in ("listed_keys","selected_keys","unreadable_records","consented_inquiry_records"))
    if any(type(v) is not int or v<0 for v in (listed,selected,unreadable,consented)) or listed>5000 or selected!=min(listed,100) or unreadable+consented>selected:
        raise ValueError("Invalid counts")
    counts=snapshot["product_counts"]
    if not isinstance(counts,dict) or any(k not in PRODUCTS or type(v) is not int or v<=0 or v>100 for k,v in counts.items()) or sum(counts.values())!=consented:
        raise ValueError("Invalid product counts")
    complete=snapshot["coverage_complete"]
    if type(complete) is not bool or (complete and (listed>100 or unreadable)):
        raise ValueError("Invalid coverage")
    priorities=[{"product":k,"inquiry_records":v,"next_action":"Review declared customer need and applicable offer"} for k,v in sorted(counts.items(),key=lambda x:(-x[1],x[0])) if k!="unclassified"]
    return {"status":"OWNER_REVIEW" if priorities else "NO_REVIEW_CANDIDATES","priorities":priorities,"consented_inquiry_records":consented,"coverage_complete":complete,"source_mode":"supplied_unverified","source_authentication_performed":False,"unique_buyers_verified":False,"revenue_verified":False,"external_actions_authorized":False}
