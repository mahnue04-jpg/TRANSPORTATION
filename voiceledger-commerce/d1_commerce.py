"""Durable VoiceLedger TEST commerce, opt-in only; no local SQLite on Render.

The operator handoff returns a one-time token to a private terminal, never
stores raw tokens or sends mail. All writes are scoped to VoiceLedger TEST.
"""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import os
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from flow import Commerce, CheckoutError, Settings, StripeGateway, SKU, EVENTS, REVOCATION_EVENTS, validate_webhook, email_normalized
from sandbox_policy import checkout_fields, PolicyError
from staging_runtime import HostedDelivery, DeliveryError, d1_query, _d1_rows, _package_version
from staging_delivery import add_months, SUPPORT_MONTHS, REFUND_WINDOW_DAYS

class D1Commerce(Commerce):
    def __init__(self, settings, gateway=None, hosted=None, query=None, today=None):
        settings.validate(cloud=True)
        self.settings=settings
        self.gateway=gateway or StripeGateway(settings,cloud=True)
        self.hosted=hosted or HostedDelivery(SKU)
        self._query=query or d1_query
        self.today=today or (lambda: datetime.now(timezone.utc).date())
        # No schema writes at runtime: operator must apply reviewed migration.
        self._rows("SELECT session_id FROM vl_test_orders LIMIT 0",[])
        self._rows("SELECT session_id FROM vl_test_outbox LIMIT 0",[])
        self._rows("SELECT event_id FROM vl_test_events LIMIT 0",[])
        self._rows("SELECT event_id FROM vl_test_revocations LIMIT 0",[])
        self._rows("SELECT reference FROM vl_test_handoffs LIMIT 0",[])
        required={"vl_test_paid","vl_test_revoked","vl_test_handoff"}
        result=self._rows("SELECT name FROM sqlite_master WHERE type='trigger' AND name IN (?,?,?)",sorted(required))
        if {r["name"] for r in result} != required:
            raise CheckoutError("Durable TEST storage migration incomplete.")
    def _rows(self, sql, params):
        try:
            result=self._query(sql,params)
            if not result.get("success") or not isinstance(result.get("result"),list) or not result["result"]:
                raise ValueError("D1 returned no successful result")
            if result["result"][0].get("success") is False:
                raise ValueError("D1 query failed")
            return _d1_rows(result)
        except Exception:
            raise CheckoutError("Durable TEST storage unavailable.") from None
    def _order(self,sid):
        if not isinstance(sid,str) or not re.fullmatch(r"cs_test_[A-Za-z0-9_]+",sid):
            raise CheckoutError("Unknown TEST order.")
        rows=self._rows("SELECT * FROM vl_test_orders WHERE session_id=?",[sid])
        if len(rows)!=1: raise CheckoutError("Unknown TEST order.")
        return rows[0]
    def start_checkout(self,email,customer_use,*,order_id=None):
        email=email_normalized(email)
        oid=order_id or uuid4().hex
        if not re.fullmatch(r"[a-f0-9]{32}",oid): raise CheckoutError("Invalid order reference.")
        try: chosen=checkout_fields(customer_use,oid,self.settings.secret_key)
        except PolicyError as exc: raise CheckoutError(str(exc)) from None
        session=self.gateway.create(email,oid,customer_use)
        sid=session.get("id","")
        url=session.get("url","")
        parsed=urlsplit(str(url))
        if not isinstance(sid,str) or not re.fullmatch(r"cs_test_[A-Za-z0-9_]+",sid) or parsed.scheme!="https" or parsed.hostname!="checkout.stripe.com":
            raise CheckoutError("Invalid TEST checkout.")
        self._rows("INSERT INTO vl_test_orders(session_id,order_id,email,customer_use,price_id,created_at) VALUES(?,?,?,?,?,?)",[sid,oid,email,customer_use,chosen["line_items[0][price]"],int(time.time())])
        return {"session_id":sid,"url":url,"mode":"test"}
    def _verify_unrefunded(self, session):
        intent = session.get("payment_intent")
        if not isinstance(intent, dict):
            raise CheckoutError("Missing independently verified TEST payment intent.")
        charge = intent.get("latest_charge")
        if (intent.get("livemode") is not False or intent.get("status") != "succeeded"
            or intent.get("currency") != "usd" or intent.get("amount_received") != session.get("amount_total")
            or not isinstance(charge,dict) or charge.get("livemode") is not False
            or charge.get("payment_intent") != intent.get("id") or charge.get("paid") is not True
            or charge.get("status") != "succeeded" or charge.get("currency") != "usd"
            or charge.get("amount") != session.get("amount_total")
            or charge.get("refunded") is not False or charge.get("amount_refunded") != 0
            or charge.get("disputed") is not False):
            raise CheckoutError("TEST payment is refunded, disputed, or unverifiable.")
    def receive_webhook(self,raw,header,*,now=None):
        event=validate_webhook(raw,header,self.settings.webhook_secret,now=now)
        kind=event.get("type","")
        if kind not in EVENTS: return "ignored"
        stamp=int(time.time()) if now is None else int(now)
        obj=((event.get("data") or {}).get("object") or {})
        if not isinstance(obj,dict): raise CheckoutError("Malformed TEST event.")
        if kind in REVOCATION_EVENTS:
            sid=self._session_id_from_revocation_object(obj)
            self._order(sid)
            cleared=hashlib.sha256(secrets.token_bytes(32)).hexdigest()
            rows=self._rows("INSERT INTO vl_test_revocations VALUES(?,?,?,?,?) ON CONFLICT(event_id) DO NOTHING RETURNING event_id",[event["id"],sid,"refund" if kind=="charge.refunded" else "dispute",stamp,cleared])
            return "revoked" if rows else "duplicate_event"
        sid=obj.get("id","")
        row=self._order(sid)
        duplicate=self._rows("SELECT session_id FROM vl_test_events WHERE event_id=?",[event["id"]])
        if duplicate:
            if duplicate[0]["session_id"]!=sid: raise CheckoutError("Event/session mismatch.")
            return "duplicate_event"
        if row["state"]=="revoked": raise CheckoutError("Order revoked.")
        session=self.gateway.retrieve(sid)
        if session.get("payment_status")!="paid": return "awaiting_payment"
        self._validate_paid_session(session,row)
        self._verify_unrefunded(session)
        # Placeholder digest is not a usable token. Operator later issues one.
        digest=hashlib.sha256(secrets.token_bytes(32)).hexdigest()
        rows=self._rows("INSERT INTO vl_test_events VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(event_id) DO NOTHING RETURNING event_id",[event["id"],sid,kind,stamp,secrets.token_hex(16),digest,_package_version(self.hosted.package["key"]),add_months(stamp,SUPPORT_MONTHS),stamp+REFUND_WINDOW_DAYS*86400])
        return "queued_for_delivery" if rows else "duplicate_event"
    def status(self,sid):
        row=self._order(sid)
        rows=self._rows("SELECT state FROM vl_test_outbox WHERE session_id=?",[sid])
        state=rows[0]["state"] if rows else None
        return {"status":row["state"],"delivery":"manual_test_outbox_only","outbox_state":state,"needs_operator_recovery":state=="needs_private_handoff","token_fingerprint":None}
    def private_handoff(self,sid,verified_email,reference,*,now=None):
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}",str(reference)): raise CheckoutError("Private review required.")
        row=self._order(sid)
        if row["state"]!="paid" or row["email"]!=email_normalized(verified_email): raise CheckoutError("Order not deliverable.")
        session=self.gateway.retrieve(sid)
        self._validate_paid_session(session,row)
        self._verify_unrefunded(session)
        stamp=int(time.time()) if now is None else int(now)
        token=secrets.token_urlsafe(32)
        digest=hashlib.sha256(token.encode()).hexdigest()
        rows=self._rows("INSERT INTO vl_test_handoffs VALUES(?,?,?,?,?) ON CONFLICT(reference) DO NOTHING RETURNING reference",[reference,sid,digest,stamp,stamp+self.settings.token_ttl_seconds])
        if not rows: raise CheckoutError("Review reference already used; no token issued.")
        return token
    def download(self,token):
        if not isinstance(token,str) or not 35<=len(token)<=128: raise CheckoutError("Delivery unavailable.")
        digest=hashlib.sha256(token.encode()).hexdigest()
        # Reserve one download atomically before the R2 read. Failure consumes
        # the reservation (fail closed); operator can privately review/reissue.
        rows=self._rows("""UPDATE vl_test_outbox SET download_count=download_count+1
          WHERE state='delivered' AND expires_at>? AND download_count<? AND session_id IN (
          SELECT o.session_id FROM vl_test_orders o JOIN entitlements e ON e.session_id=o.session_id
          WHERE o.state='paid' AND e.sku='voiceledger_pro' AND e.state='active' AND e.token_hash=?)
          RETURNING session_id""",[int(time.time()),self.settings.max_downloads,digest])
        if len(rows)!=1: raise CheckoutError("Delivery access expired or unavailable.")
        session=self.gateway.retrieve(rows[0]["session_id"])
        self._verify_unrefunded(session)
        try: return self.hosted.deliver(token)
        except DeliveryError: raise CheckoutError("Delivery access expired or unavailable.") from None
    def db(self):
        raise CheckoutError("Local SQLite operator commands are not supported for D1.")
    def revoke_entitlement(self,*args,**kwargs):
        raise CheckoutError("Use signed TEST revocation events; operator D1 revocation requires separate review.")
