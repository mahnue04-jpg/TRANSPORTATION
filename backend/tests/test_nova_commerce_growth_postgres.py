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


def test_scheduler_two_periods_and_owner_reporting(stores):
    from app.core.nova.commerce_growth_scheduler import run_tick
    from app.core.nova.commerce_growth_worker import run_once
    from app.core.nova.commerce_growth_readonly import owner_scope
    from app.core.nova.commerce_growth_procurement_summary import procurement_inbox_summary
    ledger,inbox,uid=stores
    scope=owner_scope("synthetic-org",uid)
    env={"APP_ENV":"staging","AMICOR_ENVIRONMENT":"staging",
         "NOVA_COMMERCE_GROWTH_WORKER_ENABLED":"true",
         "NOVA_COMMERCE_GROWTH_SCHEDULER_ENABLED":"true",
         "NOVA_COMMERCE_GROWTH_STORAGE":"postgres",
         "NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED":"true",
         "NOVA_COMMERCE_GROWTH_OWNER_ORG":"synthetic-org",
         "NOVA_COMMERCE_GROWTH_OWNER_USER_ID":uid,
         "NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED":"true",
         "NOVA_COMMERCE_GROWTH_SAM_ENABLED":"true",
         "NOVA_COMMERCE_GROWTH_SAM_API_KEY":"fixture"}
    calls={"website":0,"sam":0}
    def website(url):
        calls["website"]+=1
        return 200,"<html><head><title>Synthetic page</title></head><body>Fixture</body></html>"
    def sam(params):
        calls["sam"]+=1
        return fetch(params)
    def runner(config,*,now):
        return run_once(config,now=now,postgres_connect=ledger.connect,
                        fetcher=website,sam_fetcher=sam)
    # The disposable CI database uses its provisioning role. Production
    # privilege checks are tested separately; no actual hosted access here.
    def tick(now):
        return run_tick(env,now=now,runner=runner,
                        preflight=lambda config,reader:{"status":"PASS"})
    assert tick(NOW)["status"]=="SUCCEEDED"
    assert tick(NOW)["jobs"]==[
        {"job":"website_audit","status":"DUPLICATE_SUPPRESSED"},
        {"job":"sam_discovery","status":"DUPLICATE_SUPPRESSED"}]
    assert calls=={"website":2,"sam":3}
    assert tick(NOW+timedelta(hours=2))["status"]=="SUCCEEDED"
    assert calls=={"website":4,"sam":6}
    summary=central_growth_summary(ledger,authorized_scope=scope,now=NOW)
    assert summary["execution_counts"]["SUCCEEDED"]==4
    assert summary["live_activity_verified"] is False
    assert ledger.recent(scope=scope+"other")==[]
    report=procurement_inbox_summary(inbox,authorized_scope=scope,now=NOW)
    assert report["fixture_record_count"]==1
    assert report["api_record_count"]==0
    assert report["qualified_opportunity_count"]==0
    assert report["production_ready"] is False
    assert inbox.recent(scope=scope+"other")==[]


def test_staging_leads_durable_scheduler(stores):
    from app.core.nova.commerce_growth_scheduler import run_tick
    from app.core.nova.commerce_growth_worker import run_once
    from app.core.nova.commerce_growth_readonly import owner_scope
    ledger,_,uid=stores
    scope=owner_scope("synthetic-org",uid)
    key="c"*64
    env=dict(APP_ENV="staging",AMICOR_ENVIRONMENT="staging",
        NOVA_COMMERCE_GROWTH_WORKER_ENABLED="true",
        NOVA_COMMERCE_GROWTH_SCHEDULER_ENABLED="true",
        NOVA_COMMERCE_GROWTH_STORAGE="postgres",
        NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED="true",
        NOVA_COMMERCE_GROWTH_OWNER_ORG="synthetic-org",
        NOVA_COMMERCE_GROWTH_OWNER_USER_ID=uid,
        NOVA_COMMERCE_GROWTH_LEAD_SUMMARY_ENABLED="true",
        NOVA_COMMERCE_GROWTH_LEAD_MACHINE_FETCH_ENABLED="true",
        NOVA_COMMERCE_GROWTH_LEAD_DATA_MODE="staging",
        NOVA_COMMERCE_GROWTH_LEAD_STAGING_READ_ENABLED="true",
        NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED="false",
        NOVA_COMMERCIAL_STAGING_READ_SECRET=key)
    calls=[]
    def source(secret):
        assert secret==key
        calls.append(True)
        return dict(ok=True,source="AMICOR_LEADS",mode="staging_machine_aggregate",
            listed_keys=2,selected_keys=2,unreadable_records=0,
            consented_inquiry_records=2,product_counts={"Nova Operations Agent":2},
            coverage_complete=True,unique_buyers_verified=False,payment_verified=False,
            external_actions_authorized=False)
    def runner(config,*,now):
        result=run_once(config,now=now,postgres_connect=ledger.connect,lead_fetcher=source)
        assert result["source_authentication_performed"] is False
        assert result["revenue_verified"] is False
        return result
    def tick(now):
        return run_tick(env,now=now,runner=runner,
                        preflight=lambda config,reader:{"status":"PASS"})
    assert tick(NOW)["jobs"]==[{"job":"lead_summary_review","status":"SUCCEEDED"}]
    assert tick(NOW)["jobs"]==[{"job":"lead_summary_review","status":"DUPLICATE_SUPPRESSED"}]
    assert tick(NOW+timedelta(hours=2))["jobs"]==[{"job":"lead_summary_review","status":"SUCCEEDED"}]
    assert len(calls)==2
    # Reconstruct the reader, proving persistence beyond the worker instance.
    reader=PostgresExecutionLedger(ledger.connect,staging_confirmed=True)
    rows=reader.recent(scope=scope)
    assert len(rows)==2
    assert all(row["summary"]==dict(observed=2,qualified=0,held=2,errors=0) for row in rows)
    assert reader.recent(scope=owner_scope("synthetic-org","other-"+uid))==[]
    assert key not in str(rows)
    summary=central_growth_summary(reader,authorized_scope=scope,now=NOW+timedelta(hours=2))
    assert summary["execution_counts"]["SUCCEEDED"]==2
    assert summary["live_activity_verified"] is False
