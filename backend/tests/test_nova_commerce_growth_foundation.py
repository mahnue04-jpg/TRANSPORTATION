from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_foundation import (
    Prospect, qualify, PageObservation, audit_page,
    PaymentObservation, attributed_revenue,
)

def prospect(**overrides):
    values = dict(organization="Example Business", source_url="https://example.com/request",
                  observed_at=datetime(2026, 12, 3, tzinfo=timezone.utc),
                  demand_evidence="Published request for services",
                  service_fit=9, buyer_intent=9, delivery_fit=8)
    values.update(overrides)
    return Prospect(**values)

def test_qualified_prospect_requires_review():
    result = qualify(prospect())
    assert result["status"] == "OWNER_REVIEW"
    assert result["score"] == 8.8
    assert result["external_action"] is False

def test_opt_out_overrides_high_score():
    assert qualify(prospect(opted_out=True))["status"] == "DO_NOT_CONTACT"

@pytest.mark.parametrize("overrides", [
    {"demand_evidence": ""}, {"source_url": "http://example.com"},
    {"organization": ""}, {"observed_at": datetime(2026, 12, 3)},
])
def test_missing_evidence(overrides):
    assert qualify(prospect(**overrides))["status"] == "EVIDENCE_REQUIRED"

def test_low_delivery_fit_blocks_qualification():
    assert qualify(prospect(service_fit=10, buyer_intent=10, delivery_fit=5))["status"] == "LOW_FIT"

def test_invalid_score():
    with pytest.raises(ValueError):
        qualify(prospect(buyer_intent=11))

def test_website_audit_clean():
    assert audit_page(PageObservation(200, "Title", "Description", "https://example.com", True)) == ()

def test_website_audit_errors():
    assert len(audit_page(PageObservation(404, "", "", "", False))) == 5

def payment(**overrides):
    values = dict(payment_id="p1", amount_minor=4900, currency="USD",
                  campaign_id="campaign1", verified=True, live=True, settled=True)
    values.update(overrides)
    return PaymentObservation(**values)

def test_revenue_excludes_simulated_and_unsettled():
    assert attributed_revenue([payment(live=False), payment(verified=False),
                               payment(settled=False)]) == {}

def test_revenue_deduplicates_and_subtracts_refunds():
    row = payment(refunded_minor=900)
    assert attributed_revenue([row, row]) == {("USD", "campaign1"): 4000}

def test_conflicting_payment_records_fail_closed():
    with pytest.raises(ValueError):
        attributed_revenue([payment(), payment(refunded_minor=100)])

def test_invalid_refund():
    with pytest.raises(ValueError):
        attributed_revenue([payment(refunded_minor=5000)])

def test_currency_separation_and_unattributed_revenue():
    assert attributed_revenue([payment(), payment(payment_id="p2", currency="EUR", campaign_id=None)]) == {
        ("USD", "campaign1"): 4900, ("EUR", None): 4900
    }
