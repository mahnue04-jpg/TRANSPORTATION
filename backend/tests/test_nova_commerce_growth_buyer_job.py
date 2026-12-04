from datetime import datetime, timezone
from dataclasses import replace
import pytest
from app.core.nova.commerce_growth_foundation import Prospect
from app.core.nova.commerce_growth_intent import BuyerSignal
from app.core.nova.commerce_growth_economics import OpportunityEconomics
from app.core.nova.commerce_growth_decisions import OpportunityReview
from app.core.nova.commerce_growth_buyer_job import run_buyer_review_job
from app.core.nova.commerce_growth_ledger import ExecutionLedger

NOW = datetime(2026,12,4,6,tzinfo=timezone.utc)
P = Prospect("Fixture buyer","https://example.com/rfp",NOW,"Published request",9,9,9)
S = BuyerSignal(P,"RFP-1","published_rfp",mandatory_requirements_met=True)
E = OpportunityEconomics("USD",10000,1000,2000,300,500,200,5000,True)
R = OpportunityReview(S,E)

@pytest.fixture
def ledger(tmp_path):
    return ExecutionLedger(tmp_path/"runs.sqlite3")

def run(ledger, records, enabled=True):
    return run_buyer_review_job(ledger,scope="owner",now=NOW,supplied_reviews=records,enabled=enabled)

def test_disabled_does_not_consume(ledger):
    def records():
        pytest.fail("Disabled job consumed records")
        yield R
    assert run(ledger,records(),False)["status"]=="DISABLED"
    assert ledger.recent(scope="owner")==[]

def test_review_records_and_protects_budget(ledger):
    held=replace(R,signal=replace(S,opportunity_id="RFP-2"),economics=None)
    result=run(ledger,[R,held])
    assert result["status"]=="SUCCEEDED"
    assert result["counts"]=={"observed":2,"qualified":1,"held":1,"errors":0}
    assert len(result["review_report"]["review_queue"])==1
    assert result["live_discovery_performed"] is False
    assert result["spending_authorized"] is False
    assert result["external_actions_authorized"] is False
    assert ledger.recent(scope="owner")[0]["summary"]==result["counts"]

def test_duplicate_does_not_consume(ledger):
    run(ledger,[R])
    def records():
        pytest.fail("Duplicate consumed records")
        yield R
    assert run(ledger,records())["status"]=="DUPLICATE_SUPPRESSED"

def test_oversized_batch_fails(ledger):
    result=run(ledger,[R]*1001)
    assert result["status"]=="FAILED"
    assert result["review_report"] is None
    assert ledger.recent(scope="owner")[0]["summary"]=={"errors":1}

def test_empty_batch_is_not_discovery(ledger):
    result=run(ledger,[])
    assert result["counts"]["observed"]==0
    assert result["live_discovery_performed"] is False
