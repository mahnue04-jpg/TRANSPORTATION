"""Staging-only durable owner comments, assignments, audit and scheduler controls.

Never dispatches agents, sends messages, charges payments or certifies revenue.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from html import escape
from pathlib import Path
from uuid import uuid4

DURABLE_DB_ROOTS = ("/var/data", "/data")

PRODUCT_IDS = frozenset({
    "voiceledger-personal", "voiceledger-business", "nova-operations-agent",
    "nova-growth-agent", "work-revenue", "nova-creative-studio",
    "cfss-budget-copilot", "ai-receptionist", "nova-snap", "nova-today",
    "nova-casting", "ask-nova", "central-intelligence", "commerce-intelligence",
    "search-intelligence", "nova-scheduler", "wealth-intelligence",
    "global-visibility",
})
PRIORITIES = frozenset({"low", "normal", "high", "urgent"})
ASSIGN_STATUSES = frozenset({"open", "in_progress", "blocked", "done", "cancelled"})
AGENT_STATUSES = frozenset({
    "unassigned", "queued", "running", "waiting_owner", "failed", "paused",
})
SECRET_RE = re.compile(r"(sk_|rk_|Bearer\s+[A-Za-z0-9_\-\.]+)", re.I)
TAG_RE = re.compile(r"<[^>]*>")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sanitize_text(value: str, *, max_len: int) -> str:
    if not isinstance(value, str):
        raise ValueError("Text required")
    cleaned = TAG_RE.sub("", value)
    cleaned = cleaned.replace("\x00", "")
    cleaned = escape(cleaned, quote=True).strip()
    if not cleaned or len(cleaned) > max_len:
        raise ValueError("Invalid text length")
    if SECRET_RE.search(cleaned):
        raise ValueError("Secrets are not permitted")
    return cleaned


def require_product(product_id: str) -> str:
    if product_id not in PRODUCT_IDS:
        raise ValueError("Unknown product")
    return product_id


def storage_durability_for_path(path: str) -> str:
    """SQLite durability is unverified until external restart acceptance."""
    # A path or environment flag is not proof of durable storage.
    return "ephemeral"


class _PostgresConnection:
    """Private schema adapter; requires a dedicated, least-privilege database role."""
    def __init__(self, dsn):
        import psycopg
        self.db = psycopg.connect(dsn, connect_timeout=5, sslmode="require")
        try:
            self.db.execute("SET search_path TO nova_central_owner_ops, pg_catalog")
            # Serialize owner-store transactions to preserve existing replay semantics.
            self.db.execute("SELECT pg_advisory_xact_lock(731904182)")
        except Exception:
            self.db.close()
            raise

    def execute(self, sql, params=()):
        return self.db.execute(sql.replace("?", "%s"), params)

    def executescript(self, sql):
        for statement in sql.split(";"):
            if statement.strip():
                self.db.execute(statement)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.db.commit()
        else:
            self.db.rollback()

    def close(self):
        self.db.close()


class OwnerOpsStore:
    """Tenant-scoped SQLite store. Path must be durable (not :memory:)."""

    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent database path required")
        self.postgres = self.path.startswith(("postgresql://", "postgres://"))
        if not self.postgres:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS comments (
                  id TEXT PRIMARY KEY,
                  organization_id TEXT NOT NULL,
                  owner_user_id TEXT NOT NULL,
                  product_id TEXT NOT NULL,
                  parent_id TEXT,
                  body_sanitized TEXT NOT NULL,
                  created_at TEXT NOT NULL,
                  idempotency_key TEXT NOT NULL,
                  UNIQUE(organization_id, idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS assignments (
                  id TEXT PRIMARY KEY,
                  organization_id TEXT NOT NULL,
                  owner_user_id TEXT NOT NULL,
                  product_id TEXT NOT NULL,
                  title TEXT NOT NULL,
                  priority TEXT NOT NULL,
                  due_date TEXT,
                  status TEXT NOT NULL,
                  agent_status TEXT NOT NULL,
                  progress_pct INTEGER NOT NULL,
                  evidence_refs TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  idempotency_key TEXT NOT NULL,
                  UNIQUE(organization_id, idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS audit_events (
                  id TEXT PRIMARY KEY,
                  organization_id TEXT NOT NULL,
                  actor_user_id TEXT NOT NULL,
                  action TEXT NOT NULL,
                  entity_type TEXT NOT NULL,
                  entity_id TEXT NOT NULL,
                  detail_sanitized TEXT,
                  created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS scheduler_controls (
                  organization_id TEXT PRIMARY KEY,
                  paused INTEGER NOT NULL,
                  last_heartbeat_at TEXT,
                  next_run_at TEXT,
                  updated_at TEXT NOT NULL
                );
                """
            )

    def _connect(self):
        if self.postgres:
            return _PostgresConnection(self.path)
        return sqlite3.connect(self.path, timeout=5)

    def _audit(self, db, *, organization_id, actor_user_id, action, entity_type, entity_id, detail=None):
        db.execute(
            "INSERT INTO audit_events (id,organization_id,actor_user_id,action,entity_type,entity_id,detail_sanitized,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (uuid4().hex, organization_id, actor_user_id, action, entity_type, entity_id, detail, _now()),
        )

    def create_comment(self, *, organization_id, owner_user_id, product_id, body, idempotency_key, parent_id=None):
        product_id = require_product(product_id)
        body = sanitize_text(body, max_len=4000)
        key = sanitize_text(idempotency_key, max_len=80)
        if parent_id is not None:
            if not isinstance(parent_id, str) or not re.fullmatch(r"[0-9a-f]{32}", parent_id):
                raise ValueError("Invalid parent")
        with closing(self._connect()) as db, db:
            if parent_id:
                row = db.execute(
                    "SELECT id FROM comments WHERE organization_id=? AND id=?",
                    (organization_id, parent_id),
                ).fetchone()
                if not row:
                    raise ValueError("Parent comment not found")
            existing = db.execute(
                "SELECT id,organization_id,owner_user_id,product_id,parent_id,body_sanitized,created_at,idempotency_key FROM comments WHERE organization_id=? AND idempotency_key=?",
                (organization_id, key),
            ).fetchone()
            if existing:
                return self._comment_row(existing)
            comment_id = uuid4().hex
            created = _now()
            db.execute(
                "INSERT INTO comments (id,organization_id,owner_user_id,product_id,parent_id,body_sanitized,created_at,idempotency_key) VALUES (?,?,?,?,?,?,?,?)",
                (comment_id, organization_id, owner_user_id, product_id, parent_id, body, created, key),
            )
            self._audit(
                db, organization_id=organization_id, actor_user_id=owner_user_id,
                action="comment_create", entity_type="comment", entity_id=comment_id,
                detail="Threaded reply" if parent_id else "Root comment",
            )
            return {
                "id": comment_id, "organization_id": organization_id, "owner_user_id": owner_user_id,
                "product_id": product_id, "parent_id": parent_id, "body": body,
                "created_at": created, "idempotency_key": key,
            }

    @staticmethod
    def _comment_row(row):
        return {
            "id": row[0], "organization_id": row[1], "owner_user_id": row[2], "product_id": row[3],
            "parent_id": row[4], "body": row[5], "created_at": row[6], "idempotency_key": row[7],
        }

    def list_comments(self, *, organization_id, owner_user_id, limit=50):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid limit")
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT id,organization_id,owner_user_id,product_id,parent_id,body_sanitized,created_at,idempotency_key FROM comments WHERE organization_id=? AND owner_user_id=? ORDER BY created_at DESC LIMIT ?",
                (organization_id, owner_user_id, limit),
            ).fetchall()
            return [self._comment_row(r) for r in rows]

    def create_assignment(
        self, *, organization_id, owner_user_id, product_id, title, idempotency_key,
        priority="normal", due_date=None,
    ):
        product_id = require_product(product_id)
        title = sanitize_text(title, max_len=200)
        key = sanitize_text(idempotency_key, max_len=80)
        if priority not in PRIORITIES:
            raise ValueError("Invalid priority")
        if due_date is not None:
            if not isinstance(due_date, str):
                raise ValueError("Invalid due date")
            date.fromisoformat(due_date)
        with closing(self._connect()) as db, db:
            existing = db.execute(
                "SELECT id,organization_id,owner_user_id,product_id,title,priority,due_date,status,agent_status,progress_pct,evidence_refs,updated_at,idempotency_key FROM assignments WHERE organization_id=? AND idempotency_key=?",
                (organization_id, key),
            ).fetchone()
            if existing:
                return self._assignment_row(existing)
            assign_id = uuid4().hex
            updated = _now()
            db.execute(
                "INSERT INTO assignments (id,organization_id,owner_user_id,product_id,title,priority,due_date,status,agent_status,progress_pct,evidence_refs,updated_at,idempotency_key) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (assign_id, organization_id, owner_user_id, product_id, title, priority, due_date,
                 "open", "unassigned", 0, "[]", updated, key),
            )
            self._audit(
                db, organization_id=organization_id, actor_user_id=owner_user_id,
                action="assignment_create", entity_type="assignment", entity_id=assign_id, detail=title,
            )
            return {
                "id": assign_id, "organization_id": organization_id, "owner_user_id": owner_user_id,
                "product_id": product_id, "title": title, "priority": priority, "due_date": due_date,
                "status": "open", "agent_status": "unassigned", "progress_pct": 0,
                "evidence_refs": [], "updated_at": updated, "idempotency_key": key,
            }

    @staticmethod
    def _assignment_row(row):
        return {
            "id": row[0], "organization_id": row[1], "owner_user_id": row[2], "product_id": row[3],
            "title": row[4], "priority": row[5], "due_date": row[6], "status": row[7],
            "agent_status": row[8], "progress_pct": row[9],
            "evidence_refs": json.loads(row[10] or "[]"), "updated_at": row[11],
            "idempotency_key": row[12],
        }

    def update_assignment(
        self, *, organization_id, owner_user_id, assignment_id, status=None, priority=None,
        due_date=None, agent_status=None, progress_pct=None, evidence_refs=None,
    ):
        if not isinstance(assignment_id, str) or not re.fullmatch(r"[0-9a-f]{32}", assignment_id):
            raise ValueError("Invalid assignment")
        with closing(self._connect()) as db, db:
            row = db.execute(
                "SELECT id,organization_id,owner_user_id,product_id,title,priority,due_date,status,agent_status,progress_pct,evidence_refs,updated_at,idempotency_key FROM assignments WHERE organization_id=? AND owner_user_id=? AND id=?",
                (organization_id, owner_user_id, assignment_id),
            ).fetchone()
            if not row:
                raise ValueError("Assignment not found")
            current = self._assignment_row(row)
            if status is not None:
                if status not in ASSIGN_STATUSES:
                    raise ValueError("Invalid status")
                current["status"] = status
            if priority is not None:
                if priority not in PRIORITIES:
                    raise ValueError("Invalid priority")
                current["priority"] = priority
            if due_date is not None:
                if due_date != "":
                    date.fromisoformat(due_date)
                current["due_date"] = due_date or None
            if agent_status is not None:
                if agent_status not in AGENT_STATUSES:
                    raise ValueError("Invalid agent status")
                current["agent_status"] = agent_status
            if progress_pct is not None:
                if type(progress_pct) is not int or not 0 <= progress_pct <= 100:
                    raise ValueError("Invalid progress")
                current["progress_pct"] = progress_pct
            if evidence_refs is not None:
                if (not isinstance(evidence_refs, list) or len(evidence_refs) > 20 or
                        any(not isinstance(x, str) or not x.strip() or len(x) > 300 for x in evidence_refs)):
                    raise ValueError("Invalid evidence")
                current["evidence_refs"] = [sanitize_text(x, max_len=300) for x in evidence_refs]
            current["updated_at"] = _now()
            db.execute(
                "UPDATE assignments SET priority=?,due_date=?,status=?,agent_status=?,progress_pct=?,evidence_refs=?,updated_at=? WHERE organization_id=? AND id=?",
                (current["priority"], current["due_date"], current["status"], current["agent_status"],
                 current["progress_pct"], json.dumps(current["evidence_refs"]), current["updated_at"],
                 organization_id, assignment_id),
            )
            self._audit(
                db, organization_id=organization_id, actor_user_id=owner_user_id,
                action="assignment_update", entity_type="assignment", entity_id=assignment_id,
                detail="status=" + current["status"] + ";agent=" + current["agent_status"],
            )
            return current

    def list_assignments(self, *, organization_id, owner_user_id, limit=50):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid limit")
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT id,organization_id,owner_user_id,product_id,title,priority,due_date,status,agent_status,progress_pct,evidence_refs,updated_at,idempotency_key FROM assignments WHERE organization_id=? AND owner_user_id=? ORDER BY updated_at DESC LIMIT ?",
                (organization_id, owner_user_id, limit),
            ).fetchall()
            return [self._assignment_row(r) for r in rows]

    def list_audit(self, *, organization_id, limit=100):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("Invalid limit")
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT id,organization_id,actor_user_id,action,entity_type,entity_id,detail_sanitized,created_at FROM audit_events WHERE organization_id=? ORDER BY created_at DESC LIMIT ?",
                (organization_id, limit),
            ).fetchall()
            return [{
                "id": r[0], "organization_id": r[1], "actor_user_id": r[2], "action": r[3],
                "entity_type": r[4], "entity_id": r[5], "detail": r[6], "created_at": r[7],
            } for r in rows]

    def _scheduler_row(self, db, organization_id):
        return db.execute(
            "SELECT organization_id,paused,last_heartbeat_at,next_run_at,updated_at FROM scheduler_controls WHERE organization_id=?",
            (organization_id,),
        ).fetchone()

    def record_scheduler_heartbeat(self, *, organization_id):
        """Record owner workspace presence only; never dispatches workers."""
        updated = _now()
        with closing(self._connect()) as db, db:
            row = self._scheduler_row(db, organization_id)
            paused = bool(row[1]) if row else False
            heartbeat = updated
            next_run = row[3] if row else None
            db.execute(
                "INSERT INTO scheduler_controls (organization_id,paused,last_heartbeat_at,next_run_at,updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(organization_id) DO UPDATE SET last_heartbeat_at=excluded.last_heartbeat_at, updated_at=excluded.updated_at",
                (organization_id, 1 if paused else 0, heartbeat, next_run, updated),
            )
        return self.get_scheduler(organization_id=organization_id)

    def set_scheduler(self, *, organization_id, actor_user_id, paused, next_run_at=None):
        if type(paused) is not bool:
            raise ValueError("Boolean paused required")
        if next_run_at is not None:
            if not isinstance(next_run_at, str):
                raise ValueError("Invalid next_run_at")
            datetime.fromisoformat(next_run_at.replace("Z", "+00:00"))
        updated = _now()
        with closing(self._connect()) as db, db:
            row = self._scheduler_row(db, organization_id)
            heartbeat = row[2] if row else None
            db.execute(
                "INSERT INTO scheduler_controls (organization_id,paused,last_heartbeat_at,next_run_at,updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(organization_id) DO UPDATE SET paused=excluded.paused, next_run_at=excluded.next_run_at, updated_at=excluded.updated_at",
                (organization_id, 1 if paused else 0, heartbeat, next_run_at, updated),
            )
            self._audit(
                db, organization_id=organization_id, actor_user_id=actor_user_id,
                action="scheduler_control", entity_type="scheduler", entity_id=organization_id,
                detail="paused=" + str(paused),
            )
            return {
                "organization_id": organization_id, "paused": paused,
                "last_heartbeat_at": heartbeat, "next_run_at": next_run_at, "updated_at": updated,
                "dispatch_authorized": False,
            }

    def get_scheduler(self, *, organization_id):
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT organization_id,paused,last_heartbeat_at,next_run_at,updated_at FROM scheduler_controls WHERE organization_id=?",
                (organization_id,),
            ).fetchone()
            if not row:
                return {
                    "organization_id": organization_id, "paused": False,
                    "last_heartbeat_at": None, "next_run_at": None, "updated_at": None,
                    "dispatch_authorized": False,
                }
            return {
                "organization_id": row[0], "paused": bool(row[1]),
                "last_heartbeat_at": row[2], "next_run_at": row[3], "updated_at": row[4],
                "dispatch_authorized": False,
            }

    def summary(self, *, organization_id, owner_user_id):
        comments = self.list_comments(organization_id=organization_id, owner_user_id=owner_user_id, limit=20)
        assignments = self.list_assignments(organization_id=organization_id, owner_user_id=owner_user_id, limit=20)
        events = self.list_audit(organization_id=organization_id, limit=20)
        scheduler = self.get_scheduler(organization_id=organization_id)
        # Legacy heartbeat values were owner presence, not worker evidence.
        scheduler["last_heartbeat_at"] = None
        return {
            "schema_version": 1,
            "mode": "read_only_owner_ops",
            "dispatch_authorized": False,
            "external_actions_authorized": False,
            "payment_writes_authorized": False,
            "storage_durability": ("postgresql_unverified" if self.postgres else storage_durability_for_path(self.path)),
            "comment_count": len(comments),
            "assignment_count": len(assignments),
            "audit_count": len(events),
            "comments": comments,
            "assignments": assignments,
            "events": events,
            "scheduler": scheduler,
        }
