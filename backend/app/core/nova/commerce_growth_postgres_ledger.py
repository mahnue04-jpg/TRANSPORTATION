"""PostgreSQL execution ledger for isolated staging.

The caller supplies a dedicated connection factory. Schema provisioning is explicit;
ordinary reads and execution never create or migrate tables.
"""
import json
from datetime import datetime, timezone
from uuid import uuid4

DDL = """CREATE TABLE IF NOT EXISTS nova_commerce_staging.execution_runs (
    scope TEXT NOT NULL, job TEXT NOT NULL, period TEXT NOT NULL,
    run_id TEXT NOT NULL UNIQUE, status TEXT NOT NULL CHECK(status IN ('RUNNING','SUCCEEDED','FAILED')),
    started_at TIMESTAMPTZ NOT NULL, finished_at TIMESTAMPTZ, summary JSONB,
    PRIMARY KEY(scope,job,period))"""

class PostgresExecutionLedger:
    def __init__(self, connect, *, staging_confirmed=False):
        if staging_confirmed is not True or not callable(connect):
            raise ValueError("Dedicated staging connection required")
        self.connect=connect

    def provision(self):
        with self.connect() as db, db.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS nova_commerce_staging")
            cur.execute(DDL)

    @staticmethod
    def _validate_scope(scope):
        if not isinstance(scope,str) or not scope.strip() or len(scope)>200:
            raise ValueError("Invalid scope")

    def claim(self, *, scope, job, period):
        for value in (scope,job,period):
            self._validate_scope(value)
        run_id=uuid4().hex
        with self.connect() as db, db.cursor() as cur:
            cur.execute("""INSERT INTO nova_commerce_staging.execution_runs
                (scope,job,period,run_id,status,started_at)
                VALUES (%s,%s,%s,%s,'RUNNING',CURRENT_TIMESTAMP)
                ON CONFLICT(scope,job,period) DO NOTHING RETURNING run_id""",
                (scope,job,period,run_id))
            row=cur.fetchone()
            return row[0] if row else None

    def finish(self, *, scope, run_id, succeeded, counts):
        self._validate_scope(scope)
        self._validate_scope(run_id)
        if type(succeeded) is not bool or not isinstance(counts,dict):
            raise ValueError("Invalid completion")
        if any(k not in {"observed","qualified","held","errors"} or type(v) is not int or v<0 for k,v in counts.items()):
            raise ValueError("Invalid counts")
        if succeeded and counts.get("errors",0):
            raise ValueError("Successful run cannot report errors")
        with self.connect() as db, db.cursor() as cur:
            cur.execute("""UPDATE nova_commerce_staging.execution_runs
                SET status=%s,finished_at=CURRENT_TIMESTAMP,summary=%s::jsonb
                WHERE scope=%s AND run_id=%s AND status='RUNNING'""",
                ("SUCCEEDED" if succeeded else "FAILED",json.dumps(counts),scope,run_id))
            if cur.rowcount!=1:
                raise ValueError("Unknown or finalized run")

    def recent(self, *, scope, limit=20):
        self._validate_scope(scope)
        if type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Invalid limit")
        with self.connect() as db, db.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("""SELECT job,period,run_id,status,started_at,finished_at,summary
                FROM nova_commerce_staging.execution_runs WHERE scope=%s
                ORDER BY started_at DESC,run_id DESC LIMIT %s""",(scope,limit))
            rows=cur.fetchall()
        return [{"job":r[0],"period":r[1],"run_id":r[2],"status":r[3],
                 "started_at":r[4].astimezone(timezone.utc).isoformat(),
                 "finished_at":r[5].astimezone(timezone.utc).isoformat() if r[5] else None,
                 "summary":r[6]} for r in rows]
