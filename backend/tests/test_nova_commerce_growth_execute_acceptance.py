"""Executed (not prepare-only) hosted customer acceptance for $49/$99 TEST offers."""
from datetime import datetime, timezone

import pytest

from app.core.nova.commerce_growth_audit_consent import (
    GrowthAuditConsentStore,
    GrowthAuditConsentSubmission,
)
from app.core.nova.commerce_growth_audit_delivery import GrowthAuditDeliveryContext
from app.core.nova.commerce_growth_audit_intake import (
    GrowthAuditCustomerRequest,
    GrowthAuditIntakeStore,
)
from app.core.nova.commerce_growth_audit_review_state import GrowthAuditReviewStateStore
from app.core.nova.commerce_growth_execute_acceptance import execute_hosted_customer_acceptance
from app.core.nova.commerce_growth_private_delivery import GrowthAuditPrivateDeliveryStore
from app.core.nova.commerce_growth_service_offers import OfferCostInputs
from app.core.nova.commerce_growth_test_workflows import SupervisedOfferTestInputs

NOW = datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc)
SITE = "https://example.org/"
HTML = (
    '<html><head><title>Example</title><meta name="description" content="Services">'
    '<meta name="viewport" content="width=device-width"></head>'
    '<body><h1>Home</h1><img alt="logo" src="x"></body></html>'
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
    return GrowthAuditDeliveryContext(
        intake_store=GrowthAuditIntakeStore(tmp_path / "intake.sqlite3"),
        consent_store=GrowthAuditConsentStore(tmp_path / "consent.sqlite3"),
        review_store=GrowthAuditReviewStateStore(tmp_path / "review.sqlite3"),
    )


@pytest.fixture
def private_store(tmp_path):
    return GrowthAuditPrivateDeliveryStore(tmp_path / "private.sqlite3")


def _consent(request_id):
    return GrowthAuditConsentSubmission(
        request_id=request_id,
        site_url=SITE,
        consent_version="growth_audit_v1",
        explicit_acknowledgment=True,
        allowlisted_host="example.org",
    )


@pytest.mark.parametrize(
    "offer_id,request_id",
    [
        ("growth_website_audit_49", "exec049aa"),
        ("growth_monthly_marketing_99", "exec099aa"),
    ],
)
def test_execute_hosted_customer_acceptance(stores, private_store, offer_id, request_id):
    request = GrowthAuditCustomerRequest(
        request_id=request_id,
        customer_ref=f"cust-exec-{offer_id}",
        site_url=SITE,
        page_paths=("/",),
        question_texts=(
            "How do I request a quote?",
            "What services are available?",
            "How long does delivery take?",
        ),
        competitor_urls=(),
        offer_id=offer_id,
    )
    result = execute_hosted_customer_acceptance(
        stores,
        authorized_scope="scope-exec",
        owner_authenticated=True,
        now=NOW,
        inputs=SupervisedOfferTestInputs(
            request=request,
            consent=_consent(request_id),
            offer_costs=COSTS,
            retrieval_enabled=True,
            fetcher=lambda _: (200, HTML),
        ),
        private_delivery_store=private_store,
        staging_host="growth-pilot.local",
    )
    assert result["package_type"] == "hosted_customer_acceptance_executed"
    assert result["acceptance_status"] == "EXECUTED_TEST_SUPERVISED"
    assert result["preparation_was"] == "PREPARED_NOT_EXECUTED"
    assert result["workflow_status"] == "TEST_WORKFLOW_COMPLETE"
    assert result["score"]["status"] == "ACCEPTANCE_READY_FOR_OWNER_SIGNOFF"
    assert result["score"]["missing_required_steps"] == []
    assert result["customer_charged"] is False
    assert result["stripe_mode"] == "TEST"
    assert result["billing_authorized"] is False
    assert result["stripe_live_authorized"] is False
    assert result["nci_summary"]["mode"] == "EXECUTED_TEST"
    assert "production_deploy" in result["forbidden_actions_honored"]
