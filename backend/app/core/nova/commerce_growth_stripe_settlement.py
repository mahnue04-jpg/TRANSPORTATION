"""Read-only charge/balance transaction observation, not bank settlement or revenue certification."""
import json
import re
from urllib.request import Request, build_opener, ProxyHandler
from .commerce_growth_stripe_read import NoRedirect, MAX_BYTES, _charge_id

def _get(key,resource,identifier):
    prefixes={"charges":"ch_","balance_transactions":"txn_"}
    if resource not in prefixes or not isinstance(identifier,str) or not re.fullmatch(prefixes[resource]+r"[A-Za-z0-9_]{1,120}",identifier):
        raise ValueError("Invalid resource")
    url="https://api.stripe.com/v1/"+resource+"/"+identifier
    request=Request(url,headers={"Authorization":"Bearer "+key,"Accept":"application/json","Accept-Encoding":"identity"},method="GET")
    with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=10) as response:
        if response.geturl()!=url or response.status!=200 or response.headers.get_content_type()!="application/json" or response.headers.get("Content-Encoding","identity").lower()!="identity":
            raise ValueError("Unexpected response")
        raw=response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            raise ValueError("Response too large")
        return json.loads(raw)

def observe_balance(*,charge_id,key="",enabled=False,expected_livemode=False,allow_live_read=False,fetcher=None):
    base={"verified_revenue_cents":None,"first_external_revenue_verified":False,
          "provider_authentication_performed":False,"bank_deposit_verified":False,
          "external_customer_verified":False,"product_binding_verified":False,
          "external_actions_authorized":False}
    if enabled is not True:
        return {**base,"status":"DISABLED"}
    if (type(expected_livemode) is not bool or not _charge_id(charge_id) or
        not isinstance(key,str) or not re.fullmatch(r"rk_(live|test)_[A-Za-z0-9_]{1,512}",key) or
        key.startswith("rk_live_")!=expected_livemode or (expected_livemode and allow_live_read is not True)):
        return {**base,"status":"CONFIGURATION_REQUIRED"}
    try:
        get=fetcher or _get
        charge=get(key,"charges",charge_id)
        if (not isinstance(charge,dict) or charge.get("object")!="charge" or charge.get("id")!=charge_id or
            charge.get("livemode") is not expected_livemode or charge.get("currency")!="usd"):
            raise ValueError("Invalid charge")
        if (charge.get("paid") is not True or charge.get("captured") is not True or charge.get("status")!="succeeded"):
            return {**base,"status":"HELD","reason":"Capture not confirmed"}
        amount=charge["amount"]
        if type(amount) is not int or not 0<amount<=10**9 or type(charge.get("amount_captured")) is not int or charge["amount_captured"]!=amount:
            raise ValueError("Invalid capture")
        if type(charge.get("amount_refunded")) is not int or not 0<=charge["amount_refunded"]<=amount or type(charge.get("disputed")) is not bool:
            raise ValueError("Invalid reversal state")
        if charge["amount_refunded"] or charge["disputed"]:
            return {**base,"status":"HELD","reason":"Reversal reconciliation required"}
        txn=charge.get("balance_transaction")
        if not isinstance(txn,str) or not re.fullmatch(r"txn_[A-Za-z0-9_]{1,120}",txn):
            return {**base,"status":"HELD","reason":"Balance transaction unavailable"}
        row=get(key,"balance_transactions",txn)
        if (not isinstance(row,dict) or row.get("object")!="balance_transaction" or row.get("id")!=txn or
            row.get("source")!=charge_id or row.get("currency")!="usd" or row.get("type") not in ("charge","payment") or
            row.get("status") not in ("pending","available")):
            raise ValueError("Invalid balance transaction")
        gross,fee,net=(row[k] for k in ("amount","fee","net"))
        if any(type(v) is not int for v in (gross,fee,net)) or gross!=amount or not 0<=fee<=gross or net!=gross-fee:
            raise ValueError("Invalid balance amounts")
        return {**base,"status":"OBSERVED","source_mode":"provider_response" if fetcher is None else "injected_fixture",
                "provider_authentication_performed":fetcher is None,"livemode":expected_livemode,
                "gross_cents":gross,"provider_fee_cents":fee,"balance_net_cents":net,
                "balance_status":row["status"],"available_in_provider_balance":row["status"]=="available"}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError,OverflowError):
        return {**base,"status":"FETCH_OR_PARSE_FAILED"}
