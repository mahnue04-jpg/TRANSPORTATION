from datetime import datetime, timezone, timedelta
import pytest
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_dispatch import dispatch, two_hour_period, run_website_job
from app.core.nova.commerce_growth_central import central_growth_summary

NOW = datetime(2026,12,3,21,35,tzinfo=timezone.utc)

@pytest.fixture
def ledger(tmp_path):
    return ExecutionLedger(tmp_path / "runs.sqlite3")

def test_period():
    assert two_hour_period(NOW) == "2026-12-03T20:00:00+00:00"
    assert two_hour_period(NOW.astimezone(timezone(timedelta(hours=-6)))) == two_hour_period(NOW)
    with pytest.raises(ValueError):
        two_hour_period(NOW.replace(tzinfo=None))

def test_dispatch_and_duplicate(ledger):
    result = dispatch(ledger,scope="a",job="buyer_review",now=NOW,handler=lambda:{"observed":3})
    assert result["status"] == "SUCCEEDED"
    assert dispatch(ledger,scope="a",job="buyer_review",now=NOW,handler=lambda:pytest.fail("Duplicate ran"))["status"] == "DUPLICATE_SUPPRESSED"

def test_dispatch_failure(ledger):
    def fail():
        raise RuntimeError("fixture error")
    assert dispatch(ledger,scope="a",job="buyer_review",now=NOW,handler=fail)["status"] == "FAILED"
    assert ledger.recent(scope="a")[0]["summary"] == {"errors":1}

def test_unknown_job(ledger):
    with pytest.raises(ValueError):
        dispatch(ledger,scope="a",job="send_email",now=NOW,handler=lambda:{})
    assert ledger.recent(scope="a") == []

def test_growth_audit_review_job_is_registered(ledger):
    result = dispatch(
        ledger,
        scope="a",
        job="growth_audit_review",
        now=NOW,
        handler=lambda: {"observed": 2, "qualified": 0, "held": 2, "errors": 0},
    )
    assert result["status"] == "SUCCEEDED"
    report = central_growth_summary(ledger, authorized_scope="a", now=NOW)
    assert report["commercial_review_snapshots"]["growth_audit_review"]["counts"] == {
        "observed": 2, "qualified": 0, "held": 2,
    }

def test_website_disabled(ledger):
    assert run_website_job(ledger,scope="a",now=NOW,fetcher=lambda _:pytest.fail("Unexpected fetch"))["status"] == "DISABLED"
    assert ledger.recent(scope="a") == []

def test_website_fixture(ledger):
    result = run_website_job(ledger,scope="a",now=NOW,enabled=True,fetcher=lambda _:(200,"<title>Fixture</title>"))
    assert result["status"] == "SUCCEEDED"
    assert result["counts"] == {"observed":2,"errors":0}
    assert result["source_mode"] == "injected_fixture"

def test_website_error(ledger):
    result = run_website_job(ledger,scope="a",now=NOW,enabled=True,fetcher=lambda _:(503,""))
    assert result["status"] == "FAILED"
    assert result["counts"]["errors"] == 2

def test_central_summary(ledger):
    dispatch(ledger,scope="a",job="buyer_review",now=NOW,handler=lambda:{"qualified":2})
    dispatch(ledger,scope="b",job="product_review",now=NOW,handler=lambda:{"errors":1})
    report = central_growth_summary(ledger,authorized_scope="a",now=NOW)
    assert report["execution_counts"] == {"RUNNING":0,"SUCCEEDED":1,"FAILED":0}
    assert report["latest_job_records"][0]["job"] == "buyer_review"
    for key in ("live_activity_verified","payment_verification_performed","scheduler_activation_verified","external_actions_authorized","owner_authentication_performed","production_ready"):
        assert report[key] is False

def test_empty_scope(ledger):
    with pytest.raises(ValueError):
        central_growth_summary(ledger,authorized_scope="",now=NOW)

def test_empty_summary(ledger):
    report = central_growth_summary(ledger,authorized_scope="unknown",now=NOW)
    assert report["recent_record_count"] == 0
    assert report["latest_job_records"] == []
