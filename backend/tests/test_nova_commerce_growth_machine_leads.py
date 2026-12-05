from datetime import datetime, timezone, timedelta
import pytest
from app.core.nova.commerce_growth_worker import run_once
from app.core.nova.commerce_growth_scheduler import run_tick
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_readonly import owner_scope

NOW=datetime(2026,12,5,12,tzinfo=timezone.utc)
SECRET="a"*64
BASE=dict(APP_ENV="staging",AMICOR_ENVIRONMENT="staging",
    NOVA_COMMERCE_GROWTH_WORKER_ENABLED="true",
    NOVA_COMMERCE_GROWTH_JOB="lead_summary_review",
    NOVA_COMMERCE_GROWTH_LEAD_SUMMARY_ENABLED="true",
    NOVA_COMMERCE_GROWTH_LEAD_MACHINE_FETCH_ENABLED="true",
    NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED="true",
    NOVA_COMMERCIAL_LEAD_READ_SECRET=SECRET,
    NOVA_COMMERCE_GROWTH_OWNER_ORG="org",NOVA_COMMERCE_GROWTH_OWNER_USER_ID="owner")

def snapshot():
    return dict(ok=True,source="AMICOR_LEADS",mode="machine_authenticated_aggregate",
        listed_keys=4,selected_keys=4,unreadable_records=0,consented_inquiry_records=3,
        product_counts={"Nova Operations Agent":2,"Nova Growth Agent":1},
        coverage_complete=True,unique_buyers_verified=False,payment_verified=False,
        external_actions_authorized=False)

@pytest.fixture
def configured(tmp_path):
    path=tmp_path/"ledger.db"
    ledger=ExecutionLedger(path)
    return dict(BASE,NOVA_COMMERCE_GROWTH_LEDGER=str(path)),ledger

def no_fetch(*a,**k):pytest.fail("Unexpected network access")

def test_two_distinct_periods_and_duplicate(configured):
    env,ledger=configured
    calls=[]
    def fetch(key):
        assert key==SECRET
        calls.append(key)
        return snapshot()
    first=run_once(env,now=NOW,lead_fetcher=fetch)
    assert first["status"]=="SUCCEEDED"
    assert first["counts"]==dict(observed=3,qualified=0,held=3,errors=0)
    assert first["source_authentication_performed"] is False
    assert first["revenue_verified"] is False
    assert run_once(env,now=NOW+timedelta(minutes=30),lead_fetcher=fetch)["status"]=="DUPLICATE_SUPPRESSED"
    assert run_once(env,now=NOW+timedelta(hours=2),lead_fetcher=fetch)["status"]=="SUCCEEDED"
    assert len(calls)==2
    rows=ledger.recent(scope=owner_scope("org","owner"))
    assert len(rows)==2
    assert ledger.recent(scope=owner_scope("org","other"))==[]
    assert SECRET not in str(rows)

@pytest.mark.parametrize("patch,status",[
    ({"APP_ENV":"production"},"DISABLED"),
    ({"NOVA_COMMERCE_GROWTH_LEAD_SUMMARY_ENABLED":"false"},"DISABLED"),
    ({"NOVA_COMMERCE_GROWTH_LEAD_MACHINE_FETCH_ENABLED":"false"},"CONFIGURATION_REQUIRED"),
    ({"NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED":"false"},"DISABLED"),
    ({"NOVA_COMMERCIAL_LEAD_READ_SECRET":""},"CONFIGURATION_REQUIRED"),
    ({"NOVA_COMMERCE_GROWTH_OWNER_USER_ID":""},"CONFIGURATION_REQUIRED"),
    ({"NOVA_COMMERCE_GROWTH_LEDGER":"/missing/ledger.db"},"CONFIGURATION_REQUIRED")
])
def test_worker_gates(configured,patch,status):
    env,ledger=configured
    assert run_once(dict(env,**patch),now=NOW,lead_fetcher=no_fetch)["status"]==status
    assert ledger.recent(scope=owner_scope("org","owner"))==[]

def test_manual_machine_mutually_exclusive(configured):
    env,_=configured
    assert run_once(env,now=NOW,lead_fetcher=no_fetch,supplied_lead_summary=snapshot())["status"]=="CONFIGURATION_REQUIRED"

def test_fetch_failure_not_success_or_duplicate(configured):
    env,ledger=configured
    def fail(key):raise OSError("private "+key)
    result=run_once(env,now=NOW,lead_fetcher=fail)
    assert result["status"]=="FAILED"
    assert result["counts"]["errors"]==1
    assert SECRET not in str(result)
    assert run_once(env,now=NOW,lead_fetcher=no_fetch)["status"]=="FAILED"

def scheduled():
    return dict(BASE,NOVA_COMMERCE_GROWTH_STORAGE="postgres",
        NOVA_COMMERCE_GROWTH_SCHEDULER_ENABLED="true")

def test_scheduler_dispatches_leads():
    calls=[]
    def runner(env,*,now):
        calls.append((env["NOVA_COMMERCE_GROWTH_JOB"],now))
        return {"status":"SUCCEEDED","secret":SECRET}
    result=run_tick(scheduled(),now=NOW,runner=runner,preflight=lambda *a,**k:{"status":"PASS"})
    assert result["status"]=="SUCCEEDED"
    assert calls==[("lead_summary_review",NOW)]
    assert SECRET not in str(result)
    assert result["scheduler_activation_verified"] is False

@pytest.mark.parametrize("flag",["NOVA_COMMERCE_GROWTH_LEAD_MACHINE_FETCH_ENABLED","NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED"])
def test_scheduler_requires_machine_gates(flag):
    result=run_tick(dict(scheduled(),**{flag:"false"}),now=NOW,runner=no_fetch,preflight=lambda *a,**k:{"status":"PASS"})
    assert result["status"]=="INCOMPLETE"
    assert result["jobs"]==[{"job":"lead_summary_review","status":"CONFIGURATION_REQUIRED"}]

def test_scheduler_database_preflight():
    result=run_tick(scheduled(),now=NOW,runner=no_fetch,preflight=lambda *a,**k:{"status":"BLOCKED"})
    assert result["status"]=="CONFIGURATION_REQUIRED"
    assert result["jobs"]==[]

STAGING_SECRET="c"*64
def staging_env(env):
    return dict(env,NOVA_COMMERCE_GROWTH_LEAD_DATA_MODE="staging",
        NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED="false",
        NOVA_COMMERCE_GROWTH_LEAD_STAGING_READ_ENABLED="true",
        NOVA_COMMERCIAL_STAGING_READ_SECRET=STAGING_SECRET)

def test_staging_worker_two_periods(configured):
    env,ledger=configured
    calls=[]
    def fetch(key):
        assert key==STAGING_SECRET
        calls.append(key)
        return dict(snapshot(),mode="staging_machine_aggregate")
    env=staging_env(env)
    first=run_once(env,now=NOW,lead_fetcher=fetch)
    assert first["status"]=="SUCCEEDED"
    assert first["staging_data"] is True
    assert first["source_authentication_performed"] is False
    assert first["counts"]==dict(observed=3,qualified=0,held=3,errors=0)
    assert run_once(env,now=NOW,lead_fetcher=fetch)["status"]=="DUPLICATE_SUPPRESSED"
    assert run_once(env,now=NOW+timedelta(hours=2),lead_fetcher=fetch)["status"]=="SUCCEEDED"
    assert len(calls)==2
    assert STAGING_SECRET not in str(ledger.recent(scope=owner_scope("org","owner")))

@pytest.mark.parametrize("patch,status",[
    ({"NOVA_COMMERCIAL_STAGING_READ_SECRET":SECRET},"CONFIGURATION_REQUIRED"),
    ({"NOVA_COMMERCIAL_STAGING_READ_SECRET":""},"CONFIGURATION_REQUIRED"),
    ({"NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED":"true"},"CONFIGURATION_REQUIRED"),
    ({"NOVA_COMMERCE_GROWTH_LEAD_STAGING_READ_ENABLED":"false"},"DISABLED"),
    ({"NOVA_COMMERCE_GROWTH_LEAD_DATA_MODE":"unknown"},"CONFIGURATION_REQUIRED"),
])
def test_staging_worker_denies_invalid_config(configured,patch,status):
    env,ledger=configured
    assert run_once(dict(staging_env(env),**patch),now=NOW,lead_fetcher=no_fetch)["status"]==status
    assert ledger.recent(scope=owner_scope("org","owner"))==[]

def test_staging_worker_rejects_live_envelope(configured):
    env,_=configured
    result=run_once(staging_env(env),now=NOW,lead_fetcher=lambda key:snapshot())
    assert result["status"]=="FAILED"
    assert result["counts"]["errors"]==1

def test_staging_scheduler_dispatch():
    calls=[]
    def runner(env,*,now):
        calls.append(env["NOVA_COMMERCE_GROWTH_LEAD_DATA_MODE"])
        return {"status":"SUCCEEDED"}
    result=run_tick(staging_env(scheduled()),now=NOW,runner=runner,preflight=lambda *a,**k:{"status":"PASS"})
    assert result["status"]=="SUCCEEDED"
    assert calls==["staging"]

@pytest.mark.parametrize("patch",[
    {"NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED":"true"},
    {"NOVA_COMMERCE_GROWTH_LEAD_STAGING_READ_ENABLED":"false"},
    {"NOVA_COMMERCE_GROWTH_LEAD_DATA_MODE":"unknown"},
])
def test_staging_scheduler_denies_conflicting_gates(patch):
    result=run_tick(dict(staging_env(scheduled()),**patch),now=NOW,runner=no_fetch,preflight=lambda *a,**k:{"status":"PASS"})
    assert result["jobs"]==[{"job":"lead_summary_review","status":"CONFIGURATION_REQUIRED"}]


@pytest.mark.parametrize("patch",[
    {"NOVA_COMMERCE_GROWTH_LEAD_STAGING_READ_ENABLED":"true"},
    {"NOVA_COMMERCIAL_STAGING_READ_SECRET":SECRET},
])
def test_live_worker_rejects_staging_settings(configured,patch):
    env,ledger=configured
    assert run_once(dict(env,**patch),now=NOW,lead_fetcher=no_fetch)["status"]=="CONFIGURATION_REQUIRED"
    assert ledger.recent(scope=owner_scope("org","owner"))==[]
