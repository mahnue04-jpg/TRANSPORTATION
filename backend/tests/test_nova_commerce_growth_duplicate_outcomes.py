from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_dispatch import dispatch,two_hour_period
from app.core.nova.commerce_growth_ledger import ExecutionLedger

NOW=datetime(2026,12,4,6,tzinfo=timezone.utc)

@pytest.mark.parametrize("prior,expected",[("SUCCEEDED","DUPLICATE_SUPPRESSED"),("FAILED","FAILED"),("RUNNING","FAILED")])
def test_duplicate_outcome(tmp_path,prior,expected):
    ledger=ExecutionLedger(tmp_path/"runs.sqlite")
    run=ledger.claim(scope="owner",job="website_audit",period=two_hour_period(NOW))
    if prior!="RUNNING":
        ledger.finish(scope="owner",run_id=run,succeeded=prior=="SUCCEEDED",counts={"errors":int(prior=="FAILED")})
    result=dispatch(ledger,scope="owner",job="website_audit",now=NOW,handler=lambda:pytest.fail("Duplicate executed"))
    assert result["status"]==expected
    assert ledger.recent(scope="owner")[0]["status"]==prior

def test_missing_duplicate_evidence():
    class Ledger:
        def claim(self,**kwargs):return None
        def recent(self,**kwargs):return []
    result=dispatch(Ledger(),scope="owner",job="website_audit",now=NOW,handler=lambda:pytest.fail("Duplicate executed"))
    assert result["status"]=="FAILED"
