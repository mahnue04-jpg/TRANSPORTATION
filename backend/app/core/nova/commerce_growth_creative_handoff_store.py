"""Persist Growth→Creative prepare handoffs for Creative owner review.

Stores scoped brief-request packages without authorizing paid generation,
provider submission, outreach, or LIVE Stripe.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
from contextlib import closing
from datetime import timezone


def _scope(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError("Invalid owner scope")
    return value


class GrowthCreativeHandoffStore:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(self._connect()) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS growth_creative_handoffs (
                scope TEXT NOT NULL,
                request_id TEXT NOT NULL,
                handoff_id TEXT NOT NULL,
                offer_id TEXT NOT NULL,
                package_json TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                retrieved_at TEXT,
                PRIMARY KEY(scope, request_id, handoff_id))"""
            )

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def persist_handoff(
        self,
        *,
        authorized_scope,
        owner_authenticated,
        request_id,
        bridge_package,
        now,
    ):
        _scope(authorized_scope)
        if owner_authenticated is not True:
            raise ValueError("Owner authentication required")
        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError("Request identifier required")
        if not isinstance(bridge_package, dict):
            raise ValueError("Bridge package required")
        if bridge_package.get("status") != "READY_FOR_CREATIVE_OWNER_REVIEW":
            raise ValueError("Creative-ready bridge package required")
        if bridge_package.get("paid_generation_authorized") is not False:
            raise ValueError("Paid generation must remain unauthorized")
        if bridge_package.get("provider_submission_authorized") is True:
            raise ValueError("Provider submission not authorized")
        if bridge_package.get("customer_outreach_authorized") is True:
            raise ValueError("Customer outreach not authorized")
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware time required")
        # Persist prepare package without raw HTML bodies.
        serialized = json.dumps(bridge_package, sort_keys=True, allow_nan=False)
        if "<html" in serialized.casefold() or "<body" in serialized.casefold():
            raise ValueError("Creative handoff must not include raw HTML")
        if len(serialized.encode("utf-8")) > 1_000_000:
            raise ValueError("Handoff exceeds size bound")
        handoff_id = f"gch_{secrets.token_hex(8)}"
        stamp = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        offer_id = str((bridge_package.get("source") or {}).get("offer_id") or "").strip()
        if not offer_id:
            raise ValueError("Offer identifier required")
        with closing(self._connect()) as db, db:
            db.execute(
                """INSERT INTO growth_creative_handoffs
                (scope,request_id,handoff_id,offer_id,package_json,status,created_at,retrieved_at)
                VALUES (?,?,?,?,?,?,?,NULL)""",
                (
                    authorized_scope,
                    request_id.strip(),
                    handoff_id,
                    offer_id,
                    serialized,
                    "CREATIVE_HANDOFF_READY",
                    stamp,
                ),
            )
        return {
            "status": "CREATIVE_HANDOFF_READY",
            "handoff_id": handoff_id,
            "offer_id": offer_id,
            "request_id": request_id.strip(),
            "paid_generation_authorized": False,
            "provider_submission_authorized": False,
            "customer_outreach_authorized": False,
            "create_brief_authorized": False,
            "delivery_channel": "private_creative_handoff_store",
            "note": (
                "Persisted Growth→Creative prepare handoff for Creative owner review. "
                "Does not create Studio projects or spend."
            ),
        }

    def list_handoffs(self, *, authorized_scope, request_id=None):
        _scope(authorized_scope)
        query = (
            "SELECT handoff_id, request_id, offer_id, status, created_at, retrieved_at "
            "FROM growth_creative_handoffs WHERE scope=? "
        )
        params = [authorized_scope]
        if request_id is not None:
            if not isinstance(request_id, str) or not request_id.strip():
                raise ValueError("Request identifier required")
            query += "AND request_id=? "
            params.append(request_id.strip())
        query += "ORDER BY created_at DESC"
        with closing(self._connect()) as db:
            rows = db.execute(query, params).fetchall()
        return tuple(
            {
                "handoff_id": row[0],
                "request_id": row[1],
                "offer_id": row[2],
                "status": row[3],
                "created_at": row[4],
                "retrieved_at": row[5],
                "paid_generation_authorized": False,
            }
            for row in rows
        )

    def retrieve_handoff(
        self,
        *,
        authorized_scope,
        owner_authenticated,
        handoff_id,
        now,
    ):
        _scope(authorized_scope)
        if owner_authenticated is not True:
            raise ValueError("Owner authentication required")
        if not isinstance(handoff_id, str) or not handoff_id.strip():
            raise ValueError("Handoff identifier required")
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware time required")
        stamp = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        with closing(self._connect()) as db, db:
            row = db.execute(
                """SELECT package_json, status, offer_id, request_id
                FROM growth_creative_handoffs WHERE scope=? AND handoff_id=?""",
                (authorized_scope, handoff_id.strip()),
            ).fetchone()
            if row is None:
                raise ValueError("Handoff not found")
            db.execute(
                """UPDATE growth_creative_handoffs SET retrieved_at=?, status=?
                WHERE scope=? AND handoff_id=?""",
                (stamp, "CREATIVE_HANDOFF_RETRIEVED", authorized_scope, handoff_id.strip()),
            )
        package = json.loads(row[0])
        return {
            "status": "CREATIVE_HANDOFF_RETRIEVED",
            "handoff_id": handoff_id.strip(),
            "offer_id": row[2],
            "request_id": row[3],
            "bridge_package": package,
            "paid_generation_authorized": False,
            "provider_submission_authorized": False,
            "retrieved_at": stamp,
        }
