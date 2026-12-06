"""Commercial release modules: acceptance, dashboard, private delivery, evidence, checklist."""
from datetime import datetime, timezone
import json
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
from app.core.nova.commerce_growth_audit_pilot import AuditPage
from app.core.nova.commerce_growth_audit_review_state import GrowthAuditReviewStateStore
from app.core.nova.commerce_growth_central import central_growth_summary
from app.core.nova.commerce_growth_commercial_evidence import (
    build_commercial_release_evidence,
    build_deployment_evidence_package,
    build_rollback_evidence_package,
)
from app.core.nova.commerce_growth_customer_acceptance import (
    prepare_hosted_customer_acceptance,
    score_acceptance_progress,
)
from app.core.nova.commerce_growth_customer_dashboard import build_customer_dashboard_summary
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_owner_checklist import build_owner_release_checklist
from app.core.nova.commerce_growth_private_delivery import GrowthAuditPrivateDeliveryStore
from app.core.nova.commerce_growth_seo_calendar import (
    build_marketing_calendar,
    build_seo_report,
)
from app.core.nova.commerce_growth_service_offers import OfferCostInputs
from app.core.nova.commerce_growth_test_workflows import (
    SupervisedOfferTestInputs,
    build_both_offer_test_fixtures,
    run_supervised_offer_test_workflow,
)

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
SITE = "https://example.org/"
HTML = (
    '<html><head><title>Example</title><meta name="description" content="Services">'
    '<meta name="viewport" content="width=device-width"></head>'
    '<body><h1>Home</h1><img alt="logo" src="x"></body></html>'
)
HEAD = "a" * 40
BASE = "b" * 40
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


def test_seo_report_and_offer_calendars():
    pages = [{"page_url": SITE, "issues": ["MISSING_TITLE", "NOINDEX"]}]
    fixes = [
        {"priority": 1, "issue": "NOINDEX", "page_url": SITE, "recommendation": "x"},
        {"priority": 2, "issue": "MISSING_TITLE", "page_url": SITE, "recommendation": "y"},
    ]
    seo = build_seo_report(site_url=SITE, pages=pages, prioritized_fixes=fixes)
    assert seo["status"] == "OWNER_REVIEW"
    assert seo["ranking_verified"] is False
    assert seo["pages_with_issues"] == 1
    assert seo["top_issues"][0]["issue"] == "NOINDEX"

    audit_cal = build_marketing_calendar(
        offer_id="growth_website_audit_49",
        article_briefs=[{"topic": "How do I request a quote?"}],
    )
    monthly_cal = build_marketing_calendar(
        offer_id="growth_monthly_marketing_99",
        article_briefs=[
            {"topic": "How do I request a quote?"},
            {"topic": "What services are available?"},
            {"topic": "How long does delivery take?"},
        ],
    )
    assert audit_cal["day_count"] >= 10
    assert monthly_cal["day_count"] > audit_cal["day_count"]
    assert monthly_cal["publication_authorized"] is False
    assert monthly_cal["customer_outreach_authorized"] is False
    assert "focus: How do I request a quote?" in audit_cal["days"][3]["task"]


def test_customer_acceptance_prep_and_scoring():
    prep = prepare_hosted_customer_acceptance(
        offer_id="growth_website_audit_49", now=NOW, staging_host="staging.example"
    )
    assert prep["acceptance_status"] == "PREPARED_NOT_EXECUTED"
    assert prep["stripe_mode"] == "TEST"
    assert "production_deploy" in prep["forbidden_actions"]
    incomplete = score_acceptance_progress(preparation=prep, completed_step_ids=["owner_auth"])
    assert incomplete["status"] == "ACCEPTANCE_INCOMPLETE"
    complete_ids = [step["step_id"] for step in prep["steps"] if step["required"]]
    done = score_acceptance_progress(preparation=prep, completed_step_ids=complete_ids)
    assert done["status"] == "ACCEPTANCE_READY_FOR_OWNER_SIGNOFF"
    assert done["production_ready"] is False


def test_owner_checklist_blocks_release_until_complete():
    checklist = build_owner_release_checklist(now=NOW)
    assert checklist["status"] == "OWNER_ACTION_REQUIRED"
    assert "production_deploy_approval" in checklist["open_blockers"]
    assert checklist["production_deploy_authorized"] is False
    filled = build_owner_release_checklist(
        now=NOW,
        completed_item_ids=[item["item_id"] for item in checklist["items"]],
    )
    assert filled["open_blockers"] == []
    assert filled["release_authorized"] is False
    assert filled["status"] == "OWNER_REVIEW"


def test_commercial_evidence_packages_are_machine_readable():
    deployment = build_deployment_evidence_package(
        now=NOW,
        branch="feature/nova-growth-audit-pilot-20261205",
        head_sha=HEAD,
        base_sha=BASE,
        service_id="srv-staging-growth",
    )
    assert deployment["auto_deploy"] is False
    assert deployment["production_deploy_authorized"] is False
    rollback = build_rollback_evidence_package(
        now=NOW, current_sha=HEAD, rollback_sha=BASE
    )
    assert rollback["database_deletion_authorized"] is False
    package = build_commercial_release_evidence(
        now=NOW,
        branch="feature/nova-growth-audit-pilot-20261205",
        head_sha=HEAD,
        base_sha=BASE,
        costs=COSTS,
        service_id="srv-staging-growth",
    )
    assert package["package_type"] == "nova_growth_commercial_release_evidence"
    loaded = json.loads(package["json_report"])
    assert loaded["deployment"]["head_sha"] == HEAD
    assert loaded["profitability"]["actual_revenue_verified"] is False
    assert "production_deploy_approval" in loaded["open_blockers"]
    with pytest.raises(ValueError):
        build_deployment_evidence_package(
            now=NOW,
            branch="feature/x",
            head_sha=HEAD,
            base_sha=BASE,
            environment="production",
        )
    with pytest.raises(ValueError):
        build_deployment_evidence_package(
            now=NOW,
            branch="feature/x",
            head_sha=HEAD,
            base_sha=BASE,
            auto_deploy=True,
        )


def test_private_delivery_has_no_email_blast(private_store):
    report = {
        "status": "CUSTOMER_EXPORT_READY",
        "site_url": SITE,
        "prioritized_fixes": [],
        "article_briefs": [],
        "calendar": [],
        "email_blast_authorized": False,
        "customer_outreach_authorized": False,
    }
    grant = private_store.create_delivery_grant(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request_id="req00001a",
        offer_id="growth_website_audit_49",
        customer_report=report,
        now=NOW,
    )
    assert grant["email_sent"] is False
    assert grant["email_blast_authorized"] is False
    retrieved = private_store.retrieve_delivery(
        authorized_scope="scope-a",
        owner_authenticated=True,
        delivery_token=grant["delivery_token"],
        now=NOW,
    )
    assert retrieved["status"] == "PRIVATE_DELIVERY_RETRIEVED"
    assert retrieved["customer_report"]["status"] == "CUSTOMER_EXPORT_READY"
    listed = private_store.list_grants(authorized_scope="scope-a", request_id="req00001a")
    assert listed[0]["delivery_token_revealed"] is False
    with pytest.raises(ValueError):
        private_store.create_delivery_grant(
            authorized_scope="scope-a",
            owner_authenticated=True,
            request_id="req00001b",
            offer_id="growth_website_audit_49",
            customer_report={**report, "email_blast_authorized": True},
            now=NOW,
        )


@pytest.mark.parametrize(
    "offer_id,request_id",
    [
        ("growth_website_audit_49", "req00049a"),
        ("growth_monthly_marketing_99", "req00099a"),
    ],
)
def test_supervised_offer_test_workflows(stores, private_store, offer_id, request_id):
    request = GrowthAuditCustomerRequest(
        request_id=request_id,
        customer_ref=f"cust-{offer_id}",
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
    result = run_supervised_offer_test_workflow(
        stores,
        authorized_scope="scope-a",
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
    )
    assert result["status"] == "TEST_WORKFLOW_COMPLETE"
    assert result["offer_id"] == offer_id
    assert result["stripe_mode"] == "TEST"
    assert result["customer_charged"] is False
    assert result["billing_authorized"] is False
    assert result["email_blast_authorized"] is False
    assert result["package"]["seo_pages_reviewed"] == 1
    assert result["package"]["calendar_days"] >= 10
    if offer_id == "growth_monthly_marketing_99":
        assert result["package"]["calendar_days"] >= 18
        assert result["profitability_evidence"] is not None
    assert result["private_delivery"]["email_sent"] is False
    assert result["customer_dashboard"]["production_ready"] is False
    assert result["customer_dashboard"]["independently_verified"] is False
    assert result["paid_generation_authorized"] is False
    assert result["creative_bridge"]["status"] == "READY_FOR_CREATIVE_OWNER_REVIEW"
    assert result["creative_bridge"]["storyboard_hint_count"] >= 3
    assert result["creative_bridge"]["paid_generation_authorized"] is False
    assert "creative_bridge_prepare" in result["completed_acceptance_steps"]
    assert "hosted_audit_delivery_prepare" in result["completed_acceptance_steps"]
    assert result["acceptance_score"]["status"] == "ACCEPTANCE_READY_FOR_OWNER_SIGNOFF"
    assert result["acceptance_score"]["missing_required_steps"] == []
    assert result["hosted_audit_delivery"]["status"] == "READY_FOR_OWNER_DELIVERY_REVIEW"
    assert result["hosted_audit_delivery"]["seo_report_present"] is True
    assert result["hosted_audit_delivery"]["marketing_calendar_count"] >= 10
    assert result["hosted_audit_delivery"]["creative_bridge_ready"] is True
    assert result["hosted_audit_delivery"]["nci_summary"]["paid_generation_authorized"] is False
    assert result["hosted_audit_delivery"]["nci_summary"]["stripe_mode"] == "TEST"
    assert any(
        stage["stage"] == "private_delivery"
        and stage["label"] == "RECORDED_UNVERIFIED"
        for stage in result["customer_dashboard"]["stages"]
    )
    assert any(
        stage["stage"] == "creative_bridge"
        and stage["label"] == "RECORDED_UNVERIFIED"
        for stage in result["customer_dashboard"]["stages"]
    )


def test_customer_dashboard_honest_labels():
    summary = build_customer_dashboard_summary(
        authorized_scope="scope-a",
        now=NOW,
        intake_row={
            "status": "CLOSED",
            "request_id": "req00001a",
            "request": {
                "offer_id": "growth_website_audit_49",
                "site_url": SITE,
                "request_id": "req00001a",
            },
        },
        review_package={"status": "PACKAGE_OWNER_REVIEW", "offer_id": "growth_website_audit_49"},
        review_tasks=(
            {"task_type": "CALENDAR_DAY", "status": "OPEN"},
            {"task_type": "CALENDAR_DAY", "status": "COMPLETED"},
            {"task_type": "OWNER_PACKAGE_REVIEW", "status": "APPROVED"},
        ),
        private_grants=({"grant_id": "pdg_1"},),
        customer_report={"status": "CUSTOMER_EXPORT_READY"},
        central_summary={
            "growth_audit_intake_status": "RECORDED_UNVERIFIED",
            "growth_audit_delivery_status": "UNAVAILABLE",
        },
    )
    assert summary["dashboard_type"] == "growth_customer_acceptance_staging"
    assert summary["proposed_price_minor"] == 4900
    assert summary["calendar_tasks_open"] == 1
    assert summary["calendar_tasks_completed"] == 1
    assert summary["stripe_live_authorized"] is False
    assert all(stage["label"] in {"RECORDED_UNVERIFIED", "UNAVAILABLE"} for stage in summary["stages"])


def test_central_includes_customer_acceptance_dashboard(tmp_path):
    ledger = ExecutionLedger(tmp_path / "ledger.sqlite3")
    summary = central_growth_summary(ledger, authorized_scope="scope-a", now=NOW)
    assert summary["customer_acceptance_dashboard"]["status"] == "UNAVAILABLE"
    assert summary["customer_acceptance_dashboard"]["production_ready"] is False
    assert summary["customer_acceptance_dashboard"]["email_blast_authorized"] is False
    assert summary["growth_audit_review_status"] == "UNAVAILABLE"
    assert summary["growth_creative_bridge_status"] == "UNAVAILABLE"
    assert summary["bridge_status"] == "UNAVAILABLE"
    assert summary["commercial_readiness"]["status"] == "STAGING_PREPARE_ONLY"
    assert summary["commercial_readiness"]["stripe_mode"] == "TEST"
    assert summary["commercial_readiness"]["stripe_live_authorized"] is False
    assert summary["commercial_readiness"]["offers"]["growth_website_audit_49"][
        "proposed_price_minor"
    ] == 4900
    assert summary["commercial_readiness"]["offers"]["growth_monthly_marketing_99"][
        "proposed_price_minor"
    ] == 9900


def test_both_offer_fixtures_cover_prices():
    fixtures = build_both_offer_test_fixtures(request_id_prefix="fx")
    assert fixtures["checkout_fixtures"]["growth_website_audit_49"]["amount_total"] == 4900
    assert fixtures["checkout_fixtures"]["growth_monthly_marketing_99"]["amount_total"] == 9900
    assert fixtures["checkout_fixtures"]["growth_website_audit_49"]["livemode"] is False


def test_page_snapshot_for_audit_pages():
    page = AuditPage(SITE, 200, HTML, NOW)
    assert page.url == SITE
