"""Prepare-only consented funnel evidence and product matching; no identity tracking or payments."""
from dataclasses import dataclass
from datetime import datetime,timedelta
from collections import defaultdict
import re

OFFERS={"starter":999,"starter_task":4900,"launch":9900,"business":29900}
STAGES=("visit","product_view","inquiry","checkout_start")
ID=re.compile(r"[A-Za-z0-9_-]{1,100}")
SOURCES={"organic","direct","referral","social","approved_outreach","unknown"}

@dataclass(frozen=True)
class FunnelEvent:
    event_id:str
    session_id:str
    stage:str
    observed_at:datetime
    source:str
    consent:bool
    product:str|None=None

def funnel_summary(events,*,now):
    if not isinstance(now,datetime) or now.utcoffset() is None:raise ValueError("Aware clock required")
    if not isinstance(events,(tuple,list)) or len(events)>10000:raise ValueError("Bounded event batch required")
    unique={}
    for e in events:
        if not isinstance(e,FunnelEvent) or type(e.consent) is not bool:raise ValueError("Invalid event")
        if not e.consent:continue
        if not isinstance(e.event_id,str) or not ID.fullmatch(e.event_id) or not isinstance(e.session_id,str) or not ID.fullmatch(e.session_id):raise ValueError("Invalid opaque identifier")
        if e.stage not in STAGES or e.source not in SOURCES or (e.stage!="visit" and e.product not in OFFERS) or (e.stage=="visit" and e.product is not None):raise ValueError("Invalid event category")
        if not isinstance(e.observed_at,datetime) or e.observed_at.utcoffset() is None or not now-timedelta(days=30)<=e.observed_at<=now:raise ValueError("Invalid event time")
        if e.event_id in unique and unique[e.event_id]!=e:raise ValueError("Conflicting event identifiers")
        unique[e.event_id]=e
    groups=defaultdict(list)
    for e in unique.values():groups[e.session_id].append(e)
    totals={s:0 for s in STAGES}
    products={p:{"product_view":0,"inquiry":0,"checkout_start":0} for p in OFFERS}
    sources={s:0 for s in sorted(SOURCES)}
    for rows in groups.values():
        visits=[e for e in rows if e.stage=="visit"]
        if not visits:continue
        first=min(e.observed_at for e in visits)
        origins={e.source for e in visits if e.observed_at==first}
        sources[next(iter(origins)) if len(origins)==1 else "unknown"]+=1
        totals["visit"]+=1
        reached={s:False for s in STAGES[1:]}
        for product in OFFERS:
            lower=first
            for stage in STAGES[1:]:
                times=[e.observed_at for e in rows if e.product==product and e.stage==stage and e.observed_at>=lower]
                if not times:break
                lower=min(times)
                products[product][stage]+=1
                reached[stage]=True
        for stage,yes in reached.items():totals[stage]+=int(yes)
    return {"session_counts":totals,"product_session_counts":products,"first_visit_sources":sources,
            "source_mode":"supplied_unverified","payment_verification_performed":False,
            "revenue_verified":False,"external_actions_authorized":False}

def match_offer(*,need,budget_minor,recurring_accepted):
    if need not in {"explore","single_task","starter_access","ongoing_launch","ongoing_business"} or type(budget_minor) is not int or budget_minor<0 or type(recurring_accepted) is not bool:raise ValueError("Invalid declared needs")
    offer={"single_task":"starter_task","starter_access":"starter","ongoing_launch":"launch","ongoing_business":"business"}.get(need)
    if offer is None or OFFERS[offer]>budget_minor or (offer!="starter_task" and not recurring_accepted):offer=None
    return {"recommendation":offer or "free_scope_check","price_minor":OFFERS[offer] if offer else 0,"currency":"USD",
            "owner_review_required":True,"purchase_authorized":False,"live_availability_verified":False}
