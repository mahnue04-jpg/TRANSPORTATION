"""Evidence-based market comparison. Supplied observations only; no network or purchases."""
from dataclasses import dataclass
from datetime import datetime,timedelta
from urllib.parse import urlsplit

@dataclass(frozen=True)
class MarketObservation:
    product_id: str
    seller: str
    source_url: str
    observed_at: datetime
    currency: str
    price_minor: int
    demand_evidence: str = ""
    comparable: bool = False

def compare_market(observations, *, product_id, currency, now, proposed_price_minor):
    if now.utcoffset() is None or not isinstance(product_id,str) or not product_id.strip():
        raise ValueError("Valid product and aware clock required")
    if not isinstance(currency,str) or len(currency)!=3 or not currency.isascii() or not currency.isalpha():
        raise ValueError("Invalid currency")
    if type(proposed_price_minor) is not int or proposed_price_minor<=0:
        raise ValueError("Invalid proposed price")
    accepted={}
    conflicting=set()
    for index,row in enumerate(observations):
        if index>=1000:
            raise ValueError("Observation limit exceeded")
        if not isinstance(row,MarketObservation):
            raise ValueError("Invalid observation")
        if row.product_id!=product_id or row.currency.upper()!=currency.upper() or row.comparable is not True:
            continue
        if row.observed_at.utcoffset() is None or not now-timedelta(days=30)<=row.observed_at<=now:
            continue
        url=urlsplit(row.source_url)
        if url.scheme!="https" or not url.hostname or url.username or url.password:
            continue
        if type(row.price_minor) is not int or row.price_minor<=0 or not row.seller.strip():
            continue
        key=row.seller.strip().casefold()
        prior=accepted.get(key)
        if prior is None or row.observed_at>prior.observed_at:
            accepted[key]=row
            conflicting.discard(key)
        elif row.observed_at==prior.observed_at and row!=prior:
            conflicting.add(key)
    rows=[row for key,row in accepted.items() if key not in conflicting]
    prices=sorted(row.price_minor for row in rows)
    demand_count=sum(bool(row.demand_evidence.strip()) for row in rows)
    median=None
    if prices:
        mid=len(prices)//2
        median=prices[mid] if len(prices)%2 else (prices[mid-1]+prices[mid])//2
    enough=len(prices)>=3 and demand_count>=2
    return {"status":"OWNER_REVIEW" if enough else "INSUFFICIENT_EVIDENCE",
            "product_id":product_id,"currency":currency.upper(),
            "comparable_seller_count":len(prices),"demand_evidence_count":demand_count,
            "conflicting_seller_count":len(conflicting),
            "price_min_minor":prices[0] if prices else None,
            "price_max_minor":prices[-1] if prices else None,
            "price_median_minor":median,
            "proposed_price_minor":proposed_price_minor,
            "difference_from_median_minor":proposed_price_minor-median if median is not None else None,
            "source_authentication_performed":False,"demand_verified":False,
            "purchase_authorized":False,"price_change_authorized":False,
            "marketing_spend_authorized":False}
