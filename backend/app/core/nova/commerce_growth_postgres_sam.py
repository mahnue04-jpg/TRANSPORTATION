"""Durable staging SAM inbox; explicit provisioning, no network activity."""
import json
import re
from datetime import timezone

DDL = """CREATE TABLE IF NOT EXISTS nova_commerce_staging.sam_notices (
    scope TEXT NOT NULL, notice_id TEXT NOT NULL,
    first_seen TIMESTAMPTZ NOT NULL, last_seen TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL, PRIMARY KEY(scope,notice_id))"""

class PostgresSamInbox:
    def __init__(self,connect,*,staging_confirmed=False):
        if staging_confirmed is not True or not callable(connect):
            raise ValueError("Dedicated staging connection required")
        self.connect=connect

    def provision(self):
        with self.connect() as db, db.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS nova_commerce_staging")
            cur.execute(DDL)

    @staticmethod
    def _scope(scope):
        if not isinstance(scope,str) or not scope.strip() or len(scope)>200:
            raise ValueError("Invalid scope")

    def ingest(self,*,scope,now,discovery):
        self._scope(scope)
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware clock required")
        mode=discovery.get("source_mode")
        if discovery.get("status")!="OBSERVED" or mode not in {"sam_public_api","injected_fixture"}:
            raise ValueError("Successful discovery required")
        notices=discovery.get("notices")
        if not isinstance(notices,list) or len(notices)>300:
            raise ValueError("Invalid batch")
        stamp=now.astimezone(timezone.utc)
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
                     "source_mode":mode,"submission_authorized":False}
            batch.append((scope,identifier,stamp,stamp,json.dumps(payload,sort_keys=True)))
        with self.connect() as db, db.cursor() as cur:
            cur.executemany("""INSERT INTO nova_commerce_staging.sam_notices AS existing
                (scope,notice_id,first_seen,last_seen,payload) VALUES (%s,%s,%s,%s,%s::jsonb)
                ON CONFLICT(scope,notice_id) DO UPDATE SET last_seen=excluded.last_seen,payload=excluded.payload
                WHERE excluded.last_seen>existing.last_seen
                AND (existing.payload->>'source_mode'='injected_fixture'
                     OR excluded.payload->>'source_mode'='sam_public_api')""",batch)
        return {"observed":len(batch),"qualified":0,"submission_authorized":False}

    def recent(self,*,scope,limit=20):
        self._scope(scope)
        if type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Invalid limit")
        with self.connect() as db, db.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("""SELECT payload,first_seen,last_seen FROM nova_commerce_staging.sam_notices
                WHERE scope=%s ORDER BY last_seen DESC,notice_id LIMIT %s""",(scope,limit))
            rows=cur.fetchall()
        return [{**p,"first_seen":f.astimezone(timezone.utc).isoformat(),
                 "last_seen":l.astimezone(timezone.utc).isoformat()} for p,f,l in rows]
