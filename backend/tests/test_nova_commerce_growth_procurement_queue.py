from dataclasses import replace
from datetime import datetime, timezone, timedelta
import pytest
from app.core.nova.commerce_growth_procurement import ProcurementRecord
from app.core.nova.commerce_growth_procurement_queue import ProcurementQueue

NOW=datetime(2026,12,4,6,tzinfo=timezone.utc)
BASE=ProcurementRecord("Fixture issuer","RFP-1","Database analysis","https://example.com/rfp",NOW+timedelta(days=5),"verified","verified","verified",9.0,"verified",None)

@pytest.fixture
def queue(tmp_path):
    return ProcurementQueue(tmp_path/"queue.sqlite3")

def test_persistence(queue):
    assert queue.observe(scope="a",record=BASE,now=NOW)["status"]=="NEW"
    reopened=ProcurementQueue(queue.path)
    rows=reopened.pending(scope="a",now=NOW)
    assert len(rows)==1
    assert rows[0]["status"]=="VERIFY_BEFORE_PURSUING"
    assert rows[0]["source_authentication_performed"] is False
    assert rows[0]["submission_authorized"] is False

def test_duplicate(queue):
    queue.observe(scope="a",record=BASE,now=NOW)
    assert queue.observe(scope="a",record=BASE,now=NOW)["status"]=="DUPLICATE_SUPPRESSED"
    assert queue.pending(scope="a",now=NOW)[0]["observation_count"]==1

def test_update_and_stale(queue):
    queue.observe(scope="a",record=BASE,now=NOW)
    later=NOW+timedelta(hours=2)
    assert queue.observe(scope="a",record=replace(BASE,capability_score=9.5),now=later)["status"]=="UPDATED"
    assert queue.observe(scope="a",record=BASE,now=NOW)["status"]=="STALE_OBSERVATION_IGNORED"
    assert queue.pending(scope="a",now=later)[0]["supplied_fit_score"]==9.5

def test_scope_and_expiry(queue):
    queue.observe(scope="a",record=BASE,now=NOW)
    assert queue.pending(scope="b",now=NOW)==[]
    assert queue.pending(scope="a",now=BASE.deadline)==[]
    assert queue.pending(scope="a",now=NOW-timedelta(seconds=1))==[]

@pytest.mark.parametrize("reverse",[False,True])
def test_conflict_preserves_disqualification(queue,reverse):
    blocked=replace(BASE,fee_status="disqualified")
    first,second=(blocked,BASE) if reverse else (BASE,blocked)
    queue.observe(scope="a",record=first,now=NOW)
    result=queue.observe(scope="a",record=second,now=NOW)
    assert result["decision"]["status"]=="SKIP"
    assert "MANDATORY_GATE_FAILED" in result["decision"]["reasons"]
    assert queue.pending(scope="a",now=NOW)==[]

def test_conflict_requires_verification(queue):
    queue.observe(scope="a",record=BASE,now=NOW)
    queue.observe(scope="a",record=replace(BASE,compensation_text="Unverified quote"),now=NOW)
    row=queue.pending(scope="a",now=NOW)[0]
    assert "CONFLICTING_OBSERVATIONS_AT_SAME_TIME" in row["reasons"]

def test_rank_and_limit(queue):
    queue.observe(scope="a",record=BASE,now=NOW)
    queue.observe(scope="a",record=replace(BASE,identifier="RFP-2",capability_score=9.8),now=NOW)
    assert queue.pending(scope="a",now=NOW,limit=1)[0]["identifier"]=="RFP-2"

def test_invalid_scope(queue):
    with pytest.raises(ValueError):
        queue.pending(scope="",now=NOW)
