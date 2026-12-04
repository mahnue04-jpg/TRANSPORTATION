"""Integration tests use only a disposable loopback PostgreSQL CI service."""
import os
from datetime import datetime,timezone,timedelta
from uuid import uuid4
import pytest
from app.core.nova.commerce_growth_postgres_ledger import PostgresExecutionLedger
from app.core.nova.commerce_growth_postgres_sam import PostgresSamInbox
from app.core.nova.commerce_growth_sam_job import run_sam_job
from app.core.nova.commerce_growth_central import central_growth_summary

NOW=datetime(2026,12,4,6,tzinfo=timezone.utc)
NOTICE={"noticeId":"a"*32,"title":"Database analysis","fullParentPathName":"Synthetic agency"}
def fetch(_):
    return {"opportunitiesData":[NOTICE],"totalRecords":1}

@pytest.fixture
def stores():
    if os.getenv("NOVA_COMMERCE_LOCAL_POSTGRES_TEST")!="true":
        pytest.skip("Disposable local PostgreSQL service not enabled")
    import psycopg
    def connect():
        return psycopg.connect(host="127.0.0.1",port=5432,dbname="nova_commerce_ci",
                               user="nova_ci",password="nova_ci_local_only",connect_timeout=3)
    ledger=PostgresExecutionLedger(connect,staging_confirmed=True)
    inbox=PostgresSamInbox(connect,staging_confirmed=True)
    ledger.provision()
    inbox.provision()
    return ledger,inbox,uuid4().hex

def test_staging_guard():
    with pytest.raises(ValueError):
        PostgresExecutionLedger(lambda:None)
    with pytest.raises(ValueError):
        PostgresSamInbox(lambda:None)

def test_durable_federal_pipeline(stores):
    ledger,inbox,scope=stores
    calls=[]
    def source(params):
        calls.append(params)
        return fetch(params)
    def run(now):
        return run_sam_job(ledger,inbox,scope=scope,now=now,api_key="fixture",
                           enabled=True,fetcher=source)
    assert run(NOW)["status"]=="SUCCEEDED"
    assert run(NOW)["status"]=="DUPLICATE_SUPPRESSED"
    assert len(calls)==3
    assert run(NOW+timedelta(hours=2))["status"]=="SUCCEEDED"
    assert len(calls)==6
    assert len(inbox.recent(scope=scope))==1
    assert inbox.recent(scope=scope)[0]["capability_score"] is None
    assert inbox.recent(scope=scope+"other")==[]
    summary=central_growth_summary(ledger,authorized_scope=scope,now=NOW)
    assert summary["execution_counts"]["SUCCEEDED"]==2
    assert summary["live_activity_verified"] is False

def test_ledger_scope_and_completion(stores):
    ledger,_,scope=stores
    run=ledger.claim(scope=scope,job="test",period="one")
    assert run
    assert ledger.claim(scope=scope,job="test",period="one") is None
    with pytest.raises(ValueError):
        ledger.finish(scope=scope+"other",run_id=run,succeeded=True,counts={})
    ledger.finish(scope=scope,run_id=run,succeeded=True,counts={"observed":1})
    assert ledger.recent(scope=scope)[0]["summary"]=={"observed":1}
    with pytest.raises(ValueError):
        ledger.finish(scope=scope,run_id=run,succeeded=True,counts={})

def test_bad_batch_atomic(stores):
    _,inbox,scope=stores
    from app.core.nova.commerce_growth_sam import discover_sam
    result=discover_sam(now=NOW,api_key="fixture",enabled=True,fetcher=fetch)
    result["notices"].append({"identifier":"invalid"})
    with pytest.raises(ValueError):
        inbox.ingest(scope=scope,now=NOW,discovery=result)
    assert inbox.recent(scope=scope)==[]
