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
