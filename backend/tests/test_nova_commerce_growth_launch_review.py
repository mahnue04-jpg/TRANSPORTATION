from dataclasses import replace
from datetime import datetime,timezone,timedelta
import pytest
from app.core.nova.commerce_growth_launch_review import SupplierEvidence,review_launch
from app.core.nova.commerce_growth_market import MarketObservation
from app.core.nova.commerce_growth_workflow import ProductCandidate
from app.core.nova.commerce_growth_economics import OpportunityEconomics

NOW=datetime(2026,12,4,12,tzinfo=timezone.utc)
PRODUCT=ProductCandidate("Synthetic item","https://example.invalid/item","Synthetic demand","USD",3000,1000,200,100,True)
SUPPLIER=SupplierEvidence("Synthetic supplier","https://example.invalid/supply",NOW,"USD",1000,5,14,True,True,True,True)
ECONOMICS=OpportunityEconomics("USD",3000,1000,200,200,100,100,10000,True)
MARKET=[MarketObservation("p1",s,"https://example.invalid/market",NOW,"USD",p,"Synthetic demand",True) for s,p in (("A",2500),("B",3000),("C",3500))]
def review(**kwargs):
    args=dict(product_id="p1",product=PRODUCT,observations=MARKET,supplier=SUPPLIER,economics=ECONOMICS,now=NOW,maximum_order=10,maximum_lead_days=30)
    args.update(kwargs)
    return review_launch(**args)

def test_integrated_review():
    r=review()
    assert r["status"]=="OWNER_REVIEW"
    assert r["reasons"]==[]
    assert r["economics"]["estimated_contribution_minor"]==1400
    assert r["supplier"]["minimum_order_commitment_minor"]==5000
    for k in ("source_authentication_performed","purchase_authorized","external_send_authorized","spending_authorized","price_change_authorized"):
        assert r[k] is False

@pytest.mark.parametrize("changes",[{"identity_reviewed":False},{"sample_reviewed":False},{"terms_reviewed":False},{"compliance_reviewed":False},{"minimum_order":11},{"lead_days":31},{"currency":"EUR"},{"observed_at":NOW-timedelta(days=31)},{"source_url":"http://example.invalid"}])
def test_supplier_hold(changes):
    assert "SUPPLIER_REVIEW_REQUIRED" in review(supplier=replace(SUPPLIER,**changes))["reasons"]

def test_market_hold():
    assert "MARKET_REVIEW_REQUIRED" in review(observations=MARKET[:1])["reasons"]

def test_financial_hold():
    assert "FINANCIAL_REVIEW_REQUIRED" in review(economics=replace(ECONOMICS,estimates_complete=False))["reasons"]

def test_cost_mismatch():
    assert "COST_INPUT_MISMATCH" in review(economics=replace(ECONOMICS,direct_cost_minor=0))["reasons"]

def test_minimum_order_budget():
    assert "MINIMUM_ORDER_BUDGET_EXCEEDED" in review(economics=replace(ECONOMICS,approved_budget_remaining_minor=4000))["reasons"]

def test_price_above_market():
    rows=[replace(r,price_minor=2000) for r in MARKET]
    assert "ABOVE_OBSERVED_MARKET_RANGE" in review(observations=rows)["reasons"]

def test_unreviewed_product():
    assert "PRODUCT_REVIEW_REQUIRED" in review(product=replace(PRODUCT,supplier_reviewed=False))["reasons"]
