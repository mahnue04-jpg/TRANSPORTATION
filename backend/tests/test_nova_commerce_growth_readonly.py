from datetime import datetime, timezone
import sqlite3
import pytest
from app.core.nova.commerce_growth_readonly import ReadOnlyLedger, owner_scope
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_central import central_growth_summary

def test_owner_scope_is_unambiguous():
    assert owner_scope("a:b","c") != owner_scope("a","b:c")
    with pytest.raises(ValueError):
        owner_scope("", "c")

def test_missing_database_not_created(tmp_path):
    path = tmp_path / "missing.sqlite3"
    with pytest.raises(ValueError):
        ReadOnlyLedger(path)
    assert not path.exists()

def test_relative_path_refused():
    with pytest.raises(ValueError):
        ReadOnlyLedger("relative.sqlite3")

def test_scoped_read_only_summary(tmp_path):
    path = tmp_path / "runs.sqlite3"
    ledger = ExecutionLedger(path)
    scope = owner_scope("org-a", "owner-a")
    run = ledger.claim(scope=scope,job="website_audit",period="2026-12-03T20:00Z")
    ledger.finish(scope=scope,run_id=run,succeeded=True,counts={"observed":2})
    ledger.claim(scope=owner_scope("org-b","owner-b"),job="buyer_review",period="2026-12-03T20:00Z")
    before = path.read_bytes()
    reader = ReadOnlyLedger(path)
    result = central_growth_summary(reader,authorized_scope=scope,now=datetime.now(timezone.utc))
    assert result["recent_record_count"] == 1
    assert result["execution_counts"]["SUCCEEDED"] == 1
    assert result["latest_job_records"][0]["job"] == "website_audit"
    assert result["owner_authentication_performed"] is False
    assert path.read_bytes() == before

def test_invalid_limit(tmp_path):
    reader = ReadOnlyLedger(ExecutionLedger(tmp_path / "runs.sqlite3").path)
    with pytest.raises(ValueError):
        reader.recent(scope="a",limit=0)

def test_storage_without_schema_fails(tmp_path):
    path = tmp_path / "invalid.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE unrelated (id INTEGER)")
    with pytest.raises(sqlite3.Error):
        ReadOnlyLedger(path).recent(scope="a")

@pytest.mark.parametrize("job,counts",[
    ("buyer_review",{"observed":8,"qualified":3,"held":5,"errors":0}),
    ("funnel_review",{"observed":12,"qualified":0,"held":4,"errors":0}),
    ("lead_summary_review",{"observed":5,"qualified":0,"held":5,"errors":0}),
    ("search_review",{"observed":10,"qualified":0,"held":2,"errors":0}),
])
def test_scoped_commercial_snapshot(tmp_path,job,counts):
    path=tmp_path/"runs.sqlite3"
    ledger=ExecutionLedger(path)
    scope=owner_scope("a","owner")
    run=ledger.claim(scope=scope,job=job,period="first")
    ledger.finish(scope=scope,run_id=run,succeeded=True,counts=counts)
    other=owner_scope("b","other")
    run=ledger.claim(scope=other,job=job,period="first")
    ledger.finish(scope=other,run_id=run,succeeded=True,counts={"observed":999,"qualified":0,"held":0,"errors":0})
    before=path.read_bytes()
    report=central_growth_summary(ReadOnlyLedger(path),authorized_scope=scope,now=datetime.now(timezone.utc))
    snapshot=report["commercial_review_snapshots"][job]
    assert snapshot["status"]=="RECORDED_UNVERIFIED"
    assert snapshot["counts"]=={k:counts[k] for k in ("observed","qualified","held")}
    assert report["commercial_results_independently_verified"] is False
    assert report["payment_verification_performed"] is False
    assert path.read_bytes()==before

def test_latest_failed_review_does_not_reuse_old_counts(tmp_path):
    path=tmp_path/"runs.sqlite3"
    ledger=ExecutionLedger(path)
    run=ledger.claim(scope="a",job="buyer_review",period="first")
    ledger.finish(scope="a",run_id=run,succeeded=True,counts={"observed":5,"qualified":2,"held":3,"errors":0})
    run=ledger.claim(scope="a",job="buyer_review",period="second")
    ledger.finish(scope="a",run_id=run,succeeded=False,counts={"errors":1})
    with sqlite3.connect(path) as db:
        db.execute("UPDATE runs SET started_at=? WHERE period=?",("2026-12-05T10:00:00+00:00","second"))
        db.execute("UPDATE runs SET started_at=? WHERE period=?",("2026-12-04T10:00:00+00:00","first"))
    report=central_growth_summary(ReadOnlyLedger(path),authorized_scope="a",now=datetime.now(timezone.utc))
    assert report["commercial_review_snapshots"]["buyer_review"]["status"]=="UNAVAILABLE"
    assert report["commercial_review_snapshots"]["buyer_review"]["counts"] is None

@pytest.mark.parametrize("raw",["not JSON","{}","{\"observed\":1,\"qualified\":2,\"held\":0,\"errors\":0}"," "*2049])
def test_invalid_snapshot_not_reported_as_zero(tmp_path,raw):
    path=tmp_path/"runs.sqlite3"
    ledger=ExecutionLedger(path)
    run=ledger.claim(scope="a",job="buyer_review",period="first")
    ledger.finish(scope="a",run_id=run,succeeded=True,counts={"observed":1})
    with sqlite3.connect(path) as db:
        db.execute("UPDATE runs SET summary=? WHERE run_id=?",(raw,run))
    report=central_growth_summary(ReadOnlyLedger(path),authorized_scope="a",now=datetime.now(timezone.utc))
    assert report["commercial_review_snapshots"]["buyer_review"]["counts"] is None
