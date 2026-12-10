"""Opt-in bounded Stripe charge lookup. No mutations, payouts or revenue certification."""
import json
import re
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

ROOT="https://api.stripe.com/v1/charges/"
MAX_BYTES=262144
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def _charge_id(value):
    return isinstance(value,str) and re.fullmatch(r"ch_[A-Za-z0-9_]{1,125}",value) is not None

def _fetch(key,charge_id):
    url=ROOT+charge_id
    request=Request(url,headers={"Authorization":"Bearer "+key,"Accept":"application/json","Accept-Encoding":"identity"},method="GET")
    with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=10) as response:
        if (response.geturl()!=url or response.status!=200 or
                response.headers.get_content_type()!="application/json" or
                response.headers.get("Content-Encoding","identity").lower()!="identity"):
            raise ValueError("Unexpected response")
        raw=response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            raise ValueError("Response too large")
        return json.loads(raw)

def observe_charge(*,charge_id,key="",enabled=False,expected_livemode=False,allow_live_read=False,fetcher=None):
    """Return bounded observations, never identifiers, secrets, customer details or certified revenue."""
    base={"verified_revenue_cents":None,"first_external_revenue_verified":False,
          "external_actions_authorized":False,"provider_authentication_performed":False}
    if enabled is not True:
        return {**base,"status":"DISABLED"}
    if (type(expected_livemode) is not bool or not _charge_id(charge_id) or
            not isinstance(key,str) or re.fullmatch(r"rk_(live|test)_[A-Za-z0-9_]{1,512}",key) is None or
            key.startswith("rk_live_")!=expected_livemode or
            (expected_livemode and allow_live_read is not True)):
        return {**base,"status":"CONFIGURATION_REQUIRED"}
    try:
        row=(fetcher or _fetch)(key,charge_id)
        if (not isinstance(row,dict) or row.get("object")!="charge" or
                row.get("id")!=charge_id or row.get("livemode") is not expected_livemode or
                row.get("currency")!="usd"):
            raise ValueError("Unexpected charge")
        amount, captured, refunded=(row[k] for k in ("amount","amount_captured","amount_refunded"))
        if (any(type(v) is not int or not 0<=v<=10**9 for v in (amount,captured,refunded)) or
                not refunded<=captured<=amount or
                any(type(row.get(k)) is not bool for k in ("paid","captured","disputed")) or
                row.get("status") not in ("succeeded","pending","failed")):
            raise ValueError("Invalid charge")
        paid=row["paid"] and row["captured"] and row["status"]=="succeeded" and captured==amount and amount>0
        return {**base,"status":"OBSERVED","source_mode":"provider_response" if fetcher is None else "injected_fixture",
                "provider_authentication_performed":fetcher is None,
                "livemode":expected_livemode,"amount_cents":amount,"captured_cents":captured,
                "refunded_cents":refunded,"disputed":row["disputed"],"captured_payment_observed":paid,
                "settlement_verified":False,"product_binding_verified":False,
                "external_customer_verified":False}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError,OverflowError):
        return {**base,"status":"FETCH_OR_PARSE_FAILED"}
