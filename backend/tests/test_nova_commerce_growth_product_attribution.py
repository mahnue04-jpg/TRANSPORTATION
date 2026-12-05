"""Synthetic product attribution tests; never authenticate or certify a payment."""
import pytest
from app.core.nova.commerce_growth_product_attribution import review_product_binding
from app.core.nova.commerce_growth_revenue_evidence import PRICES

CATALOG={p:"price_fixture_"+p for p in PRICES}

def evidence(product="starter_49"):
    payment=dict(charge_id="ch_fixture",payment_intent_id="pi_fixture",customer_id="cus_fixture",
                 livemode=True,currency="usd",captured_cents=PRICES[product],captured=True)
    order=dict(product=product,price_id=CATALOG[product],charge_id=payment["charge_id"],
               payment_intent_id=payment["payment_intent_id"],customer_id=payment["customer_id"],
               livemode=True,currency="usd",paid_cents=PRICES[product],quantity=1,paid=True,
               kind="checkout" if product=="starter_49" else "invoice",
               order_id="cs_live_fixture" if product=="starter_49" else "in_fixture",
               subscription_id=None if product=="starter_49" else "sub_fixture")
    return payment,order

def review(payment,order,catalog=None):
    result=review_product_binding(payment=payment,order=order,catalog=CATALOG if catalog is None else catalog)
    for key in ("provider_authentication_performed","product_binding_verified",
                "first_external_revenue_verified","external_actions_authorized"):
        assert result[key] is False
    assert result["verified_revenue_cents"] is None
    for private in ("ch_fixture","pi_fixture","cus_fixture","sub_fixture"):
        assert private not in str(result)
    return result

@pytest.mark.parametrize("product",list(PRICES))
def test_exact_catalog_binding(product):
    result=review(*evidence(product))
    assert result["status"]=="MATCHED_SUPPLIED_UNVERIFIED"
    assert result["product"]==product
    assert result["candidate_cents"]==PRICES[product]

@pytest.mark.parametrize("side,key,value",[
    ("payment","charge_id","ch_other"),("payment","payment_intent_id","pi_other"),
    ("payment","customer_id","cus_other"),("payment","livemode",False),
    ("order","livemode",1),("payment","currency","eur"),("order","currency","eur"),
    ("payment","captured_cents",4901),("order","paid_cents",4899),
    ("order","quantity",True),("order","quantity",2),
    ("payment","captured",False),("order","paid",False),
    ("order","price_id","price_fixture_launch_99"),("order","product","unknown"),
    ("order","kind","invoice"),("order","order_id","cs_test_fixture"),
])
def test_mismatch_held(side,key,value):
    p,o=evidence()
    (p if side=="payment" else o)[key]=value
    assert review(p,o)["status"]=="HELD"

@pytest.mark.parametrize("key,value",[("kind","checkout"),("order_id","cs_live_fixture"),
                                      ("subscription_id",None),("subscription_id","invalid")])
def test_subscription_binding_required(key,value):
    p,o=evidence("launch_99")
    o[key]=value
    assert review(p,o)["status"]=="HELD"

def test_missing_or_duplicate_catalog():
    p,o=evidence()
    for catalog in ({},dict(CATALOG,starter=CATALOG["starter_49"]),dict(CATALOG,starter="invalid")):
        assert review(p,o,catalog)["status"]=="HELD"

def test_missing_fields_fail_closed():
    p,o=evidence()
    del p["customer_id"]
    assert review(p,o)["status"]=="HELD"
