"""Synthetic-only regression tests; no external Stripe requests."""
import pytest
from app.core.nova.commerce_growth_stripe_read import observe_charge, ROOT, _fetch, MAX_BYTES

def charge(**overrides):
    return {**{"object":"charge","id":"ch_fixture","livemode":False,"currency":"usd",
               "amount":4900,"amount_captured":4900,"amount_refunded":0,
               "paid":True,"captured":True,"disputed":False,"status":"succeeded",
               "customer":"cus_private","payment_method":"pm_private"},**overrides}

def observe(row=None,**overrides):
    args={"charge_id":"ch_fixture","key":"rk_test_fixture","enabled":True,
          "fetcher":lambda *a:charge() if row is None else row}
    result=observe_charge(**{**args,**overrides})
    assert result["verified_revenue_cents"] is None
    assert result["first_external_revenue_verified"] is False
    assert result["external_actions_authorized"] is False
    return result

def no_fetch(*args):
    pytest.fail("Unexpected provider request")

def test_disabled():
    assert observe(enabled=False,fetcher=no_fetch)["status"]=="DISABLED"

@pytest.mark.parametrize("overrides",[
    {"charge_id":"pi_fixture"},{"charge_id":"ch_../x"},{"key":"sk_test_fixture"},
    {"key":"rk_test_fixture\n"},{"key":"rk_live_fixture"},
    {"expected_livemode":True},{"expected_livemode":1},
    {"expected_livemode":True,"key":"rk_live_fixture"},
])
def test_configuration_gates(overrides):
    assert observe(fetcher=no_fetch,**overrides)["status"]=="CONFIGURATION_REQUIRED"

def test_fixture_is_not_authenticated_or_settled():
    r=observe(charge(amount_refunded=1000,disputed=True))
    assert r["status"]=="OBSERVED"
    assert r["captured_payment_observed"] is True
    assert r["refunded_cents"]==1000 and r["disputed"] is True
    assert r["source_mode"]=="injected_fixture"
    for key in ("provider_authentication_performed","settlement_verified","product_binding_verified","external_customer_verified"):
        assert r[key] is False
    for private in ("ch_fixture","cus_private","pm_private","rk_test_fixture"):
        assert private not in str(r)

def test_live_fixture_requires_explicit_gate():
    r=observe(charge(livemode=True),key="rk_live_fixture",expected_livemode=True,allow_live_read=True)
    assert r["status"]=="OBSERVED" and r["livemode"] is True
    assert r["provider_authentication_performed"] is False

@pytest.mark.parametrize("overrides",[
    {"id":"ch_other"},{"object":"payment_intent"},{"livemode":True},{"currency":"eur"},
    {"amount":True},{"amount":-1},{"amount_captured":5000},{"amount_refunded":5000},
    {"paid":1},{"disputed":None},{"status":"unknown"},
])
def test_invalid_provider_response(overrides):
    assert observe(charge(**overrides))["status"]=="FETCH_OR_PARSE_FAILED"

@pytest.mark.parametrize("overrides",[
    {"paid":False},{"captured":False},{"status":"pending"},{"amount_captured":3000},
    {"amount":0,"amount_captured":0},
])
def test_unconfirmed_capture(overrides):
    r=observe(charge(**overrides))
    assert r["status"]=="OBSERVED" and r["captured_payment_observed"] is False

def test_error_sanitization():
    def fail(*a):
        raise OSError("private-key-or-customer")
    r=observe(fetcher=fail)
    assert r["status"]=="FETCH_OR_PARSE_FAILED"
    assert "private-key-or-customer" not in str(r)
