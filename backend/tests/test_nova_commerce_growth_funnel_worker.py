from datetime import datetime,timezone
import pytest
from app.core.nova.commerce_growth_worker import run_once
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_readonly import owner_scope,ReadOnlyLedger
from app.core.nova.commerce_growth_central import central_growth_summary
from app.core.nova.commerce_growth_funnel import FunnelEvent
NOW=datetime(2026,12,4,18,tzinfo=timezone.utc)
@pytest.fixture
def settings(tmp_path):
    path=tmp_path/"ledger.db"
    ExecutionLedger(path)
    return {"APP_ENV":"staging","AMICOR_ENVIRONMENT":"staging","NOVA_COMMERCE_GROWTH_WORKER_ENABLED":"true","NOVA_COMMERCE_GROWTH_JOB":"funnel_review","NOVA_COMMERCE_GROWTH_FUNNEL_REVIEW_ENABLED":"true","NOVA_COMMERCE_GROWTH_OWNER_ORG":"org","NOVA_COMMERCE_GROWTH_OWNER_USER_ID":"owner","NOVA_COMMERCE_GROWTH_LEDGER":str(path)}
def rows():
    return [FunnelEvent("e1","s1","visit",NOW,"organic",True),FunnelEvent("e2","s1","product_view",NOW,"organic",True,"starter"),FunnelEvent("e3","s1","inquiry",NOW,"organic",True,"starter")]
def test_worker_and_central(settings):
    result=run_once(settings,now=NOW,supplied_funnel=rows())
    assert result["status"]=="SUCCEEDED"
    assert result["counts"]=={"observed":1,"qualified":0,"held":1,"errors":0}
    assert not result["revenue_verified"]
    assert run_once(settings,now=NOW,supplied_funnel=rows())["status"]=="DUPLICATE_SUPPRESSED"
    ledger=ReadOnlyLedger(settings["NOVA_COMMERCE_GROWTH_LEDGER"])
    summary=central_growth_summary(ledger,authorized_scope=owner_scope("org","owner"),now=NOW)
    assert summary["latest_job_records"][0]["job"]=="funnel_review"
    assert central_growth_summary(ledger,authorized_scope=owner_scope("other","owner"),now=NOW)["recent_record_count"]==0
@pytest.mark.parametrize("key",["APP_ENV","AMICOR_ENVIRONMENT","NOVA_COMMERCE_GROWTH_WORKER_ENABLED","NOVA_COMMERCE_GROWTH_FUNNEL_REVIEW_ENABLED"])
def test_disabled(settings,key):
    settings[key]="false"
    assert run_once(settings,now=NOW,supplied_funnel=rows())["status"]=="DISABLED"
def test_missing(settings):
    assert run_once(settings,now=NOW)["status"]=="CONFIGURATION_REQUIRED"
def test_invalid(settings):
    assert run_once(settings,now=NOW,supplied_funnel=[{}])["status"]=="FAILED"
    assert run_once(settings,now=NOW,supplied_funnel=rows())["status"]=="FAILED"
def test_no_consent(settings):
    result=run_once(settings,now=NOW,supplied_funnel=[FunnelEvent("e","s","visit",NOW,"direct",False)])
    assert result["counts"]["observed"]==0
