"""Bounded TEST purchase rehearsal; public checkout remains disabled.
Run from a reviewed Render build only; never prints a credential or download token.
"""
import hashlib
import os
import re
import sys
from flow import Settings, CheckoutError, validate_webhook
from d1_commerce import D1Commerce

def identity(use):
    run=os.getenv("VL_REHEARSAL_RUN","")
    if os.getenv("VL_CHECKOUT_MODE")!="disabled" or os.getenv("VL_STORAGE_BACKEND")!="d1" or not re.fullmatch(r"[a-z0-9]{8,32}",run) or use not in ("personal","business"):
        raise CheckoutError("Private rehearsal is not authorized.")
    return f"voiceledger-{run}-{use}@example.com", hashlib.sha256(f"voiceledger-test:{run}:{use}".encode()).hexdigest()[:32]

def store():
    return D1Commerce(Settings.from_env(private_rehearsal=True))

def create_orders():
    s=store()
    for use in ("personal","business"):
        email,oid=identity(use)
        existing=s._rows("SELECT session_id,email,customer_use FROM vl_test_orders WHERE order_id=?",[oid])
        if existing:
            if len(existing)!=1 or existing[0]["email"]!=email or existing[0]["customer_use"]!=use: raise CheckoutError("Rehearsal identity collision.")
            sid=existing[0]["session_id"]
        else:
            sid=s.start_checkout(email,use,order_id=oid)["session_id"]
        print("REHEARSAL_TEST_SESSION",use,sid,flush=True)

def receive(raw,signature):
    secret=os.getenv("VL_STRIPE_WEBHOOK_SECRET","")
    e=validate_webhook(raw,signature,secret)
    obj=(e.get("data") or {}).get("object") or {}
    if e.get("type") not in ("checkout.session.completed","checkout.session.async_payment_succeeded") or not isinstance(obj,dict):
        raise CheckoutError("Not an authorized rehearsal event.")
    sid=obj.get("id","")
    s=store()
    row=s._order(sid)
    email,oid=identity(row["customer_use"])
    if row["email"]!=email or row["order_id"]!=oid: raise CheckoutError("Outside the authorized rehearsal.")
    return s.receive_webhook(raw,signature)

if __name__=="__main__":
    if sys.argv[1:]!=["create"]: raise SystemExit("Explicit create action required.")
    try: create_orders()
    except CheckoutError as exc: raise SystemExit(str(exc))
