"""Private owner-approved report delivery without email blast or outreach.

Stores scoped delivery grants for customer-export packages. Retrieval is
owner-gated and local to the staging store. No messaging transports.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from contextlib import closing
from datetime import timezone


def _scope(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError("Invalid owner scope")
    return value


def _hash_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class GrowthAuditPrivateDeliveryStore:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(self._connect()) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS growth_audit_private_deliveries (
                scope TEXT NOT NULL,
                request_id TEXT NOT NULL,
                grant_id TEXT NOT NULL,
                token_hash TEXT NOT NULL,
                offer_id TEXT NOT NULL,
                report_json TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                retrieved_at TEXT,
                PRIMARY KEY(scope, request_id, grant_id))"""
            )
            db.execute(
                """CREATE UNIQUE INDEX IF NOT EXISTS growth_audit_private_token
                ON growth_audit_private_deliveries(scope, token_hash)"""
            )

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def create_delivery_grant(
        self,
        *,
        authorized_scope,
        owner_authenticated,
        request_id,
        offer_id,
        customer_report,
        now,
    ):
        _scope(authorized_scope)
        if owner_authenticated is not True:
            raise ValueError("Owner authentication required")
        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError("Request identifier required")
        if not isinstance(offer_id, str) or not offer_id.strip():
            raise ValueError("Offer identifier required")
        if not isinstance(customer_report, dict):
            raise ValueError("Customer report required")
        if customer_report.get("status") != "CUSTOMER_EXPORT_READY":
            raise ValueError("Customer export required")
        if customer_report.get("email_blast_authorized") is True:
            raise ValueError("Email blast not authorized")
        if customer_report.get("customer_outreach_authorized") is True:
            raise ValueError("Customer outreach not authorized")
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware time required")
        serialized = json.dumps(customer_report, sort_keys=True, allow_nan=False)
        if "<html" in serialized.casefold() or "<body" in serialized.casefold():
            raise ValueError("Private delivery must not include raw HTML")
        if len(serialized.encode("utf-8")) > 1_000_000:
            raise ValueError("Report exceeds delivery size bound")
        grant_id = f"pdg_{secrets.token_hex(8)}"
        token = f"pd_{secrets.token_urlsafe(24)}"
        stamp = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        with closing(self._connect()) as db, db:
            db.execute(
                """INSERT INTO growth_audit_private_deliveries
                (scope,request_id,grant_id,token_hash,offer_id,report_json,status,created_at,retrieved_at)
                VALUES (?,?,?,?,?,?,?,?,NULL)""",
                (
                    authorized_scope,
                    request_id.strip(),
                    grant_id,
                    _hash_token(token),
                    offer_id.strip(),
                    serialized,
                    "PRIVATE_DELIVERY_READY",
                    stamp,
                ),
            )
        return {
            "status": "PRIVATE_DELIVERY_READY",
            "grant_id": grant_id,
            "delivery_token": token,
            "request_id": request_id.strip(),
            "offer_id": offer_id.strip(),
            "delivery_channel": "private_owner_grant",
            "email_sent": False,
            "email_blast_authorized": False,
            "customer_outreach_authorized": False,
            "publication_authorized": False,
            "billing_authorized": False,
            "note": (
                "Private grant only. Owner must share the token out-of-band; "
                "this module never emails or messages customers."
            ),
        }

    def retrieve_delivery(
        self,
        *,
        authorized_scope,
        owner_authenticated,
        delivery_token,
        now,
    ):
        _scope(authorized_scope)
        if owner_authenticated is not True:
            raise ValueError("Owner authentication required")
        if not isinstance(delivery_token, str) or not delivery_token.startswith("pd_"):
            raise ValueError("Invalid delivery token")
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware time required")
        stamp = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        token_hash = _hash_token(delivery_token)
        with closing(self._connect()) as db, db:
            row = db.execute(
                """SELECT request_id, grant_id, offer_id, report_json, status
                FROM growth_audit_private_deliveries
                WHERE scope=? AND token_hash=?""",
                (authorized_scope, token_hash),
            ).fetchone()
            if not row:
                raise ValueError("Unknown private delivery grant")
            db.execute(
                """UPDATE growth_audit_private_deliveries
                SET retrieved_at=?, status=?
                WHERE scope=? AND token_hash=?""",
                (stamp, "PRIVATE_DELIVERY_RETRIEVED", authorized_scope, token_hash),
            )
        report = json.loads(row[3])
        return {
            "status": "PRIVATE_DELIVERY_RETRIEVED",
            "request_id": row[0],
            "grant_id": row[1],
            "offer_id": row[2],
            "prior_status": row[4],
            "customer_report": report,
            "source_mode": "recorded_unverified",
            "email_blast_authorized": False,
            "customer_outreach_authorized": False,
            "publication_authorized": False,
            "independently_verified": False,
        }

    def list_grants(self, *, authorized_scope, request_id):
        _scope(authorized_scope)
        with closing(self._connect()) as db:
            rows = db.execute(
                """SELECT grant_id, offer_id, status, created_at, retrieved_at
                FROM growth_audit_private_deliveries
                WHERE scope=? AND request_id=?
                ORDER BY created_at""",
                (authorized_scope, request_id.strip()),
            ).fetchall()
        return [
            {
                "grant_id": row[0],
                "offer_id": row[1],
                "status": row[2],
                "created_at": row[3],
                "retrieved_at": row[4],
                "delivery_token_revealed": False,
            }
            for row in rows
        ]
