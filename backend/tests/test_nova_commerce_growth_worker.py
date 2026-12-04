from datetime import datetime, timezone, timedelta
import pytest
from app.core.nova.commerce_growth_worker import run_once
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_readonly import ReadOnlyLedger, owner_scope
from app.core.nova.commerce_growth_central import central_growth_summary

NOW = datetime(2026,12,4,5,30,tzinfo=timezone.utc)

@pytest.fixture
def config(tmp_path):
    path = tmp_path / "worker.sqlite3"
    ExecutionLedger(path)
    return {"APP_ENV":"staging","AMICOR_ENVIRONMENT":"staging",
            "NOVA_COMMERCE_GROWTH_WORKER_ENABLED":"true",
            "NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED":"true",
            "NOVA_COMMERCE_GROWTH_OWNER_ORG":"example-org",
            "NOVA_COMMERCE_GROWTH_OWNER_USER_ID":"example-owner",
            "NOVA_COMMERCE_GROWTH_LEDGER":str(path)}

@pytest.mark.parametrize("key",["APP_ENV","AMICOR_ENVIRONMENT","NOVA_COMMERCE_GROWTH_WORKER_ENABLED","NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED"])
def test_worker_disabled(config,key):
    config[key]="false"
    assert run_once(config,now=NOW,fetcher=lambda _:pytest.fail("Unexpected fetch"))["status"]=="DISABLED"

def test_public_fetch_default_off(config):
    assert run_once(config,now=NOW)["status"]=="DISABLED"

def test_missing_storage(config,tmp_path):
    path=tmp_path/"missing.sqlite3"
    config["NOVA_COMMERCE_GROWTH_LEDGER"]=str(path)
    assert run_once(config,now=NOW,fetcher=lambda _:pytest.fail("Unexpected fetch"))["status"]=="CONFIGURATION_REQUIRED"
    assert not path.exists()

def test_worker_records_and_deduplicates(config):
    calls=[]
    def fetch(url):
        calls.append(url)
        return 200,"<title>Fixture</title>"
    result=run_once(config,now=NOW,fetcher=fetch)
    assert result["status"]=="SUCCEEDED"
    assert result["source_mode"]=="injected_fixture"
    assert len(calls)==2
    assert run_once(config,now=NOW,fetcher=fetch)["status"]=="DUPLICATE_SUPPRESSED"
    assert len(calls)==2
    reader=ReadOnlyLedger(config["NOVA_COMMERCE_GROWTH_LEDGER"])
    report=central_growth_summary(reader,authorized_scope=owner_scope("example-org","example-owner"),now=NOW)
    assert report["execution_counts"]["SUCCEEDED"]==1
    assert report["live_activity_verified"] is False
    assert report["scheduler_activation_verified"] is False
    assert run_once(config,now=NOW+timedelta(hours=2),fetcher=fetch)["status"]=="SUCCEEDED"
    assert len(calls)==4

def test_worker_failure_is_recorded(config):
    assert run_once(config,now=NOW,fetcher=lambda _:(503,""))["status"]=="FAILED"
    ledger=ReadOnlyLedger(config["NOVA_COMMERCE_GROWTH_LEDGER"])
    assert ledger.recent(scope=owner_scope("example-org","example-owner"))[0]["status"]=="FAILED"
