import pytest
from concurrent.futures import ThreadPoolExecutor
from app.core.nova.commerce_growth_ledger import ExecutionLedger

@pytest.fixture
def ledger(tmp_path):
    return ExecutionLedger(tmp_path / "runs.sqlite3")

def claim(ledger, scope="owner-a", period="2026-12-03T20:00Z"):
    return ledger.claim(scope=scope, job="discovery", period=period)

def test_persistent_completion(ledger):
    run = claim(ledger)
    ledger.finish(scope="owner-a", run_id=run, succeeded=True, counts={"observed":20,"qualified":4})
    reopened = ExecutionLedger(ledger.path)
    row = reopened.recent(scope="owner-a")[0]
    assert row["status"] == "SUCCEEDED"
    assert row["summary"] == {"observed":20,"qualified":4}
    assert row["started_at"] and row["finished_at"]

def test_duplicate_claim(ledger):
    assert claim(ledger)
    assert claim(ledger) is None

def test_concurrent_claim(ledger):
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: claim(ledger), range(8)))
    assert sum(x is not None for x in results) == 1

def test_scope_isolation(ledger):
    run = claim(ledger)
    assert claim(ledger,scope="owner-b")
    assert ledger.recent(scope="owner-c") == []
    with pytest.raises(ValueError):
        ledger.finish(scope="owner-b",run_id=run,succeeded=True,counts={})
    assert ledger.recent(scope="owner-a")[0]["status"] == "RUNNING"

def test_failure(ledger):
    run = claim(ledger)
    ledger.finish(scope="owner-a",run_id=run,succeeded=False,counts={"errors":1})
    assert ledger.recent(scope="owner-a")[0]["status"] == "FAILED"
    with pytest.raises(ValueError):
        ledger.finish(scope="owner-a",run_id=run,succeeded=True,counts={})

@pytest.mark.parametrize("counts",[{"errors":1},{"observed":-1},{"observed":True},{"secret":"token"}])
def test_invalid_summary(ledger,counts):
    run = claim(ledger)
    with pytest.raises(ValueError):
        ledger.finish(scope="owner-a",run_id=run,succeeded=True,counts=counts)

def test_invalid_claim(ledger):
    with pytest.raises(ValueError):
        claim(ledger,scope="")

def test_invalid_limit(ledger):
    with pytest.raises(ValueError):
        ledger.recent(scope="owner-a",limit=0)

def test_no_memory_database():
    with pytest.raises(ValueError):
        ExecutionLedger(":memory:")
