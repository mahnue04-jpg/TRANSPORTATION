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


def buyer_config(config):
    return {**config,"NOVA_COMMERCE_GROWTH_JOB":"buyer_review",
            "NOVA_COMMERCE_GROWTH_BUYER_REVIEW_ENABLED":"true"}

def test_buyer_worker_missing_input(config):
    assert run_once(buyer_config(config),now=NOW)["status"]=="CONFIGURATION_REQUIRED"
    assert ReadOnlyLedger(config["NOVA_COMMERCE_GROWTH_LEDGER"]).recent(scope=owner_scope("example-org","example-owner"))==[]

def test_buyer_worker_disabled(config):
    env=buyer_config(config)
    env["NOVA_COMMERCE_GROWTH_BUYER_REVIEW_ENABLED"]="false"
    assert run_once(env,now=NOW,supplied_reviews=[])["status"]=="DISABLED"

def test_both_jobs_record_independently(config):
    from app.core.nova.commerce_growth_foundation import Prospect
    from app.core.nova.commerce_growth_intent import BuyerSignal
    from app.core.nova.commerce_growth_economics import OpportunityEconomics
    from app.core.nova.commerce_growth_decisions import OpportunityReview
    p=Prospect("Fixture buyer","https://example.com/rfp",NOW,"Published request",9,9,9)
    s=BuyerSignal(p,"fixture-1","published_rfp",mandatory_requirements_met=True)
    e=OpportunityEconomics("USD",10000,1000,2000,300,500,200,5000,True)
    result=run_once(buyer_config(config),now=NOW,supplied_reviews=[OpportunityReview(s,e)])
    assert result["status"]=="SUCCEEDED"
    assert result["counts"]["qualified"]==1
    assert result["live_discovery_performed"] is False
    assert run_once(config,now=NOW,fetcher=lambda _:(200,"<title>Fixture</title>"))["status"]=="SUCCEEDED"
    assert run_once(buyer_config(config),now=NOW,supplied_reviews=[])["status"]=="DUPLICATE_SUPPRESSED"
    rows=ReadOnlyLedger(config["NOVA_COMMERCE_GROWTH_LEDGER"]).recent(scope=owner_scope("example-org","example-owner"))
    assert {r["job"] for r in rows}=={"buyer_review","website_audit"}
    assert len(rows)==2

def test_unknown_worker_job(config):
    assert run_once({**config,"NOVA_COMMERCE_GROWTH_JOB":"send_email"},now=NOW)["status"]=="CONFIGURATION_REQUIRED"


@pytest.fixture
def procurement_config(config,tmp_path):
    from app.core.nova.commerce_growth_procurement_queue import ProcurementQueue
    path=tmp_path/"procurement.sqlite3"
    ProcurementQueue(path)
    return {**config,"NOVA_COMMERCE_GROWTH_JOB":"procurement_review",
            "NOVA_COMMERCE_GROWTH_PROCUREMENT_ENABLED":"true",
            "NOVA_COMMERCE_GROWTH_PROCUREMENT_QUEUE":str(path)}

def test_procurement_worker_persists_and_deduplicates(procurement_config):
    from app.core.nova.commerce_growth_procurement import ProcurementRecord
    from app.core.nova.commerce_growth_procurement_queue import ProcurementQueue
    record=ProcurementRecord("Fixture issuer","P-1","Database analysis","https://example.com/rfp",NOW+timedelta(days=3),"unknown","unknown","unknown",9.0,"unknown")
    result=run_once(procurement_config,now=NOW,supplied_procurement=[record])
    assert result["status"]=="SUCCEEDED"
    assert result["counts"]["qualified"]==0
    assert result["counts"]["held"]==1
    assert result["live_discovery_performed"] is False
    assert run_once(procurement_config,now=NOW,supplied_procurement=[record])["status"]=="DUPLICATE_SUPPRESSED"
    scope=owner_scope("example-org","example-owner")
    queue=ProcurementQueue(procurement_config["NOVA_COMMERCE_GROWTH_PROCUREMENT_QUEUE"])
    assert len(queue.pending(scope=scope,now=NOW))==1
    assert queue.pending(scope="other",now=NOW)==[]
    ledger=ReadOnlyLedger(procurement_config["NOVA_COMMERCE_GROWTH_LEDGER"])
    assert ledger.recent(scope=scope)[0]["job"]=="procurement_review"

def test_procurement_missing_input(procurement_config):
    assert run_once(procurement_config,now=NOW)["status"]=="CONFIGURATION_REQUIRED"

def test_procurement_disabled(procurement_config):
    procurement_config["NOVA_COMMERCE_GROWTH_PROCUREMENT_ENABLED"]="false"
    assert run_once(procurement_config,now=NOW,supplied_procurement=[])["status"]=="DISABLED"

def test_procurement_separate_storage(procurement_config):
    procurement_config["NOVA_COMMERCE_GROWTH_PROCUREMENT_QUEUE"]=procurement_config["NOVA_COMMERCE_GROWTH_LEDGER"]
    assert run_once(procurement_config,now=NOW,supplied_procurement=[])["status"]=="CONFIGURATION_REQUIRED"
