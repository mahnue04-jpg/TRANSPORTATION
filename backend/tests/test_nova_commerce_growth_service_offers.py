import pytest
from app.core.nova.commerce_growth_service_offers import (
    AUDIT_ONE_TIME_MINOR,
    MONTHLY_MARKETING_MINOR,
    OfferCostInputs,
    prepare_growth_service_offers,
)


def costs(**overrides):
    base = dict(
        currency="usd",
        direct_cost_minor=800,
        labor_cost_minor=1500,
        platform_fee_minor=200,
        refund_reserve_minor=100,
        marketing_cost_minor=0,
        approved_budget_remaining_minor=50_000,
        estimates_complete=True,
    )
    return OfferCostInputs(**(base | overrides))


def test_prepare_offers_for_owner_review():
    result = prepare_growth_service_offers(costs=costs())
    assert result["status"] == "OWNER_REVIEW"
    assert result["catalog_activation_authorized"] is False
    assert result["stripe_live_authorized"] is False
    ids = {offer["offer_id"] for offer in result["offers"]}
    assert ids == {"growth_website_audit_49", "growth_monthly_marketing_99"}
    by_id = {offer["offer_id"]: offer for offer in result["offers"]}
    assert by_id["growth_website_audit_49"]["proposed_price_minor"] == AUDIT_ONE_TIME_MINOR
    assert by_id["growth_monthly_marketing_99"]["proposed_price_minor"] == MONTHLY_MARKETING_MINOR
    assert by_id["growth_website_audit_49"]["price_live"] is False
    assert "Three original draft article briefs" in result["delivery_included"]["growth_website_audit_49"]


def test_incomplete_estimates_hold_offers():
    result = prepare_growth_service_offers(costs=costs(estimates_complete=False))
    assert result["status"] == "HOLD"
    assert any("INCOMPLETE_COST_ESTIMATES" in item for item in result["blockers"])


def test_reject_invalid_costs_object():
    with pytest.raises(ValueError):
        prepare_growth_service_offers(costs={"currency": "usd"})
