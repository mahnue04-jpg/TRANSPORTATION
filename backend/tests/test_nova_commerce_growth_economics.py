from dataclasses import replace
import pytest
from app.core.nova.commerce_growth_economics import OpportunityEconomics, assess_economics, break_even_units

BASE = OpportunityEconomics("USD", 10000, 1000, 2000, 300, 500, 200, 5000, True)

def test_positive_contribution():
    result = assess_economics(BASE)
    assert result["estimated_total_cost_minor"] == 4000
    assert result["estimated_contribution_minor"] == 6000
    assert result["estimated_margin_bps"] == 6000
    assert result["status"] == "OWNER_REVIEW"
    assert not result["spending_authorized"]
    assert not result["actual_revenue_verified"]

@pytest.mark.parametrize("changes,reason", [
    ({"estimates_complete": False}, "INCOMPLETE_COST_ESTIMATES"),
    ({"expected_revenue_minor": 0}, "NONPOSITIVE_CONTRIBUTION"),
    ({"expected_revenue_minor": 4500}, "BELOW_MARGIN_TARGET"),
    ({"approved_budget_remaining_minor": 3999}, "BUDGET_EXCEEDED"),
    ({"labor_cost_minor": 11000}, "NONPOSITIVE_CONTRIBUTION"),
])
def test_hold(changes, reason):
    result = assess_economics(replace(BASE, **changes))
    assert result["status"] == "HOLD"
    assert reason in result["reasons"]

@pytest.mark.parametrize("changes", [{"currency":"123"},{"labor_cost_minor":-1},{"labor_cost_minor":True},{"labor_cost_minor":1.5}])
def test_invalid(changes):
    with pytest.raises(ValueError):
        assess_economics(replace(BASE, **changes))

def test_custom_margin():
    assert assess_economics(BASE, minimum_margin_bps=7000)["status"] == "HOLD"

def test_break_even_rounds_up():
    assert break_even_units(fixed_cost_minor=1000, unit_price_minor=500, variable_cost_minor=200) == 4

def test_break_even_impossible():
    assert break_even_units(fixed_cost_minor=1000, unit_price_minor=200, variable_cost_minor=200) is None

def test_invalid_threshold():
    with pytest.raises(ValueError):
        assess_economics(BASE, minimum_margin_bps=10001)
