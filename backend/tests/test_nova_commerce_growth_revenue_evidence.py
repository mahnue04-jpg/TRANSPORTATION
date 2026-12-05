from datetime import datetime, timezone, timedelta
import pytest
from app.core.nova.commerce_growth_revenue_evidence import review_payment_evidence, PRICES

NOW=datetime(2026,12,5,12,tzinfo=timezone.utc)
def payment(**kw):
    return {**dict(payment_id="ch_fixture1",product="starter_49",currency="usd",
                   paid_cents=4900,refunded_cents=0,disputed_cents=0,
                   livemode=True,settled=True,external_customer_confirmed=True,observed_at=NOW),**kw}
def review(*rows):
    result=review_payment_evidence(rows,now=NOW)
    assert result["verified_revenue_cents"] is None
    assert result["first_external_revenue_verified"] is False
    assert result["provider_authentication_performed"] is False
    assert result["external_actions_authorized"] is False
    return result

@pytest.mark.parametrize("product,amount",list(PRICES.items()))
def test_catalog(product,amount):
    result=review(payment(product=product,paid_cents=amount))
    assert result["candidate_net_cents"]==amount
    assert result["candidate_payment_count"]==1

def test_duplicate_and_reversals():
    row=payment(refunded_cents=1000,disputed_cents=500)
    result=review(row,row.copy())
    assert result["candidate_payment_count"]==1
    assert result["candidate_net_cents"]==3400
    assert result["candidate_gross_cents"]==4900

@pytest.mark.parametrize("key",["livemode","settled","external_customer_confirmed"])
def test_excluded_evidence(key):
    assert review(payment(**{key:False}))["candidate_payment_count"]==0

@pytest.mark.parametrize("override",[
    {"paid_cents":True},{"paid_cents":4901},{"currency":"eur"},
    {"refunded_cents":4901},{"disputed_cents":-1},{"livemode":"true"},
    {"observed_at":NOW-timedelta(hours=25)},{"observed_at":NOW+timedelta(seconds=1)},
    {"observed_at":NOW.replace(tzinfo=None)},{"product":"unknown"},{"payment_id":"evt_fixture"},
])
def test_invalid_evidence(override):
    result=review(payment(**override))
    assert result["invalid_record_count"]==1
    assert result["candidate_payment_count"]==0

def test_conflicting_duplicate_in_either_order():
    a=payment()
    for b in (payment(refunded_cents=500),payment(currency="eur")):
        for rows in ((a,b),(b,a)):
            result=review(*rows)
            assert result["candidate_payment_count"]==0
            assert result["conflicting_payment_count"]==1

def test_full_refund_not_positive_net():
    assert review(payment(refunded_cents=4900))["candidate_net_cents"]==0

def test_bounds():
    with pytest.raises(ValueError):
        review_payment_evidence([payment()]*1001,now=NOW)
    with pytest.raises(ValueError):
        review_payment_evidence([],now=NOW.replace(tzinfo=None))
