from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_audit_job import run_growth_audit_review
from app.core.nova.commerce_growth_audit_pilot import AuditPage, CustomerQuestion
from app.core.nova.commerce_growth_central import central_growth_summary
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_service_offers import OfferCostInputs

NOW = datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc)
SITE = "https://example.org"
PAGE = AuditPage(
    SITE + "/",
    200,
    '<html><head><title>Example</title><meta name="description" content="Services">'
    '<meta name="viewport" content="width=device-width"></head>'
    '<body><h1>Home</h1><img alt="logo" src="x"></body></html>',
    NOW,
)
QUESTIONS = [
    CustomerQuestion(q, PAGE.url)
    for q in (
        "How do I request a quote?",
        "What services are available?",
        "How long does delivery take?",
    )
]
COSTS = OfferCostInputs(
    currency="usd",
    direct_cost_minor=500,
    labor_cost_minor=1200,
    platform_fee_minor=150,
    refund_reserve_minor=50,
    marketing_cost_minor=0,
    approved_budget_remaining_minor=25_000,
    estimates_complete=True,
)


@pytest.fixture
def ledger(tmp_path):
    return ExecutionLedger(tmp_path / "growth-audit.sqlite3")


def test_disabled_audit_job_does_not_touch_ledger(ledger):
    result = run_growth_audit_review(
        ledger,
        scope="org-a",
        now=NOW,
        site_url=SITE,
        pages=[PAGE],
        questions=QUESTIONS,
        consent_recorded=True,
        enabled=False,
    )
    assert result["status"] == "DISABLED"
    assert ledger.recent(scope="org-a") == []


def test_audit_job_records_owner_review_and_central_snapshot(ledger):
    result = run_growth_audit_review(
        ledger,
        scope="org-a",
        now=NOW,
        site_url=SITE,
        pages=[PAGE],
        questions=QUESTIONS,
        consent_recorded=True,
        offer_costs=COSTS,
        enabled=True,
    )
    assert result["status"] == "SUCCEEDED"
    assert result["counts"] == {"observed": 1, "qualified": 0, "held": 1, "errors": 0}
    assert result["owner_review_package"]["brief_count"] == 3
    assert result["owner_review_package"]["offers_prepared"] is True
    assert result["publication_authorized"] is False
    assert result["billing_authorized"] is False

    summary = central_growth_summary(ledger, authorized_scope="org-a", now=NOW)
    snapshot = summary["commercial_review_snapshots"]["growth_audit_review"]
    assert snapshot["status"] == "RECORDED_UNVERIFIED"
    assert snapshot["counts"] == {"observed": 1, "qualified": 0, "held": 1}
    assert summary["production_ready"] is False
