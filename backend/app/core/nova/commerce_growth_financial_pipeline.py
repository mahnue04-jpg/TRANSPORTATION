"""Bounded offline reconciliation of joined payment, order and balance evidence.
All inputs are supplied evidence, not independently authenticated revenue.
"""
import json
from .commerce_growth_product_attribution import review_product_binding, identifier
from .commerce_growth_revenue_evidence import PRICES

def reconcile_financial_batch(records, *, catalog):
    if not isinstance(records,(list,tuple)) or len(records)>1000:
        raise ValueError("Bounded financial batch required")
    groups={}
    invalid=0
    for row in records:
        if not isinstance(row,dict) or not isinstance(row.get("payment"),dict):
            invalid+=1
            continue
        pid=row["payment"].get("charge_id")
        if not identifier(pid,"ch_"):
            invalid+=1
            continue
        groups.setdefault(pid,[]).append(row)
    # Hold every charge sharing a payment intent or order with another charge.
    # Include conflicting rows in this index so they cannot hide a collision.
    identity_charges={}
    for pid, rows in groups.items():
        for row in rows:
            p, o = row["payment"], row.get("order")
            for kind, value in (("intent", p.get("payment_intent_id")),
                                ("order", o.get("order_id") if isinstance(o,dict) else None)):
                if isinstance(value,str) and value:
                    identity_charges.setdefault((kind,value),set()).add(pid)
    collisions={pid for charges in identity_charges.values() if len(charges)>1 for pid in charges}
    products={p:{"candidate_count":0,"gross_cents":0,"fee_cents":0,"net_cents":0} for p in PRICES}
    held=0
    for pid,rows in groups.items():
        try:
            row=rows[0]
            if pid in collisions:
                raise ValueError("Shared payment or order identity")
            # JSON preserves the distinction between booleans and numbers.
            signature=json.dumps(row,sort_keys=True,allow_nan=False)
            if any(json.dumps(other,sort_keys=True,allow_nan=False)!=signature for other in rows[1:]) or set(row)!={"payment","order","balance","external_customer_confirmed"}:
                raise ValueError("Conflicting or invalid evidence")
            p,o,b=row["payment"],row["order"],row["balance"]
            match=review_product_binding(payment=p,order=o,catalog=catalog)
            if match["status"]!="MATCHED_SUPPLIED_UNVERIFIED" or row["external_customer_confirmed"] is not True:
                raise ValueError("Unmatched or external customer unconfirmed")
            if p.get("disputed") is not False or type(p.get("refunded_cents")) is not int or p["refunded_cents"]!=0:
                raise ValueError("Reversal requires review")
            if not isinstance(b,dict) or b.get("charge_id")!=pid or b.get("livemode") is not True or b.get("currency")!="usd" or b.get("status")!="available":
                raise ValueError("Balance not matched or available")
            gross,fee,net=(b[k] for k in ("gross_cents","fee_cents","net_cents"))
            if any(type(v) is not int for v in (gross,fee,net)) or gross!=match["candidate_cents"] or not 0<=fee<=gross or net!=gross-fee:
                raise ValueError("Inconsistent balance")
            item=products[match["product"]]
            item["candidate_count"]+=1
            item["gross_cents"]+=gross
            item["fee_cents"]+=fee
            item["net_cents"]+=net
        except (ValueError,TypeError,KeyError,AttributeError):
            held+=1
    return {"source_mode":"supplied_unverified","products":products,
            "candidate_count":sum(x["candidate_count"] for x in products.values()),
            "candidate_gross_cents":sum(x["gross_cents"] for x in products.values()),
            "candidate_fee_cents":sum(x["fee_cents"] for x in products.values()),
            "candidate_net_cents":sum(x["net_cents"] for x in products.values()),
            "held_charge_count":held,"invalid_record_count":invalid,
            "verified_revenue_cents":None,"first_external_revenue_verified":False,
            "provider_authentication_performed":False,"bank_deposit_verified":False,
            "external_actions_authorized":False}
