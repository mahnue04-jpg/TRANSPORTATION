"""Safety gates for Growth Intelligence: tenancy, consent, evidence, checkout, output."""
from datetime import datetime, timedelta, timezone
from dataclasses import replace
import json
import pytest

from app.core.nova.commerce_growth_audit_consent import (
    GrowthAuditConsentStore,
    GrowthAuditConsentSubmission,
    consent_gate_for_processing,
)
from app.core.nova.commerce_growth_audit_delivery import (
    GrowthAuditDeliveryContext,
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
from app.core.nova.commerce_growth_audit_pilot import AuditPage, CustomerQuestion, prepare_growth_audit
from app.core.nova.commerce_growth_audit_report import build_growth_audit_package
from app.core.nova.commerce_growth_audit_review_state import GrowthAuditReviewStateStore
from app.core.nova.commerce_growth_service_offers import OfferCostInputs

NOW = datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc)
SITE = "https://example.org/"
HTML = (
    '<html><head><title>Example</title><meta name="description" content="Services">'
    '<meta name="viewport" content="width=device-width"></head>'
    '<body><h1>Home</h1><img alt="logo" src="x"></body></html>'
)
QUESTIONS = (
    "How do I request a quote?",
    "What services are available?",
    "How long does delivery take?",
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


def _request(request_id="req00001a", offer_id="growth_website_audit_49"):
    return GrowthAuditCustomerRequest(
        request_id=request_id,
        customer_ref="cust-ref-1",
        site_url=SITE,
        page_paths=("/",),
        question_texts=QUESTIONS,
        competitor_urls=(),
        offer_id=offer_id,
    )


@pytest.fixture
def stores(tmp_path):
    return GrowthAuditDeliveryContext(
        intake_store=GrowthAuditIntakeStore(tmp_path / "intake.sqlite3"),
        consent_store=GrowthAuditConsentStore(tmp_path / "consent.sqlite3"),
        review_store=GrowthAuditReviewStateStore(tmp_path / "review.sqlite3"),
    )


def test_cross_tenant_intake_access_denied(stores):
    stores.intake_store.record_intake(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request=_request(),
        now=NOW,
    )
    with pytest.raises(ValueError, match="Unknown intake"):
        stores.intake_store.get_request(authorized_scope="scope-b", request_id="req00001a")


def test_cross_tenant_consent_gate_denied(stores):
    stores.intake_store.record_intake(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request=_request(),
        now=NOW,
    )
    record_consent_for_request(
        stores,
        authorized_scope="scope-a",
        owner_authenticated=True,
        submission=GrowthAuditConsentSubmission(
            request_id="req00001a",
            site_url=SITE,
            consent_version="growth_audit_v1",
            explicit_acknowledgment=True,
            allowlisted_host="example.org",
        ),
        now=NOW,
    )
    with pytest.raises(ValueError, match="Consent not recorded"):
        consent_gate_for_processing(
            consent_store=stores.consent_store,
            authorized_scope="scope-b",
            request_id="req00001a",
            site_url=SITE,
            now=NOW,
        )


def test_cross_tenant_review_state_denied(stores):
    stores.review_store.record_package_for_review(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request_id="req00001a",
        offer_id="growth_website_audit_49",
        package_summary={"status": "OWNER_REVIEW", "fix_count": 1, "brief_count": 3},
        calendar=[{"day": 1, "task": "Review baseline audit and prioritize fixes"}],
        now=NOW,
    )
    with pytest.raises(ValueError, match="Unknown review package"):
        stores.review_store.get_package_summary(
            authorized_scope="scope-b", request_id="req00001a"
        )
    assert stores.review_store.list_tasks(authorized_scope="scope-b", request_id="req00001a") == []


def test_missing_consent_blocks_package_and_pilot(stores):
    stores.intake_store.record_intake(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request=_request(),
        now=NOW,
    )
    page = AuditPage(SITE, 200, HTML, NOW)
    with pytest.raises(ValueError, match="consent"):
        prepare_growth_audit(
            site_url=SITE.rstrip("/"),
            pages=[page],
            questions=[CustomerQuestion(q, SITE) for q in QUESTIONS],
            now=NOW,
            consent_recorded=False,
        )
    with pytest.raises(ValueError):
        prepare_supervised_audit_package(
            stores,
            authorized_scope="scope-a",
            owner_authenticated=True,
            request_id="req00001a",
            now=NOW,
            offer_costs=COSTS,
            retrieval_enabled=True,
            fetcher=lambda _: (200, HTML),
        )


def test_duplicate_intake_and_retry_idempotent(stores):
    first = stores.intake_store.record_intake(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request=_request(),
        now=NOW,
    )
    retry = stores.intake_store.record_intake(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request=_request(),
        now=NOW + timedelta(seconds=1),
    )
    assert first["status"] == "INTAKE_RECEIVED"
    assert retry["status"] == "DUPLICATE_SUPPRESSED"


@pytest.mark.parametrize(
    "site_url",
    [
        "https://127.0.0.1/",
        "https://10.0.0.5/",
        "https://169.254.169.254/",
        "https://localhost/",
        "http://example.org/",
        "https://example.org/path",
    ],
)
def test_intake_rejects_malicious_or_invalid_site_urls(stores, site_url):
    bad = GrowthAuditCustomerRequest(
        request_id="req00001b",
        customer_ref="cust-ref-1",
        site_url=site_url,
        page_paths=("/",),
        question_texts=QUESTIONS,
        competitor_urls=(),
        offer_id="growth_website_audit_49",
    )
    with pytest.raises(ValueError):
        stores.intake_store.record_intake(
            authorized_scope="scope-a",
            owner_authenticated=True,
            request=bad,
            now=NOW,
        )


def test_invalid_evidence_rejected_by_pilot():
    page = AuditPage(SITE, 200, HTML, NOW)
    questions = [CustomerQuestion(q, SITE) for q in QUESTIONS]
    with pytest.raises(ValueError, match="Stale|future|evidence"):
        prepare_growth_audit(
            site_url=SITE.rstrip("/"),
            pages=[replace(page, observed_at=NOW - timedelta(days=40))],
            questions=questions,
            now=NOW,
            consent_recorded=True,
        )
    with pytest.raises(ValueError):
        prepare_growth_audit(
            site_url=SITE.rstrip("/"),
            pages=[replace(page, url="https://other.org/")],
            questions=questions,
            now=NOW,
            consent_recorded=True,
        )


def test_output_safety_export_excludes_raw_html():
    page = AuditPage(SITE, 200, HTML, NOW)
    package = build_growth_audit_package(
        site_url=SITE.rstrip("/"),
        pages=[page],
        questions=[CustomerQuestion(q, SITE) for q in QUESTIONS],
        now=NOW,
        consent_recorded=True,
        offer_costs=COSTS,
    )
    assert package["status"] == "OWNER_REVIEW"
    assert len(package["audit"]["article_briefs"]) == 3
    assert package["audit"]["calendar"][-1]["day"] == 30
    blob = package["json_report"].casefold()
    assert "<html" not in blob
    assert "<body" not in blob
    assert "spending_authorized" in blob
    loaded = json.loads(package["json_report"])
    assert loaded["billing_authorized"] is False
    assert loaded["publication_authorized"] is False


def test_checkout_simulation_test_only_for_both_offers(stores):
    for offer_id, amount in (
        ("growth_website_audit_49", 4900),
        ("growth_monthly_marketing_99", 9900),
    ):
        simulated = simulate_gated_checkout(
            offer_id=offer_id,
            request_id="req00001a",
            scope="scope-a",
            owner_authenticated=True,
            stripe_mode="TEST",
        )
        assert simulated["status"] == "CHECKOUT_SIMULATED"
        assert simulated["session"]["livemode"] is False
        assert simulated["session"]["amount_total"] == amount
        assert simulated["session"]["stripe_api_called"] is False
        assert simulated["customer_charged"] is False
        assert simulated["billing_authorized"] is False
    with pytest.raises(ValueError, match="TEST"):
        simulate_gated_checkout(
            offer_id="growth_website_audit_49",
            request_id="req00001a",
            scope="scope-a",
            owner_authenticated=True,
            stripe_mode="LIVE",
        )
    with pytest.raises(ValueError):
        validate_test_payment_metadata(
            metadata={
                **mock_test_checkout_session(
                    offer_id="growth_website_audit_49",
                    request_id="req00001a",
                    scope="scope-a",
                )["metadata"],
                "stripe_live_authorized": "true",
            },
            offer_id="growth_website_audit_49",
            request_id="req00001a",
        )


def test_delivery_persists_durable_review_tasks(stores):
    stores.intake_store.record_intake(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request=_request(),
        now=NOW,
    )
    record_consent_for_request(
        stores,
        authorized_scope="scope-a",
        owner_authenticated=True,
        submission=GrowthAuditConsentSubmission(
            request_id="req00001a",
            site_url=SITE,
            consent_version="growth_audit_v1",
            explicit_acknowledgment=True,
            allowlisted_host="example.org",
        ),
        now=NOW,
    )
    session = mock_test_checkout_session(
        offer_id="growth_website_audit_49",
        request_id="req00001a",
        scope="scope-a",
    )
    record_test_payment_for_request(
        stores,
        authorized_scope="scope-a",
        owner_authenticated=True,
        request_id="req00001a",
        payment_metadata=session["metadata"],
        now=NOW,
    )
    prepared = prepare_supervised_audit_package(
        stores,
        authorized_scope="scope-a",
        owner_authenticated=True,
        request_id="req00001a",
        now=NOW,
        offer_costs=COSTS,
        retrieval_enabled=True,
        fetcher=lambda _: (200, HTML),
    )
    assert prepared["status"] == "PACKAGE_OWNER_REVIEW"
    assert prepared["review_state"]["status"] == "REVIEW_STATE_RECORDED"
    assert prepared["review_state"]["task_count"] >= 7
    tasks = stores.review_store.list_tasks(
        authorized_scope="scope-a", request_id="req00001a"
    )
    assert any(t["task_id"] == "owner-package-review" for t in tasks)
    assert any(t["task_type"] == "CALENDAR_DAY" and t["day"] == 30 for t in tasks)
    summary = stores.review_store.get_package_summary(
        authorized_scope="scope-a", request_id="req00001a"
    )
    assert summary["status"] == "PACKAGE_OWNER_REVIEW"
    assert summary["package_summary"]["brief_count"] == 3
    assert "<html" not in json.dumps(summary).casefold()
