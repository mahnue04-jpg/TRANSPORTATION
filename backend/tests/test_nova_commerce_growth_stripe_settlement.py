"""Settlement observations use synthetic fixtures only."""
import pytest
from app.core.nova.commerce_growth_stripe_settlement import observe_balance

def charge(**kw):
    return {**dict(object="charge",id="ch_fixture",livemode=False,currency="usd",
        paid=True,captured=True,status="succeeded",amount=4900,amount_captured=4900,
        amount_refunded=0,disputed=False,balance_transaction="txn_fixture"),**kw}

def balance(**kw):
    return {**dict(object="balance_transaction",id="txn_fixture",source="ch_fixture",
        currency="usd",type="charge",status="available",amount=4900,fee=172,net=4728),**kw}

def observe(c=None,b=None,**kw):
    calls=[]
    def fetch(key,resource,identifier):
        calls.append((resource,identifier))
        return (charge() if c is None else c) if resource=="charges" else (balance() if b is None else b)
    args=dict(charge_id="ch_fixture",key="rk_test_fixture",enabled=True,fetcher=fetch)
    result=observe_balance(**{**args,**kw})
    for flag in ("bank_deposit_verified","external_customer_verified","product_binding_verified","first_external_revenue_verified","external_actions_authorized","provider_authentication_performed"):
        assert result[flag] is False
    assert result["verified_revenue_cents"] is None
    return result,calls

@pytest.mark.parametrize("status",["available","pending"])
def test_balance_math_and_availability(status):
    r,calls=observe(b=balance(status=status))
    assert calls==[("charges","ch_fixture"),("balance_transactions","txn_fixture")]
    assert r["status"]=="OBSERVED"
    assert (r["gross_cents"],r["provider_fee_cents"],r["balance_net_cents"])==(4900,172,4728)
    assert r["available_in_provider_balance"]==(status=="available")
    assert r["source_mode"]=="injected_fixture"
    assert "ch_fixture" not in str(r) and "txn_fixture" not in str(r)

@pytest.mark.parametrize("overrides",[
    {"key":"sk_test_fixture"},{"key":"rk_live_fixture"},{"charge_id":"pi_fixture"},
    {"charge_id":"ch_/../x"},{"expected_livemode":1},
    {"key":"rk_live_fixture","expected_livemode":True},
])
def test_configuration_gates(overrides):
    r,calls=observe(**overrides)
    assert r["status"]=="CONFIGURATION_REQUIRED" and calls==[]

def test_disabled():
    r,calls=observe(enabled=False)
    assert r["status"]=="DISABLED" and calls==[]

def test_live_fixture_explicitly_gated():
    r,calls=observe(c=charge(livemode=True),key="rk_live_fixture",expected_livemode=True,allow_live_read=True)
    assert r["status"]=="OBSERVED" and r["livemode"] is True

@pytest.mark.parametrize("overrides",[
    {"paid":False},{"captured":False},{"status":"pending"},
    {"amount_refunded":100},{"disputed":True},{"balance_transaction":None},
    {"balance_transaction":"https://invalid.example"},
])
def test_unreconciled_charge_held(overrides):
    r,calls=observe(c=charge(**overrides))
    assert r["status"]=="HELD"
    assert len(calls)==1 and "balance_net_cents" not in r

@pytest.mark.parametrize("overrides",[
    {"id":"ch_other"},{"livemode":True},{"currency":"eur"},{"amount":True},
    {"amount_captured":3000},{"amount_refunded":-1},{"disputed":None},
])
def test_invalid_charge_rejected(overrides):
    r,calls=observe(c=charge(**overrides))
    assert r["status"]=="FETCH_OR_PARSE_FAILED" and len(calls)==1

@pytest.mark.parametrize("overrides",[
    {"id":"txn_other"},{"source":"ch_other"},{"currency":"eur"},{"type":"refund"},
    {"status":"unknown"},{"amount":5000},{"fee":-1},{"fee":5000},{"net":4900},{"fee":True},
])
def test_invalid_balance_rejected(overrides):
    r,calls=observe(b=balance(**overrides))
    assert r["status"]=="FETCH_OR_PARSE_FAILED" and len(calls)==2

def test_sanitized_error():
    def fail(*args):
        raise OSError("private provider response")
    r,_=observe(fetcher=fail)
    assert r["status"]=="FETCH_OR_PARSE_FAILED"
    assert "private provider response" not in str(r)
