from datetime import datetime,timezone,timedelta
import pytest
from app.core.nova.commerce_growth_worker import run_once
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_readonly import ReadOnlyLedger,owner_scope
from app.core.nova.commerce_growth_sam_inbox import SamNoticeInbox
from app.core.nova.commerce_growth_sam import discover_sam

NOW=datetime(2026,12,4,6,tzinfo=timezone.utc)
NOTICE={"noticeId":"a"*32,"title":"Database analysis","fullParentPathName":"Example agency","responseDeadLine":"2026-12-20T12:00:00-05:00"}

@pytest.fixture
def config(tmp_path):
    ledger=tmp_path/"runs.sqlite"
    inbox=tmp_path/"inbox.sqlite"
    ExecutionLedger(ledger)
    SamNoticeInbox(inbox)
    return {"APP_ENV":"staging","AMICOR_ENVIRONMENT":"staging",
            "NOVA_COMMERCE_GROWTH_WORKER_ENABLED":"true",
            "NOVA_COMMERCE_GROWTH_JOB":"sam_discovery",
            "NOVA_COMMERCE_GROWTH_SAM_ENABLED":"true",
            "NOVA_COMMERCE_GROWTH_OWNER_ORG":"org",
            "NOVA_COMMERCE_GROWTH_OWNER_USER_ID":"owner",
            "NOVA_COMMERCE_GROWTH_LEDGER":str(ledger),
            "NOVA_COMMERCE_GROWTH_SAM_INBOX":str(inbox),
            "NOVA_COMMERCE_GROWTH_SAM_API_KEY":"synthetic-key"}

def fetch(_):
    return {"opportunitiesData":[NOTICE],"totalRecords":1}

def test_worker_persistent_intake(config):
    calls=[]
    def source(params):
        calls.append(params)
        return fetch(params)
    result=run_once(config,now=NOW,sam_fetcher=source)
    assert result["status"]=="SUCCEEDED"
    assert result["counts"]=={"observed":1,"qualified":0,"held":1,"errors":0}
    assert result["live_discovery_performed"] is False
    assert "synthetic-key" not in str(result)
    assert run_once(config,now=NOW,sam_fetcher=source)["status"]=="DUPLICATE_SUPPRESSED"
    assert len(calls)==3
    scope=owner_scope("org","owner")
    inbox=SamNoticeInbox(config["NOVA_COMMERCE_GROWTH_SAM_INBOX"])
    rows=inbox.recent(scope=scope)
    assert len(rows)==1
    assert rows[0]["capability_score"] is None
    assert rows[0]["status"]=="UNVERIFIED_DISCOVERY"
    assert inbox.recent(scope="other")==[]
    assert run_once(config,now=NOW+timedelta(hours=2),sam_fetcher=source)["status"]=="SUCCEEDED"
    assert len(calls)==6
    assert len(inbox.recent(scope=scope))==1
    assert len(ReadOnlyLedger(config["NOVA_COMMERCE_GROWTH_LEDGER"]).recent(scope=scope))==2

@pytest.mark.parametrize("flag",["APP_ENV","AMICOR_ENVIRONMENT","NOVA_COMMERCE_GROWTH_WORKER_ENABLED","NOVA_COMMERCE_GROWTH_SAM_ENABLED"])
def test_disabled(config,flag):
    config[flag]="false"
    assert run_once(config,now=NOW,sam_fetcher=lambda _:pytest.fail("unexpected request"))["status"]=="DISABLED"

def test_live_default_off(config):
    assert run_once(config,now=NOW)["status"]=="DISABLED"

def test_missing_key(config):
    config.pop("NOVA_COMMERCE_GROWTH_SAM_API_KEY")
    assert run_once(config,now=NOW,sam_fetcher=fetch)["status"]=="CONFIGURATION_REQUIRED"

def test_same_storage(config):
    config["NOVA_COMMERCE_GROWTH_SAM_INBOX"]=config["NOVA_COMMERCE_GROWTH_LEDGER"]
    assert run_once(config,now=NOW,sam_fetcher=fetch)["status"]=="CONFIGURATION_REQUIRED"

def test_failure_recorded(config):
    def failure(_):
        raise RuntimeError("synthetic-key")
    result=run_once(config,now=NOW,sam_fetcher=failure)
    assert result["status"]=="FAILED"
    assert "synthetic-key" not in str(result)
    scope=owner_scope("org","owner")
    assert SamNoticeInbox(config["NOVA_COMMERCE_GROWTH_SAM_INBOX"]).recent(scope=scope)==[]

def test_inbox_batch_atomic(config):
    inbox=SamNoticeInbox(config["NOVA_COMMERCE_GROWTH_SAM_INBOX"])
    discovery=discover_sam(now=NOW,api_key="fixture",enabled=True,fetcher=fetch)
    discovery["notices"].append({"identifier":"invalid"})
    with pytest.raises(ValueError):
        inbox.ingest(scope="org",now=NOW,discovery=discovery)
    assert inbox.recent(scope="org")==[]
