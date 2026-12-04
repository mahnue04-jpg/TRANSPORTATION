"""Staging-only persistent procurement verification queue.

Records are supplied and unverified. No network, outreach, or submission.
"""
import json
import sqlite3
from contextlib import closing
from datetime import timezone
from .commerce_growth_procurement import screen_procurement

class ProcurementQueue:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS procurement_queue (
                scope TEXT NOT NULL, issuer_key TEXT NOT NULL, notice_key TEXT NOT NULL,
                first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
                deadline TEXT, payload TEXT NOT NULL, observation_count INTEGER NOT NULL,
                PRIMARY KEY(scope,issuer_key,notice_key))""")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    @staticmethod
    def _scope(scope):
        if not isinstance(scope,str) or not scope.strip() or len(scope)>200:
            raise ValueError("Invalid owner scope")

    def observe(self, *, scope, record, now):
        self._scope(scope)
        result = screen_procurement(record, now=now)
        stamp = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        deadline = record.deadline.astimezone(timezone.utc).isoformat(timespec="microseconds") if record.deadline else None
        key = (scope,record.issuer.strip().casefold(),record.identifier.strip().casefold())
        payload = json.dumps(result,sort_keys=True,allow_nan=False)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT last_seen,payload,deadline FROM procurement_queue WHERE scope=? AND issuer_key=? AND notice_key=?",key).fetchone()
            if old and stamp < old[0]:
                return {"status":"STALE_OBSERVATION_IGNORED"}
            if old and stamp == old[0]:
                if payload == old[1] and deadline == old[2]:
                    return {"status":"DUPLICATE_SUPPRESSED"}
                previous = json.loads(old[1])
                blocked = previous["status"] == "SKIP" or result["status"] == "SKIP"
                result = {**result,"status":"SKIP" if blocked else "VERIFY_BEFORE_PURSUING",
                          "reasons":sorted(set(previous["reasons"] + result["reasons"] + ["CONFLICTING_OBSERVATIONS_AT_SAME_TIME"]))}
                payload = json.dumps(result,sort_keys=True,allow_nan=False)
                if old[1] == payload and old[2] is None:
                    return {"status":"DUPLICATE_SUPPRESSED"}
                deadline = None
            db.execute("""INSERT INTO procurement_queue VALUES (?,?,?,?,?,?,?,1)
                ON CONFLICT(scope,issuer_key,notice_key) DO UPDATE SET
                last_seen=excluded.last_seen,deadline=excluded.deadline,payload=excluded.payload,
                observation_count=procurement_queue.observation_count+1""",
                (*key,stamp,stamp,deadline,payload))
        return {"status":"UPDATED" if old else "NEW", "decision":result}

    def pending(self, *, scope, now, limit=20):
        self._scope(scope)
        if now.utcoffset() is None or type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Invalid review parameters")
        stamp=now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        with closing(self._connect()) as db:
            rows=db.execute("""SELECT payload,first_seen,last_seen,observation_count FROM procurement_queue
                WHERE scope=? AND (deadline IS NULL OR deadline>?) AND last_seen<=?
                AND json_extract(payload,'$.status')='VERIFY_BEFORE_PURSUING'
                ORDER BY json_extract(payload,'$.supplied_fit_score') DESC,last_seen DESC,issuer_key,notice_key LIMIT ?""",
                (scope,stamp,stamp,limit)).fetchall()
        return [{**json.loads(p),"first_seen":first,"last_seen":last,"observation_count":count}
                for p,first,last,count in rows]
