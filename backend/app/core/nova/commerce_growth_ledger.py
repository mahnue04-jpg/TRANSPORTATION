"""Local staging execution ledger. Not a deployed scheduler or production datastore."""
import sqlite3
import json
from datetime import datetime, timezone
from contextlib import closing
from uuid import uuid4

class ExecutionLedger:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent database path required")
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
                scope TEXT NOT NULL, job TEXT NOT NULL, period TEXT NOT NULL,
                run_id TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
                started_at TEXT NOT NULL, finished_at TEXT, summary TEXT,
                PRIMARY KEY(scope,job,period))""")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    def claim(self, *, scope, job, period):
        if not all(isinstance(x,str) and x.strip() and len(x)<=200 for x in (scope,job,period)):
            raise ValueError("Valid scope, job and period required")
        run_id = uuid4().hex
        with closing(self._connect()) as db, db:
            cursor = db.execute("INSERT OR IGNORE INTO runs (scope,job,period,run_id,status,started_at) VALUES (?,?,?,?,?,?)",
                                (scope,job,period,run_id,"RUNNING",self._now()))
            return run_id if cursor.rowcount == 1 else None

    def finish(self, *, scope, run_id, succeeded, counts):
        if type(succeeded) is not bool:
            raise ValueError("Boolean completion required")
        allowed = {"observed", "qualified", "held", "errors"}
        if not isinstance(counts,dict) or any(k not in allowed or type(v) is not int or v<0 for k,v in counts.items()):
            raise ValueError("Only nonnegative aggregate counts permitted")
        if succeeded and counts.get("errors",0):
            raise ValueError("Successful run cannot report errors")
        summary = json.dumps(counts, sort_keys=True)
        with closing(self._connect()) as db, db:
            cursor = db.execute("UPDATE runs SET status=?,finished_at=?,summary=? WHERE scope=? AND run_id=? AND status='RUNNING'",
                                ("SUCCEEDED" if succeeded else "FAILED",self._now(),summary,scope,run_id))
            if cursor.rowcount != 1:
                raise ValueError("Unknown or already finalized run")

    def recent(self, *, scope, limit=20):
        if type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Invalid limit")
        with closing(self._connect()) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT job,period,run_id,status,started_at,finished_at,summary FROM runs WHERE scope=? ORDER BY started_at DESC,run_id DESC LIMIT ?",(scope,limit)).fetchall()
            return [{**dict(r),"summary":json.loads(r["summary"]) if r["summary"] else None} for r in rows]
