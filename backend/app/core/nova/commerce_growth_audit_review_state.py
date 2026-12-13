"""Durable owner-review and calendar task state for growth audits.

Persists scoped review tasks and package summaries without HTML snapshots.
No messaging, publication, or billing. Cross-tenant access fails closed.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import timezone

_TASK_TYPES = frozenset(
    {
        "OWNER_PACKAGE_REVIEW",
        "CUSTOMER_EXPORT",
        "CALENDAR_DAY",
        "CHECKOUT_TEST",
    }
)
_TASK_STATUSES = frozenset(
    {
        "OPEN",
        "IN_REVIEW",
        "APPROVED",
        "REJECTED",
        "COMPLETED",
        "CANCELLED",
    }
)


def _scope(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError("Invalid owner scope")
    return value


class GrowthAuditReviewStateStore:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(self._connect()) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS growth_audit_review_tasks (
                scope TEXT NOT NULL,
                request_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                task_type TEXT NOT NULL,
                status TEXT NOT NULL,
                day INTEGER,
                summary TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(scope, request_id, task_id))"""
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS growth_audit_review_packages (
                scope TEXT NOT NULL,
                request_id TEXT NOT NULL,
                offer_id TEXT NOT NULL,
                package_summary TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(scope, request_id))"""
            )

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def record_package_for_review(
        self,
        *,
        authorized_scope,
        owner_authenticated,
        request_id,
        offer_id,
        package_summary,
        calendar,
        now,
    ):
        _scope(authorized_scope)
        if owner_authenticated is not True:
            raise ValueError("Owner authentication required")
        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError("Request identifier required")
        if not isinstance(offer_id, str) or not offer_id.strip():
            raise ValueError("Offer identifier required")
        if not isinstance(package_summary, dict):
            raise ValueError("Package summary required")
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware time required")
        # Never persist HTML or full page bodies.
        serialized = json.dumps(package_summary, sort_keys=True, allow_nan=False)
        if "<html" in serialized.casefold() or "<body" in serialized.casefold():
            raise ValueError("Review state must not include raw HTML")
        stamp = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        request_id = request_id.strip()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """INSERT OR REPLACE INTO growth_audit_review_packages
                (scope,request_id,offer_id,package_summary,status,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?)""",
                (
                    authorized_scope,
                    request_id,
                    offer_id,
                    serialized,
                    "PACKAGE_OWNER_REVIEW",
                    stamp,
                    stamp,
                ),
            )
            db.execute(
                """INSERT OR REPLACE INTO growth_audit_review_tasks
                (scope,request_id,task_id,task_type,status,day,summary,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    authorized_scope,
                    request_id,
                    "owner-package-review",
                    "OWNER_PACKAGE_REVIEW",
                    "OPEN",
                    None,
                    json.dumps(
                        {
                            "fix_count": package_summary.get("fix_count"),
                            "brief_count": package_summary.get("brief_count"),
                        },
                        sort_keys=True,
                    ),
                    stamp,
                    stamp,
                ),
            )
            if not isinstance(calendar, (tuple, list)):
                raise ValueError("Calendar rows required")
            for row in calendar:
                if not isinstance(row, dict) or "day" not in row or "task" not in row:
                    raise ValueError("Invalid calendar row")
                day = row["day"]
                if type(day) is not int or not 1 <= day <= 30:
                    raise ValueError("Calendar day out of bounds")
                task_text = str(row["task"]).strip()
                if not 4 <= len(task_text) <= 250:
                    raise ValueError("Invalid calendar task")
                db.execute(
                    """INSERT OR REPLACE INTO growth_audit_review_tasks
                    (scope,request_id,task_id,task_type,status,day,summary,created_at,updated_at)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                    (
                        authorized_scope,
                        request_id,
                        f"calendar-day-{day}",
                        "CALENDAR_DAY",
                        "OPEN",
                        day,
                        json.dumps({"task": task_text}, sort_keys=True),
                        stamp,
                        stamp,
                    ),
                )
        return {
            "status": "REVIEW_STATE_RECORDED",
            "request_id": request_id,
            "task_count": 1 + len(calendar),
            "publication_authorized": False,
            "billing_authorized": False,
        }

    def update_task_status(
        self,
        *,
        authorized_scope,
        owner_authenticated,
        request_id,
        task_id,
        status,
        now,
    ):
        _scope(authorized_scope)
        if owner_authenticated is not True:
            raise ValueError("Owner authentication required")
        if status not in _TASK_STATUSES:
            raise ValueError("Unknown task status")
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware time required")
        stamp = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        with closing(self._connect()) as db, db:
            cursor = db.execute(
                """UPDATE growth_audit_review_tasks
                SET status=?, updated_at=?
                WHERE scope=? AND request_id=? AND task_id=?""",
                (status, stamp, authorized_scope, request_id.strip(), task_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("Unknown review task")
        return {"status": status, "request_id": request_id.strip(), "task_id": task_id}

    def list_tasks(self, *, authorized_scope, request_id):
        _scope(authorized_scope)
        with closing(self._connect()) as db:
            rows = db.execute(
                """SELECT task_id, task_type, status, day, summary, created_at, updated_at
                FROM growth_audit_review_tasks
                WHERE scope=? AND request_id=?
                ORDER BY COALESCE(day, 0), task_id""",
                (authorized_scope, request_id.strip()),
            ).fetchall()
        return [
            {
                "task_id": row[0],
                "task_type": row[1],
                "status": row[2],
                "day": row[3],
                "summary": json.loads(row[4]),
                "created_at": row[5],
                "updated_at": row[6],
            }
            for row in rows
        ]

    def get_package_summary(self, *, authorized_scope, request_id):
        _scope(authorized_scope)
        with closing(self._connect()) as db:
            row = db.execute(
                """SELECT offer_id, package_summary, status, created_at, updated_at
                FROM growth_audit_review_packages
                WHERE scope=? AND request_id=?""",
                (authorized_scope, request_id.strip()),
            ).fetchone()
        if not row:
            raise ValueError("Unknown review package")
        return {
            "offer_id": row[0],
            "package_summary": json.loads(row[1]),
            "status": row[2],
            "created_at": row[3],
            "updated_at": row[4],
        }
