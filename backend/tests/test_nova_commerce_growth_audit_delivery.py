from datetime import datetime, timedelta, timezone
import pytest
from app.core.nova.commerce_growth_audit_consent import GrowthAuditConsentSubmission
from app.core.nova.commerce_growth_audit_delivery import (
    GrowthAuditDeliveryContext,
    approve_owner_delivery,
    finalize_customer_delivery,
    mock_test_checkout_session,
    prepare_supervised_audit_package,
    record_consent_for_request,
    record_test_payment_for_request,
    simulate_gated_checkout,
    validate_test_payment_metadata,
)
from app.core.nova.commerce_growth_audit_intake import (
    GrowthAuditCustomerRequest,
    GrowthAuditIntakeStore,
)
from app.core.nova.commerce_growth_audit_consent import GrowthAuditConsentStore
from app.core.nova.commerce_growth_audit_review_state import GrowthAuditReviewStateStore
from app.core.nova.commerce_growth_audit_intake_job import run_growth_audit_intake_job
from app.core.nova.commerce_growth_central import central_growth_summary
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_service_offers import OfferCostInputs

NOW = datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc)
SITE = "https://example.org/"
HTML = (
    '<html><head><title>Example</title><meta name="description" content="Services">'
    '<meta name="viewport" content="width=device-width"></head>'
    '<body><h1>Home</h1><img alt="logo" src="x"></body></html>'
)
REQUEST = GrowthAuditCustomerRequest(
    request_id="req00001a",
    customer_ref="cust-ref-1",
    site_url=SITE,
    page_paths=("/",),
    question_texts=(
        "How do I request a quote?",
        "What services are available?",
        "How long does delivery take?",
    ),
    competitor_urls=(),
    offer_id="growth_website_audit_49",
)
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
def stores(tmp_path):
    intake = GrowthAuditIntakeStore(tmp_path / "intake.sqlite3")
    consent = GrowthAuditConsentStore(tmp_path / "consent.sqlite3")
    review = GrowthAuditReviewStateStore(tmp_path / "review.sqlite3")
    return GrowthAuditDeliveryContext(
        intake_store=intake, consent_store=consent, review_store=review
    )


@pytest.fixture
def ledger(tmp_path):
    return ExecutionLedger(tmp_path / "ledger.sqlite3")


def test_test_payment_rejects_live_metadata():
    session = mock_test_checkout_session(
        offer_id="growth_website_audit_49",
        request_id="req00001a",
        scope="scope-a",
    )
    assert session["livemode"] is False
    assert session["amount_total"] == 4900
    assert session["simulation_only"] is True
    validate_test_payment_metadata(
        metadata=session["metadata"],
        offer_id="growth_website_audit_49",
        request_id="req00001a",
    )
    with pytest.raises(ValueError):
        validate_test_payment_metadata(
            metadata={**session["metadata"], "stripe_mode": "LIVE"},
            offer_id="growth_website_audit_49",
            request_id="req00001a",
        )
    monthly = simulate_gated_checkout(
        offer_id="growth_monthly_marketing_99",
        request_id="req00001a",
        scope="scope-a",
        owner_authenticated=True,
    )
    assert monthly["session"]["amount_total"] == 9900
    assert monthly["customer_charged"] is False


def test_end_to_end_supervised_delivery(ledger, stores):
    scope = "scope-a"
    run_growth_audit_intake_job(
        ledger,
        scope=scope,
        now=NOW,
        intake_store=stores.intake_store,
        request=REQUEST,
        owner_authenticated=True,
        enabled=True,
    )
    consent = GrowthAuditConsentSubmission(
        request_id="req00001a",
        site_url=SITE,
        consent_version="growth_audit_v1",
        explicit_acknowledgment=True,
        allowlisted_host="example.org",
    )
    record_consent_for_request(
        stores,
        authorized_scope=scope,
        owner_authenticated=True,
        submission=consent,
        now=NOW,
    )
    session = mock_test_checkout_session(
        offer_id="growth_website_audit_49",
        request_id="req00001a",
        scope=scope,
    )
    record_test_payment_for_request(
        stores,
        authorized_scope=scope,
        owner_authenticated=True,
        request_id="req00001a",
        payment_metadata=session["metadata"],
        now=NOW,
    )
    prepared = prepare_supervised_audit_package(
        stores,
        authorized_scope=scope,
        owner_authenticated=True,
        request_id="req00001a",
        now=NOW,
        offer_costs=COSTS,
        retrieval_enabled=True,
        fetcher=lambda _: (200, HTML),
    )
    assert prepared["retrieval"]["status"] == "RETRIEVED"
    approve_owner_delivery(
        stores,
        authorized_scope=scope,
        owner_authenticated=True,
        request_id="req00001a",
        now=NOW + timedelta(seconds=1),
    )
    report = finalize_customer_delivery(
        stores,
        authorized_scope=scope,
        owner_authenticated=True,
        request_id="req00001a",
        package=prepared["package"],
        now=NOW + timedelta(seconds=2),
    )
    assert report["status"] == "CUSTOMER_EXPORT_READY"
    assert "<html>" not in report["json_report"].casefold()
    summary = central_growth_summary(ledger, authorized_scope=scope, now=NOW)
    assert summary["growth_audit_intake_status"] == "RECORDED_UNVERIFIED"
    assert summary["production_ready"] is False