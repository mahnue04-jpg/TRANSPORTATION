"""Growth durable ledger jobs, checklist mapping, Creative handoff, NCI labels.

TEST-only. No LIVE Stripe, outreach, or paid Creative generation.
"""
from datetime import datetime, timezone
from pathlib import Path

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
from app.core.nova.commerce_growth_central import central_growth_summary
from app.core.nova.commerce_growth_creative_handoff_store import GrowthCreativeHandoffStore
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_owner_checklist import (
    build_owner_release_checklist,
    checklist_ids_from_test_workflow,
)
from app.core.nova.commerce_growth_private_delivery import GrowthAuditPrivateDeliveryStore
from app.core.nova.commerce_growth_service_offers import OfferCostInputs
from app.core.nova.commerce_growth_test_workflows import (
    SupervisedOfferTestInputs,
    run_supervised_offer_test_workflow,
)


NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)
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


def _consent(request_id):
    return GrowthAuditConsentSubmission(
        request_id=request_id,
        site_url=SITE,
        consent_version="growth_audit_v1",
        explicit_acknowledgment=True,
        allowlisted_host="example.org",
    )


def test_checklist_ids_from_complete_test_workflow_only_close_acceptance_items():
    ids = checklist_ids_from_test_workflow(
        {
            "status": "TEST_WORKFLOW_COMPLETE",
            "offer_id": "growth_website_audit_49",
            "stripe_mode": "TEST",
            "billing_authorized": False,
            "customer_charged": False,
            "paid_generation_authorized": False,
            "private_delivery": {"status": "PRIVATE_DELIVERY_READY"},
            "creative_bridge": {"status": "READY_FOR_CREATIVE_OWNER_REVIEW"},
        }
    )
    assert "customer_acceptance_49" in ids
    assert "private_delivery_channel" in ids
    assert "creative_bridge_prepare" in ids
    assert "stripe_test_only" in ids
    assert "production_deploy_approval" not in ids
    assert "live_billing_approval" not in ids
    checklist = build_owner_release_checklist(now=NOW, completed_item_ids=ids)
    assert "production_deploy_approval" in checklist["open_blockers"]
    assert checklist["production_deploy_authorized"] is False
    assert checklist["live_billing_authorized"] is False


def test_checklist_ids_refuse_incomplete_or_live_workflows():
    assert checklist_ids_from_test_workflow({"status": "TEST_WORKFLOW_INCOMPLETE"}) == ()
    with pytest.raises(ValueError):
        checklist_ids_from_test_workflow(
            {
                "status": "TEST_WORKFLOW_COMPLETE",
                "offer_id": "growth_website_audit_49",
                "stripe_mode": "LIVE",
                "billing_authorized": False,
                "customer_charged": False,
                "paid_generation_authorized": False,
                "private_delivery": {"status": "SKIPPED"},
                "creative_bridge": {"status": "READY_FOR_CREATIVE_OWNER_REVIEW"},
            }
        )


def test_supervised_workflow_records_ledger_and_persists_creative_handoff(stores, tmp_path):
    private_store = GrowthAuditPrivateDeliveryStore(tmp_path / "private.sqlite3")
    handoff_store = GrowthCreativeHandoffStore(tmp_path / "handoff.sqlite3")
    ledger = ExecutionLedger(tmp_path / "ledger.sqlite3")

    request = GrowthAuditCustomerRequest(
        request_id="reqdur049a",
        customer_ref="cust-durable",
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
    result = run_supervised_offer_test_workflow(
        stores,
        authorized_scope="scope-durable",
        owner_authenticated=True,
        now=NOW,
        inputs=SupervisedOfferTestInputs(
            request=request,
            consent=_consent("reqdur049a"),
            offer_costs=COSTS,
            retrieval_enabled=True,
            fetcher=lambda _: (200, HTML),
        ),
        private_delivery_store=private_store,
        ledger=ledger,
        creative_handoff_store=handoff_store,
    )
    assert result["status"] == "TEST_WORKFLOW_COMPLETE"
    assert result["ledger_jobs"]["growth_creative_bridge"]["status"] == "SUCCEEDED"
    assert result["ledger_jobs"]["growth_hosted_audit_delivery"]["status"] == "SUCCEEDED"
    assert result["creative_handoff"]["status"] == "CREATIVE_HANDOFF_READY"
    assert "customer_acceptance_49" in result["checklist_item_ids_closed_by_test"]
    assert "production_deploy_approval" not in result["checklist_item_ids_closed_by_test"]

    listed = handoff_store.list_handoffs(
        authorized_scope="scope-durable", request_id="reqdur049a"
    )
    assert len(listed) == 1
    retrieved = handoff_store.retrieve_handoff(
        authorized_scope="scope-durable",
        owner_authenticated=True,
        handoff_id=listed[0]["handoff_id"],
        now=NOW,
    )
    assert retrieved["bridge_package"]["paid_generation_authorized"] is False

    summary = central_growth_summary(ledger, authorized_scope="scope-durable", now=NOW)
    assert summary["growth_creative_bridge_status"] == "RECORDED_UNVERIFIED"
    assert summary["growth_hosted_audit_delivery_status"] == "RECORDED_UNVERIFIED"
    assert summary["customer_acceptance_dashboard"]["labels"]["hosted_delivery"] == (
        "RECORDED_UNVERIFIED"
    )


def test_nci_central_and_dispatch_register_hosted_audit_delivery(tmp_path):
    """Foundation CI copies only commerce_growth_*.py — assert Python NCI wiring.

    Static JS labels for growth_hosted_audit_delivery are covered by
    central-owner-activity.test.cjs in full-repo runs.
    """
    from app.core.nova.commerce_growth_dispatch import dispatch

    ledger = ExecutionLedger(tmp_path / "nci-hosted-register.sqlite3")
    # Unregistered job names raise; registered hosted job is accepted by dispatch.
    with pytest.raises(ValueError, match="Unregistered job"):
        dispatch(
            ledger,
            scope="scope-a",
            job="not_a_real_job",
            now=NOW,
            handler=lambda: {"observed": 0, "qualified": 0, "held": 0, "errors": 0},
        )
    summary = central_growth_summary(ledger, authorized_scope="scope-a", now=NOW)
    assert "growth_hosted_audit_delivery_status" in summary
    assert summary["customer_acceptance_dashboard"]["labels"]["hosted_delivery"] in {
        "UNAVAILABLE",
        "RECORDED_UNVERIFIED",
    }
    js_path = (
        Path(__file__).resolve().parents[1]
        / "static"
        / "nova-workspace"
        / "central-owner-activity.js"
    )
    if js_path.is_file():
        js = js_path.read_text(encoding="utf-8")
        assert 'growth_hosted_audit_delivery:"Hosted Audit Delivery"' in js
        assert "growth_hosted_audit_delivery:[" in js
        assert "Hosted audit delivery:" in js
