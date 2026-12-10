"""Bounded owner-scoped acquisition evidence import. No network or filesystem access."""
import json
from datetime import datetime
from .commerce_growth_funnel import FunnelEvent

def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError("Duplicate JSON key")
        result[key]=value
    return result

def _invalid(value):
    raise ValueError("Nonfinite JSON value")

def parse_funnel_evidence(raw,*,authorized_scope):
    if not isinstance(authorized_scope,str) or not authorized_scope.strip():
        raise ValueError("Owner scope required")
    if not isinstance(raw,bytes) or not 1<=len(raw)<=2000000:
        raise ValueError("Bounded evidence bytes required")
    try:
        doc=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique,parse_constant=_invalid)
        if not isinstance(doc,dict) or set(doc)!={"schema_version","scope","source_mode","events"} or type(doc["schema_version"]) is not int or doc["schema_version"]!=1 or doc["scope"]!=authorized_scope or doc["source_mode"]!="owner_supplied_unverified":
            raise ValueError("Invalid evidence envelope")
        rows=doc["events"]
        if not isinstance(rows,list) or len(rows)>10000:raise ValueError("Invalid batch")
        result=[]
        for row in rows:
            if not isinstance(row,dict) or set(row)!={"event_id","session_id","stage","observed_at","source","consent","product"}:raise ValueError("Invalid event fields")
            if any(type(row[k]) is not str for k in ("event_id","session_id","stage","observed_at","source")) or type(row["consent"]) is not bool or (row["product"] is not None and type(row["product"]) is not str):raise ValueError("Invalid event types")
            at=datetime.fromisoformat(row["observed_at"])
            if at.utcoffset() is None:raise ValueError("Aware timestamp required")
            result.append(FunnelEvent(**{**row,"observed_at":at}))
        return result
    except (UnicodeError,ValueError,TypeError,RecursionError,OverflowError) as exc:
        raise ValueError("Invalid acquisition evidence") from None
