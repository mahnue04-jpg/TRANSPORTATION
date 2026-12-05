"""Conservative comparison of normalized supplied product/payment evidence.

The approved catalog is supplied by the trusted server configuration, not by
a customer. This pure comparator does not authenticate Stripe or certify sales.
"""
import re
from .commerce_growth_revenue_evidence import PRICES

def identifier(value,prefix):
    return isinstance(value,str) and re.fullmatch(re.escape(prefix)+r"[A-Za-z0-9_]{1,125}",value) is not None

def review_product_binding(*,payment,order,catalog):
    base={"status":"HELD","product":None,"provider_authentication_performed":False,
          "product_binding_verified":False,"verified_revenue_cents":None,
          "first_external_revenue_verified":False,"external_actions_authorized":False}
    try:
        if not isinstance(catalog,dict) or set(catalog)!=set(PRICES):
            return base
        if not all(identifier(v,"price_") for v in catalog.values()) or len(set(catalog.values()))!=len(PRICES):
            return base
        if not isinstance(payment,dict) or not isinstance(order,dict):
            return base
        product=order["product"]
        if product not in PRICES or order["price_id"]!=catalog[product]:
            return base
        if not identifier(payment["charge_id"],"ch_") or payment["charge_id"]!=order["charge_id"]:
            return base
        if not identifier(payment["payment_intent_id"],"pi_") or payment["payment_intent_id"]!=order["payment_intent_id"]:
            return base
        if not identifier(payment["customer_id"],"cus_") or payment["customer_id"]!=order["customer_id"]:
            return base
        if payment["livemode"] is not True or order["livemode"] is not True:
            return base
        if payment["currency"]!="usd" or order["currency"]!="usd":
            return base
        if any(type(v) is not int for v in (payment["captured_cents"],order["paid_cents"],order["quantity"])):
            return base
        if payment["captured_cents"]!=PRICES[product] or order["paid_cents"]!=PRICES[product] or order["quantity"]!=1:
            return base
        if payment["captured"] is not True or order["paid"] is not True:
            return base
        if product=="starter_49":
            if order["kind"]!="checkout" or not identifier(order["order_id"],"cs_live_"):
                return base
        elif order["kind"]!="invoice" or not identifier(order["order_id"],"in_") or not identifier(order["subscription_id"],"sub_"):
            return base
        return {**base,"status":"MATCHED_SUPPLIED_UNVERIFIED","product":product,"candidate_cents":PRICES[product]}
    except (KeyError,TypeError,ValueError):
        return base
