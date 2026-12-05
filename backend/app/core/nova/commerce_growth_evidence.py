"""Strict JSON evidence intake for owner-supplied commercial review.

This is an offline parser, not a live source connector or authentication boundary.
No filesystem paths, network requests, secrets, or customer-level records.
"""
import json
from dataclasses import fields
from datetime import datetime
from .commerce_growth_workflow import ProductCandidate
from .commerce_growth_market import MarketObservation
from .commerce_growth_launch_review import SupplierEvidence
from .commerce_growth_economics import OpportunityEconomics
from .commerce_growth_experiments import ExperimentArm
from .commerce_growth_advisory import RetentionWindow

MAX_BYTES=1_000_000
MAX_REVIEWS=100

def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError("Duplicate JSON field")
        result[key]=value
    return result

def _reject_constant(value):
    raise ValueError("Invalid JSON constant")

def _keys(value, expected):
    if not isinstance(value,dict) or set(value)!=set(expected):
        raise ValueError("Unexpected evidence fields")
    return value

def _time(value):
    if not isinstance(value,str) or len(value)>64:
        raise ValueError("Invalid timestamp")
    result=datetime.fromisoformat(value)
    if result.utcoffset() is None:raise ValueError("Aware timestamp required")
    return result

def _record(cls,value,dates=()):
    types={f.name:f.type for f in fields(cls)}
    data=dict(_keys(value,types))
    for k,v in data.items():
        if k in dates:data[k]=_time(v)
        elif types[k] not in (str,int,bool) or type(v) is not types[k]:
            raise ValueError("Invalid evidence field type")
        elif type(v) is str:
            if len(v)>2000 or not v.strip() and k!="demand_evidence":
                raise ValueError("Invalid text evidence")
        elif type(v) not in (int,bool):
            raise ValueError("Unsupported evidence value")
    return cls(**data)

def parse_commercial_evidence(raw, *, authorized_scope):
    if not isinstance(authorized_scope,str) or not authorized_scope.strip() or len(authorized_scope)>200:
        raise ValueError("Authorized scope required")
    if not isinstance(raw,bytes) or not 1<=len(raw)<=MAX_BYTES:
        raise ValueError("Evidence size limit")
    try:
        doc=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique,parse_constant=_reject_constant)
        _keys(doc,("schema_version","scope","source_mode","reviews"))
        if type(doc["schema_version"]) is not int or doc["schema_version"]!=1 or doc["scope"]!=authorized_scope or doc["source_mode"]!="owner_supplied_unverified":
            raise ValueError("Evidence identity mismatch")
        rows=doc["reviews"]
        if not isinstance(rows,list) or not 1<=len(rows)<=MAX_REVIEWS:raise ValueError("Invalid batch")
        result=[]
        for row in rows:
            _keys(row,("launch_inputs","experiment_inputs","retention_inputs"))
            launch=dict(_keys(row["launch_inputs"],("product_id","product","observations","supplier","economics","maximum_order","maximum_lead_days")))
            if not isinstance(launch["product_id"],str) or not 1<=len(launch["product_id"])<=200:raise ValueError("Invalid product identifier")
            for k in ("maximum_order","maximum_lead_days"):
                if type(launch[k]) is not int or launch[k]<0:raise ValueError("Invalid limit")
            launch["product"]=_record(ProductCandidate,launch["product"])
            observations=launch["observations"]
            if not isinstance(observations,list) or len(observations)>1000:raise ValueError("Observation limit")
            launch["observations"]=[_record(MarketObservation,x,("observed_at",)) for x in observations]
            launch["supplier"]=_record(SupplierEvidence,launch["supplier"],("observed_at",))
            launch["economics"]=_record(OpportunityEconomics,launch["economics"])
            experiment=dict(_keys(row["experiment_inputs"],("control","variant","currency","started_at","ended_at")))
            for key in ("control","variant"):experiment[key]=_record(ExperimentArm,experiment[key])
            retention=dict(_keys(row["retention_inputs"],("window","currency","started_at","ended_at")))
            retention["window"]=_record(RetentionWindow,retention["window"])
            for section in (experiment,retention):
                currency=section["currency"]
                if not isinstance(currency,str) or len(currency)!=3 or not currency.isascii() or not currency.isalpha():
                    raise ValueError("Invalid currency")
            for section in (experiment,retention):
                for key in ("started_at","ended_at"):section[key]=_time(section[key])
            result.append(dict(launch_inputs=launch,experiment_inputs=experiment,retention_inputs=retention))
        return result
    except (ValueError,TypeError,KeyError,OverflowError,RecursionError):
        raise ValueError("Invalid commercial evidence package") from None
