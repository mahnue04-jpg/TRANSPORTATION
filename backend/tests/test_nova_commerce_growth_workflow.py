from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_workflow import ProductCandidate, evaluate_product, campaign_brief, prepare_report
from app.core.nova.commerce_growth_foundation import PaymentObservation

def product(**overrides):
    data = dict(name="Example", source_url="https://example.com/item", demand_evidence="Published inquiry", currency="USD", sale_minor=10000, landed_minor=5000, fee_minor=500, reserve_minor=500, supplier_reviewed=True)
    data.update(overrides)
    return ProductCandidate(**data)

def test_product_margin():
    result = evaluate_product(product())
    assert result["estimated_contribution_minor"] == 4000
    assert result["estimated_margin"] == .4
    assert result["status"] == "OWNER_REVIEW"
    assert not result["purchase_authorized"]

@pytest.mark.parametrize("overrides", [{"supplier_reviewed":False},{"landed_minor":11000}])
def test_product_hold(overrides):
    assert evaluate_product(product(**overrides))["status"] == "HOLD"

def test_product_evidence():
    assert evaluate_product(product(demand_evidence=""))["status"] == "EVIDENCE_REQUIRED"

@pytest.mark.parametrize("overrides", [{"sale_minor":0},{"fee_minor":-1},{"currency":"123"}])
def test_product_invalid_inputs(overrides):
    with pytest.raises(ValueError):
        evaluate_product(product(**overrides))

def test_campaign_prepare_only():
    result = campaign_brief("starter","Small businesses","Documented need")
    assert result["reference_price_minor"] == 999
    assert result["requires_current_catalog_verification"]
    assert not result["external_send_authorized"]

def test_unknown_campaign():
    with pytest.raises(ValueError):
        campaign_brief("unknown","Audience","Evidence")

def report(mode):
    return prepare_report(observed_at=datetime.now(timezone.utc), prospects=[], pages=[], products=[product()], payments=[PaymentObservation("p1",4900,"USD","c1",True,True,True)], input_mode=mode)

def test_synthetic_report_excludes_revenue():
    assert report("synthetic")["revenue_minor"] == []

def test_trusted_report_does_not_claim_authentication():
    result = report("trusted_snapshot")
    assert result["revenue_minor"] == [{"currency":"USD","campaign_id":"c1","amount":4900}]
    assert not result["payment_authentication_performed"]
    assert not result["scheduled_execution_proven"]
    assert not result["external_action"]

def test_unknown_report_mode():
    with pytest.raises(ValueError):
        report("unknown")
