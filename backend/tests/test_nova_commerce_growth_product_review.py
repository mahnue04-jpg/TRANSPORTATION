from datetime import datetime, timedelta, timezone
from dataclasses import replace
import pytest
from app.core.nova.commerce_growth_economics import OpportunityEconomics
from app.core.nova.commerce_growth_product_review import ProductCandidate, review_product

NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)

def candidate():
    return ProductCandidate("Synthetic pillow", "https://example.org/demand",
        "https://example.org/supplier", NOW, (9,)*7, True, True,
        OpportunityEconomics("USD", 24000, 4300, 0, 2000, 500, 5000, 12000, True))

def test_prepare_only():
    r = review_product(candidate(), now=NOW)
    assert r["status"] == "OWNER_REVIEW"
    assert r["score"] == 9
    assert not any(r[k] for k in ("spending_authorized", "publication_authorized",
        "actual_revenue_verified", "source_verified_by_system"))

@pytest.mark.parametrize("changes,reason", [
    ({"supplier_verified": False}, "SUPPLIER_REVIEW_REQUIRED"),
    ({"safety_reviewed": False}, "SAFETY_REVIEW_REQUIRED"),
    ({"observed_at": NOW-timedelta(days=31)}, "STALE_OR_FUTURE_EVIDENCE"),
    ({"observed_at": NOW+timedelta(seconds=1)}, "STALE_OR_FUTURE_EVIDENCE"),
    ({"scores": (8,)*7}, "LOW_FIT"),
    ({"supplier_url": "http://example.org"}, "INVALID_EVIDENCE_URL"),
    ({"name": ""}, "PRODUCT_NAME_REQUIRED"),
])
def test_hold(changes, reason):
    r = review_product(replace(candidate(), **changes), now=NOW)
    assert r["status"] == "HOLD"
    assert reason in r["reasons"]

def test_budget_and_cost_gates():
    c = candidate()
    r = review_product(replace(c, economics=replace(c.economics,
        approved_budget_remaining_minor=0, estimates_complete=False)), now=NOW)
    assert r["status"] == "HOLD"
    assert "BUDGET_EXCEEDED" in r["reasons"]
    assert "INCOMPLETE_COST_ESTIMATES" in r["reasons"]

def test_invalid_score():
    with pytest.raises(ValueError):
        review_product(replace(candidate(), scores=(11,)*7), now=NOW)
