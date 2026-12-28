"""SQLite-only, synthetic business review persistence; never uses DATABASE_URL."""
import json
import os
import sqlite3
import stat
import tempfile
import uuid
from pathlib import Path
from contextlib import closing

from .business_onboarding import SEGMENTS, SERVICES


class ReviewError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def review_db_path():
    """Private instance-local store, intentionally not configurable via DATABASE_URL."""
    directory = Path(tempfile.gettempdir()) / "amicor-health-v3-business-review"
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
        raise PermissionError("Unsafe review directory")
    filename = directory / "pilots.sqlite3"
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW
    fd = os.open(filename, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
            raise PermissionError("Unsafe review file")
    finally:
        os.close(fd)
    return filename


def _connect(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS business_pilots (
            id TEXT PRIMARY KEY, organization_id TEXT NOT NULL, created_by TEXT NOT NULL,
            request_key TEXT NOT NULL, segment TEXT NOT NULL, services_json TEXT NOT NULL,
            UNIQUE(organization_id, request_key)
        )""")
        db.commit()
        return db
    except Exception:
        db.close()
        raise


def _scope(ctx):
    org = (ctx.organization_id or "").strip()
    actor = (ctx.user_id or "").strip()
    if not org or not actor or len(org) > 64 or len(actor) > 36:
        raise ReviewError(403, "Verified organization context required")
    return org, actor


def register(path, ctx, *, request_key, segment, services):
    org, actor = _scope(ctx)
    if not isinstance(request_key, str) or not request_key.strip() or len(request_key) > 64:
        raise ReviewError(422, "Invalid request key")
    if segment not in SEGMENTS or not services or len(services) > 4 or any(s not in SERVICES for s in services):
        raise ReviewError(422, "Unsupported business scope")
    encoded = json.dumps(sorted(set(services)))
    with closing(_connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM business_pilots WHERE organization_id=? AND request_key=?", (org, request_key)).fetchone()
        if row is None:
            pilot_id = str(uuid.uuid4())
            db.execute("INSERT INTO business_pilots VALUES (?,?,?,?,?,?)", (pilot_id, org, actor, request_key, segment, encoded))
        else:
            if row["created_by"] != actor:
                raise ReviewError(404, "Registration not found")
            if row["segment"] != segment or row["services_json"] != encoded:
                raise ReviewError(409, "Request key already used for different scope")
            pilot_id = row["id"]
        return {"id":pilot_id,"state":"REGISTERED","segment":segment,
                "services":json.loads(encoded),"release_stop":True,
                "customer_activated":False,"payment_enabled":False}


def proposal(path, ctx, pilot_id):
    org, actor = _scope(ctx)
    with closing(_connect(path)) as db:
        row = db.execute("SELECT * FROM business_pilots WHERE id=? AND organization_id=? AND created_by=?", (pilot_id,org,actor)).fetchone()
        if row is None:
            raise ReviewError(404, "Registration not found")
        return {"id":row["id"],"segment":row["segment"],"services":json.loads(row["services_json"]),
                "proposed_cents":29900,"pricing_approved":False,"proposal_status":"DRAFT",
                "payment_enabled":False,"customer_activated":False,"release_stop":True}
