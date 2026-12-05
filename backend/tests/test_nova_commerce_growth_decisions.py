from dataclasses import replace
from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_foundation import Prospect
from app.core.nova.commerce_growth_intent import BuyerSignal
from app.core.nova.commerce_growth_economics import OpportunityEconomics
from app.core.nova.commerce_growth_decisions import OpportunityReview, review_opportunities

NOW = datetime(2026,12,3,tzinfo=timezone.utc)
P = Prospect("Example buyer","https://example.com/rfp",NOW,"Published request",9,9,9)
S = BuyerSignal(P,"RFP-1","published_rfp",mandatory_requirements_met=True)
E = OpportunityEconomics("USD",10000,1000,2000,300,500,200,5000,True)
R = OpportunityReview(S,E)

def test_combined_review():
    result = review_opportunities([R],now=NOW)
    assert len(result["review_queue"]) == 1
    assert result["review_queue"][0]["economics"]["estimated_contribution_minor"] == 6000
    assert not result["aggregate_budget_reserved"]
    assert not result["external_action"]
    assert not result["spending_authorized"]

def test_missing_economics():
    result = review_opportunities([replace(R,economics=None)],now=NOW)
    assert result["review_queue"] == []
    assert result["held_or_excluded"][0]["reasons"] == ["ECONOMICS_REQUIRED"]

def test_insufficient_margin():
    result = review_opportunities([replace(R,economics=replace(E,expected_revenue_minor=4500))],now=NOW)
    assert result["held_or_excluded"][0]["status"] == "HOLD"

def test_unqualified_buyer():
    result = review_opportunities([replace(R,signal=replace(S,mandatory_requirements_met=False))],now=NOW)
    assert result["held_or_excluded"][0]["status"] == "EXCLUDED"

def test_duplicate_and_conflict():
    assert len(review_opportunities([R,R],now=NOW)["review_queue"]) == 1
    result = review_opportunities([R,replace(R,economics=None)],now=NOW)
    assert result["held_or_excluded"][0]["reasons"] == ["CONFLICTING_RECORDS"]

def test_limit():
    result = review_opportunities([R,replace(R,signal=replace(S,opportunity_id="RFP-2"))],now=NOW,limit=1)
    assert result["deferred_count"] == 1

@pytest.mark.parametrize("params",[{"limit":0},{"minimum_margin_bps":10001}])
def test_invalid_parameters(params):
    with pytest.raises(ValueError):
        review_opportunities([R],now=NOW,**params)
