"""Persistent raw SAM notice intake, isolated from qualified procurement records."""
import json
import re
import sqlite3
from contextlib import closing
from datetime import timezone

class SamNoticeInbox:
    def __init__(self,path):
        self.path=str(path)
        if not self.path or self.path==":memory:":
            raise ValueError("Persistent path required")
        with closing(sqlite3.connect(self.path,timeout=5)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS sam_notice_inbox(
                scope TEXT NOT NULL, notice_id TEXT NOT NULL, first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(scope,notice_id))""")

    @staticmethod
    def _scope(scope):
        if not isinstance(scope,str) or not scope.strip() or len(scope)>200:
            raise ValueError("Invalid scope")

    def ingest(self,*,scope,now,discovery):
        self._scope(scope)
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware clock required")
        if discovery.get("status")!="OBSERVED" or discovery.get("source_mode") not in {"sam_public_api","injected_fixture"}:
            raise ValueError("Successful discovery required")
        notices=discovery.get("notices")
        if not isinstance(notices,list) or len(notices)>300:
            raise ValueError("Invalid batch")
        stamp=now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        batch=[]
        seen=set()
        for item in notices:
            identifier=item.get("identifier")
            if not isinstance(identifier,str) or not re.fullmatch("[0-9a-f]{32}",identifier) or identifier in seen:
                raise ValueError("Invalid or duplicate notice identifier")
            seen.add(identifier)
            fields={}
            for key,limit in (("issuer",300),("title",500),("deadline_raw",100),("naics",6)):
                value=item.get(key)
                if not isinstance(value,str) or len(value)>limit or (key in {"issuer","title"} and not value.strip()):
                    raise ValueError("Invalid notice field")
                fields[key]=value
            payload={**fields,"identifier":identifier,"source_url":"https://sam.gov/opp/"+identifier+"/view",
                     "status":"UNVERIFIED_DISCOVERY","capability_score":None,
                     "fee_status":"unknown","eligibility_status":"unknown","availability_status":"unknown",
                     "source_mode":discovery["source_mode"],"submission_authorized":False}
            batch.append((scope,identifier,stamp,stamp,json.dumps(payload,sort_keys=True)))
        with closing(sqlite3.connect(self.path,timeout=5)) as db, db:
            db.executemany("""INSERT INTO sam_notice_inbox VALUES(?,?,?,?,?)
                ON CONFLICT(scope,notice_id) DO UPDATE SET last_seen=excluded.last_seen,payload=excluded.payload
                WHERE excluded.last_seen>sam_notice_inbox.last_seen
                AND (json_extract(sam_notice_inbox.payload,'$.source_mode')='injected_fixture'
                OR json_extract(excluded.payload,'$.source_mode')='sam_public_api')""",batch)
        return {"observed":len(batch),"qualified":0,"submission_authorized":False}

    def recent(self,*,scope,limit=20):
        self._scope(scope)
        if type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Invalid limit")
        with closing(sqlite3.connect(self.path,timeout=5)) as db:
            rows=db.execute("SELECT payload,first_seen,last_seen FROM sam_notice_inbox WHERE scope=? ORDER BY last_seen DESC,notice_id LIMIT ?",(scope,limit)).fetchall()
        return [{**json.loads(p),"first_seen":f,"last_seen":l} for p,f,l in rows]
