"""Read-only staging ledger access for the owner API."""
import json
import sqlite3
from pathlib import Path
from contextlib import closing

def owner_scope(organization_id, user_id):
    if not organization_id or not user_id:
        raise ValueError("Owner identity required")
    return json.dumps([str(organization_id), str(user_id)], separators=(",", ":"))

class ReadOnlyLedger:
    def __init__(self, path):
        candidate = Path(path)
        if not candidate.is_absolute() or not candidate.is_file():
            raise ValueError("Existing dedicated ledger required")
        self.uri = candidate.resolve().as_uri() + "?mode=ro"

    def recent(self, *, scope, limit=20):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid limit")
        with closing(sqlite3.connect(self.uri, uri=True, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            rows = db.execute(
                "SELECT job,status,started_at,finished_at,summary FROM runs WHERE scope=? ORDER BY started_at DESC,run_id DESC LIMIT ?",
                (scope,limit)).fetchall()
            result = []
            for row in rows:
                record = dict(row)
                raw = record.pop("summary")
                try:
                    # Only bounded JSON enters the reporting adapter; malformed
                    # data is unavailable, not a zero or a verified result.
                    record["summary"] = json.loads(raw) if isinstance(raw, str) and len(raw) <= 2048 else None
                except (ValueError, RecursionError):
                    record["summary"] = None
                result.append(record)
            return result
