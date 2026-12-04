from dataclasses import replace
from datetime import datetime,timezone,timedelta
import pytest
from app.core.nova.commerce_growth_advisory import RetentionWindow,review_retention,commercial_advisory
from app.core.nova.commerce_growth_experiments import ExperimentArm
from app.core.nova.commerce_growth_launch_review import SupplierEvidence
from app.core.nova.commerce_growth_market import MarketObservation
from app.core.nova.commerce_growth_workflow import ProductCandidate
from app.core.nova.commerce_growth_economics import OpportunityEconomics

NOW=datetime(2026,12,4,12,tzinfo=timezone.utc)
W=RetentionWindow(100,2,100000,2000,1000,5000)
def retention(**changes):
    args=dict(window=W,currency="USD",started_at=NOW-timedelta(days=30),ended_at=NOW,now=NOW)
    args.update(changes)
    return review_retention(**args)
def test_retention_math():
    r=retention()
    assert r["customer_churn_bps"]==200
    assert r["gross_revenue_retention_bps"]==9700
    assert r["net_revenue_retention_bps"]==10200
    assert r["status"]=="OWNER_REVIEW" and r["risk_signal"] is False
    assert not any(r[k] for k in ("billing_authentication_performed","customer_contact_authorized","discount_authorized"))
@pytest.mark.parametrize("changes",[{"lost_customers":5},{"lost_mrr_minor":6000}])
def test_risk(changes):
    assert retention(window=replace(W,**changes))["risk_signal"] is True
@pytest.mark.parametrize("changes",[{"starting_customers":10},{"starting_mrr_minor":0,"lost_mrr_minor":0,"contraction_minor":0}])
def test_insufficient(changes):
    r=retention(window=replace(W,**changes))
    assert r["status"]=="INSUFFICIENT_EVIDENCE" and r["risk_signal"] is None
@pytest.mark.parametrize("changes",[{"lost_customers":101},{"lost_mrr_minor":100001},{"expansion_minor":-1},{"starting_customers":True}])
def test_invalid(changes):
    with pytest.raises(ValueError):retention(window=replace(W,**changes))
def test_wrong_period():
    assert "REQUIRE_30_DAY_WINDOW" in retention(started_at=NOW-timedelta(days=7))["reasons"]
def test_stale():
    with pytest.raises(ValueError):retention(started_at=NOW-timedelta(days=61),ended_at=NOW-timedelta(days=31))
def inputs():
    return dict(launch_inputs=dict(product_id="p1",product=ProductCandidate("Synthetic item","https://example.invalid/item","Synthetic demand","USD",3000,1000,200,100,True),
        observations=[MarketObservation("p1",s,"https://example.invalid/market",NOW,"USD",p,"Synthetic demand",True) for s,p in (("A",2500),("B",3000),("C",3500))],
        supplier=SupplierEvidence("Synthetic supplier","https://example.invalid/supply",NOW,"USD",1000,5,14,True,True,True,True),
        economics=OpportunityEconomics("USD",3000,1000,200,200,100,100,10000,True),now=NOW,maximum_order=10,maximum_lead_days=30),
        experiment_inputs=dict(control=ExperimentArm("control",300,20,10000,3000),variant=ExperimentArm("variant",300,30,15000,4000),currency="USD",started_at=NOW-timedelta(days=8),ended_at=NOW,now=NOW),
        retention_inputs=dict(window=W,currency="USD",started_at=NOW-timedelta(days=30),ended_at=NOW,now=NOW))
def test_advisory():
    r=commercial_advisory(**inputs())
    assert r["status"]=="OWNER_REVIEW"
    assert r["prioritized_actions"]==["PREPARE_OWNER_REVIEWED_COMMERCIAL_PLAN"]
    assert not any(r[k] for k in ("source_authentication_performed","revenue_verified","external_action_authorized","spending_authorized","customer_contact_authorized","production_ready"))
def test_risk_priority():
    a=inputs()
    a["retention_inputs"]["window"]=replace(W,lost_customers=10)
    a["launch_inputs"]["observations"]=[]
    a["experiment_inputs"]["variant"]=ExperimentArm("variant",100,5,1000,2000)
    r=commercial_advisory(**a)
    assert r["status"]=="HOLD"
    assert r["prioritized_actions"]==["REVIEW_CUSTOMER_RETENTION_RISK","RESOLVE_PRODUCT_LAUNCH_GAPS","CONTINUE_CONTROLLED_EXPERIMENT"]
def test_currency_mismatch():
    a=inputs()
    a["retention_inputs"]["currency"]="EUR"
    with pytest.raises(ValueError):commercial_advisory(**a)
