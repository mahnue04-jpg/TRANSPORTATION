from dataclasses import replace
from datetime import datetime, timezone, timedelta
import pytest
from app.core.nova.commerce_growth_market import MarketObservation, compare_market

NOW=datetime(2026,12,4,12,tzinfo=timezone.utc)
def observation(seller, price, **kwargs):
    return replace(MarketObservation("p1",seller,"https://example.invalid/product",NOW,"USD",price,"Synthetic demand",True),**kwargs)
def compare(rows):
    return compare_market(rows,product_id="p1",currency="USD",now=NOW,proposed_price_minor=2200)
def test_market_summary():
    r=compare([observation("A",1000),observation("B",2000),observation("C",3000)])
    assert r["status"]=="OWNER_REVIEW"
    assert r["price_median_minor"]==2000
    assert r["difference_from_median_minor"]==200
    for k in ("source_authentication_performed","demand_verified","purchase_authorized","price_change_authorized","marketing_spend_authorized"):
        assert r[k] is False
@pytest.mark.parametrize("kwargs",[{"currency":"EUR"},{"comparable":False},{"product_id":"other"},{"source_url":"http://example.invalid"},{"source_url":"https://user:pass@example.invalid"},{"observed_at":NOW+timedelta(seconds=1)},{"observed_at":NOW-timedelta(days=31)},{"observed_at":NOW.replace(tzinfo=None)},{"price_minor":0}])
def test_incompatible(kwargs):
    assert compare([observation("A",1000),observation("B",2000,**kwargs)])["comparable_seller_count"]==1
def test_demand_threshold():
    assert compare([observation("A",1000),observation("B",2000,demand_evidence=""),observation("C",3000,demand_evidence="")])["status"]=="INSUFFICIENT_EVIDENCE"
def test_conflict():
    r=compare([observation("A",1000),observation(" a ",2000)])
    assert r["conflicting_seller_count"]==1 and r["comparable_seller_count"]==0
def test_newer():
    r=compare([observation("A",1000,observed_at=NOW-timedelta(days=1)),observation("a",2000),observation("B",3000)])
    assert r["price_median_minor"]==2500
def test_duplicates():
    a=observation("A",1000)
    assert compare([a,a])["comparable_seller_count"]==1
def test_limit():
    with pytest.raises(ValueError):compare([observation("A",1000)]*1001)
def test_empty():
    assert compare([])["price_median_minor"] is None
