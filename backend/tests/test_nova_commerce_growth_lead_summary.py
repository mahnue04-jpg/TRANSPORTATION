import pytest
from app.core.nova.commerce_growth_lead_summary import review_lead_summary

def snapshot():
    return dict(ok=True,source="AMICOR_LEADS",mode="owner_authenticated_aggregate",listed_keys=4,selected_keys=4,unreadable_records=0,consented_inquiry_records=3,product_counts={"Nova Operations Agent":2,"Nova Growth Agent":1},coverage_complete=True,unique_buyers_verified=False,payment_verified=False,external_actions_authorized=False)

def test_prioritize():
    r=review_lead_summary(snapshot())
    assert r["priorities"][0]["product"]=="Nova Operations Agent"
    assert r["consented_inquiry_records"]==3
    assert not any(r[k] for k in ("source_authentication_performed","unique_buyers_verified","revenue_verified","external_actions_authorized"))
@pytest.mark.parametrize("patch",[{"payment_verified":True},{"unique_buyers_verified":True},{"external_actions_authorized":True},{"rows":[]},{"selected_keys":5},{"listed_keys":5001},{"consented_inquiry_records":4},{"unreadable_records":2},{"product_counts":{"private@example.org":3}},{"product_counts":{"Nova Growth Agent":True}},{"coverage_complete":1}])
def test_reject(patch):
    with pytest.raises(ValueError):review_lead_summary({**snapshot(),**patch})
def test_partial():
    r=review_lead_summary({**snapshot(),"listed_keys":101,"selected_keys":100,"coverage_complete":False})
    assert r["coverage_complete"] is False
def test_empty():
    r=review_lead_summary({**snapshot(),"listed_keys":0,"selected_keys":0,"consented_inquiry_records":0,"product_counts":{}})
    assert r["status"]=="NO_REVIEW_CANDIDATES"
