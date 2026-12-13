"""Complete supervised $49 audit and $99 monthly TEST workflows.

Orchestrates intake → consent → TEST checkout → package → owner approval →
private delivery. Never calls live Stripe or customer messaging.
"""
from dataclasses import dataclass

from .commerce_growth_audit_consent import GrowthAuditConsentSubmission
from .commerce_growth_audit_delivery import (
    GrowthAuditDeliveryContext,
    approve_owner_delivery,
    finalize_customer_delivery,
    mock_test_checkout_session,
    prepare_supervised_audit_package,
    record_consent_for_request,
    record_test_payment_for_request,
    simulate_gated_checkout,
)
from .commerce_growth_audit_intake import GrowthAuditCustomerRequest
from .commerce_growth_commercial_evidence import build_profitability_evidence_package
from .commerce_growth_creative_bridge import prepare_creative_commercial_brief_request
from .commerce_growth_creative_bridge_job import run_growth_creative_bridge
from .commerce_growth_creative_handoff_store import GrowthCreativeHandoffStore
from .commerce_growth_customer_acceptance import (
    prepare_hosted_customer_acceptance,
    score_acceptance_progress,
)
from .commerce_growth_customer_dashboard import build_customer_dashboard_summary
from .commerce_growth_hosted_delivery import prepare_hosted_audit_delivery_package
from .commerce_growth_hosted_delivery_job import run_growth_hosted_audit_delivery
from .commerce_growth_owner_checklist import checklist_ids_from_test_workflow
from .commerce_growth_private_delivery import GrowthAuditPrivateDeliveryStore
from .commerce_growth_service_offers import OfferCostInputs


@dataclass(frozen=True)
class SupervisedOfferTestInputs:
    request: GrowthAuditCustomerRequest
    consent: GrowthAuditConsentSubmission
    offer_costs: OfferCostInputs
    retrieval_enabled: bool = False
    fetcher: object | None = None
    supplied_pages: tuple = ()
    supplied_competitor_pages: tuple = ()


def run_supervised_offer_test_workflow(
    ctx: GrowthAuditDeliveryContext,
    *,
    authorized_scope,
    owner_authenticated,
    now,
    inputs: SupervisedOfferTestInputs,
    private_delivery_store: GrowthAuditPrivateDeliveryStore | None = None,
    ledger=None,
    creative_handoff_store: GrowthCreativeHandoffStore | None = None,
    staging_host="staging.local",
):
    if owner_authenticated is not True:
        raise ValueError("Owner authentication required")
    if not isinstance(inputs, SupervisedOfferTestInputs):
        raise ValueError("Typed test inputs required")
    offer_id = inputs.request.offer_id
    if offer_id not in {"growth_website_audit_49", "growth_monthly_marketing_99"}:
        raise ValueError("Unsupported supervised offer")

    acceptance = prepare_hosted_customer_acceptance(
        offer_id=offer_id, now=now, staging_host=staging_host
    )

    intake = ctx.intake_store.record_intake(
        authorized_scope=authorized_scope,
        owner_authenticated=owner_authenticated,
        request=inputs.request,
        now=now,
    )
    if intake["status"] == "DUPLICATE_SUPPRESSED":
        raise ValueError("Duplicate intake suppressed; use a fresh request_id for TEST workflow")

    consent = record_consent_for_request(
        ctx,
        authorized_scope=authorized_scope,
        owner_authenticated=owner_authenticated,
        submission=inputs.consent,
        now=now,
    )

    checkout = simulate_gated_checkout(
        offer_id=offer_id,
        request_id=inputs.request.request_id,
        scope=authorized_scope,
        owner_authenticated=owner_authenticated,
        stripe_mode="TEST",
    )
    if checkout["session"]["livemode"] is not False or checkout["customer_charged"] is not False:
        raise ValueError("TEST workflow safety invariant failed")

    payment = record_test_payment_for_request(
        ctx,
        authorized_scope=authorized_scope,
        owner_authenticated=owner_authenticated,
        request_id=inputs.request.request_id,
        payment_metadata=checkout["session"]["metadata"],
        now=now,
    )

    prepared = prepare_supervised_audit_package(
        ctx,
        authorized_scope=authorized_scope,
        owner_authenticated=owner_authenticated,
        request_id=inputs.request.request_id,
        now=now,
        offer_costs=inputs.offer_costs,
        retrieval_enabled=inputs.retrieval_enabled,
        fetcher=inputs.fetcher,
        supplied_pages=inputs.supplied_pages,
        supplied_competitor_pages=inputs.supplied_competitor_pages,
    )
    if prepared["package"].get("seo_report") is None:
        raise ValueError("SEO report required in supervised package")

    approval = approve_owner_delivery(
        ctx,
        authorized_scope=authorized_scope,
        owner_authenticated=owner_authenticated,
        request_id=inputs.request.request_id,
        now=now,
    )

    export = finalize_customer_delivery(
        ctx,
        authorized_scope=authorized_scope,
        owner_authenticated=owner_authenticated,
        request_id=inputs.request.request_id,
        package=prepared["package"],
        now=now,
    )

    private_grant = None
    private_grants = ()
    if private_delivery_store is not None:
        private_grant = private_delivery_store.create_delivery_grant(
            authorized_scope=authorized_scope,
            owner_authenticated=owner_authenticated,
            request_id=inputs.request.request_id,
            offer_id=offer_id,
            customer_report=export,
            now=now,
        )
        private_grants = private_delivery_store.list_grants(
            authorized_scope=authorized_scope,
            request_id=inputs.request.request_id,
        )

    intake_row = ctx.intake_store.get_request(
        authorized_scope=authorized_scope, request_id=inputs.request.request_id
    )
    review_package = None
    review_tasks = ()
    if ctx.review_store is not None:
        review_package = ctx.review_store.get_package_summary(
            authorized_scope=authorized_scope,
            request_id=inputs.request.request_id,
        )
        review_tasks = ctx.review_store.list_tasks(
            authorized_scope=authorized_scope,
            request_id=inputs.request.request_id,
        )

    bridge = prepare_creative_commercial_brief_request(
        approved_strategy=prepared["package"],
        now=now,
        owner_approved=True,
        include_nci_summary=True,
    )
    if bridge.get("paid_generation_authorized") is not False:
        raise ValueError("Creative bridge must remain prepare-only")

    dashboard = build_customer_dashboard_summary(
        authorized_scope=authorized_scope,
        now=now,
        intake_row=intake_row,
        review_package=review_package,
        review_tasks=review_tasks,
        private_grants=private_grants,
        customer_report=export,
        creative_bridge=bridge,
    )
    profitability = None
    if offer_id == "growth_monthly_marketing_99":
        profitability = build_profitability_evidence_package(
            now=now,
            costs=inputs.offer_costs,
        )

    hosted_delivery = prepare_hosted_audit_delivery_package(
        now=now,
        offer_id=offer_id,
        seo_report=prepared["package"].get("seo_report"),
        marketing_calendar=prepared["package"]["audit"].get("calendar"),
        article_briefs=prepared["package"]["audit"].get("article_briefs"),
        private_grant_count=len(private_grants),
        dashboard_summary=dashboard,
        creative_bridge=bridge,
        customer_report=export,
        profitability_evidence=profitability,
    )

    ledger_jobs = {
        "growth_creative_bridge": None,
        "growth_hosted_audit_delivery": None,
    }
    if ledger is not None:
        ledger_jobs["growth_creative_bridge"] = run_growth_creative_bridge(
            ledger,
            scope=authorized_scope,
            now=now,
            approved_strategy=prepared["package"],
            owner_approved=True,
            enabled=True,
        )
        ledger_jobs["growth_hosted_audit_delivery"] = run_growth_hosted_audit_delivery(
            ledger,
            scope=authorized_scope,
            now=now,
            offer_id=offer_id,
            seo_report=prepared["package"].get("seo_report"),
            marketing_calendar=prepared["package"]["audit"].get("calendar"),
            article_briefs=prepared["package"]["audit"].get("article_briefs"),
            private_grant_count=len(private_grants),
            dashboard_summary=dashboard,
            creative_bridge=bridge,
            customer_report=export,
            profitability_evidence=profitability,
            enabled=True,
        )

    creative_handoff = None
    if creative_handoff_store is not None:
        creative_handoff = creative_handoff_store.persist_handoff(
            authorized_scope=authorized_scope,
            owner_authenticated=owner_authenticated,
            request_id=inputs.request.request_id,
            bridge_package=bridge,
            now=now,
        )

    completed_steps = [
        "owner_auth",
        "consent_recorded",
        "test_checkout",
        "package_owner_review",
        "owner_approve",
        "private_delivery" if private_grant else None,
        "customer_status_visible",
        "creative_bridge_prepare",
        "hosted_audit_delivery_prepare" if hosted_delivery.get("status") == "READY_FOR_OWNER_DELIVERY_REVIEW" else None,
    ]
    if offer_id == "growth_website_audit_49":
        completed_steps.append("audit_seo_export")
    else:
        completed_steps.append("monthly_calendar_cycle")
        if profitability is not None:
            completed_steps.append("monthly_profitability_check")
    completed_steps = [step for step in completed_steps if step]
    acceptance_score = score_acceptance_progress(
        preparation=acceptance,
        completed_step_ids=completed_steps,
    )
    workflow_status = (
        "TEST_WORKFLOW_COMPLETE"
        if (
            acceptance_score["status"] == "ACCEPTANCE_READY_FOR_OWNER_SIGNOFF"
            and hosted_delivery.get("status") == "READY_FOR_OWNER_DELIVERY_REVIEW"
        )
        else "TEST_WORKFLOW_INCOMPLETE"
    )

    result_stub = {
        "status": workflow_status,
        "offer_id": offer_id,
        "stripe_mode": "TEST",
        "billing_authorized": False,
        "customer_charged": False,
        "paid_generation_authorized": False,
        "private_delivery": (
            {
                "status": private_grant["status"],
                "grant_id": private_grant["grant_id"],
                "delivery_channel": private_grant["delivery_channel"],
                "email_sent": False,
            }
            if private_grant
            else {"status": "SKIPPED"}
        ),
        "creative_bridge": {
            "status": bridge["status"],
            "storyboard_hint_count": len(bridge["storyboard_hints"]),
            "cta": bridge["cta"]["primary"],
            "paid_generation_authorized": False,
            "provider_submission_authorized": False,
            "nci_bridge_status": bridge.get("nci_summary", {}).get("bridge_status"),
        },
    }
    checklist_ids = (
        checklist_ids_from_test_workflow(result_stub)
        if workflow_status == "TEST_WORKFLOW_COMPLETE"
        else ()
    )

    return {
        "status": workflow_status,
        "offer_id": offer_id,
        "request_id": inputs.request.request_id,
        "stripe_mode": "TEST",
        "stripe_live_authorized": False,
        "billing_authorized": False,
        "customer_charged": False,
        "email_blast_authorized": False,
        "customer_outreach_authorized": False,
        "publication_authorized": False,
        "paid_generation_authorized": False,
        "acceptance_prep": acceptance,
        "acceptance_score": acceptance_score,
        "completed_acceptance_steps": completed_steps,
        "checklist_item_ids_closed_by_test": list(checklist_ids),
        "ledger_jobs": ledger_jobs,
        "creative_handoff": (
            {
                "status": creative_handoff["status"],
                "handoff_id": creative_handoff["handoff_id"],
                "paid_generation_authorized": False,
            }
            if creative_handoff
            else {"status": "SKIPPED"}
        ),
        "profitability_evidence": profitability,
        "intake": {"status": intake["status"]},
        "consent": {"status": consent.get("status") if isinstance(consent, dict) else "RECORDED"},
        "checkout": {
            "status": checkout["status"],
            "amount_total": checkout["session"]["amount_total"],
            "simulation_only": checkout["session"]["simulation_only"],
        },
        "payment": {
            "status": payment["status"],
            "proposed_price_minor": payment["proposed_price_minor"],
        },
        "package": {
            "status": prepared["status"],
            "seo_pages_reviewed": prepared["package"]["seo_report"]["pages_reviewed"],
            "calendar_days": len(prepared["package"]["audit"]["calendar"]),
            "fix_count": prepared["owner_review_package"]["fix_count"],
            "brief_count": prepared["owner_review_package"]["brief_count"],
        },
        "approval": {"status": approval["status"], "owner_approved": True},
        "export": {
            "status": export["status"],
            "customer_delivery_authorized": True,
            "email_blast_authorized": False,
        },
        "private_delivery": result_stub["private_delivery"],
        "creative_bridge": result_stub["creative_bridge"],
        "hosted_audit_delivery": {
            "status": hosted_delivery["status"],
            "seo_report_present": hosted_delivery["seo_report_present"],
            "marketing_calendar_count": hosted_delivery["marketing_calendar_count"],
            "private_delivery_grant_count": hosted_delivery["private_delivery_grant_count"],
            "creative_bridge_ready": hosted_delivery["creative_bridge_ready"],
            "nci_summary": hosted_delivery["nci_summary"],
        },
        "customer_dashboard": dashboard,
        "nci_summary": {
            "lane": "growth_supervised_offer_test",
            "mode": "PREPARE_ONLY",
            "offer_id": offer_id,
            "acceptance_status": acceptance_score.get("status"),
            "hosted_delivery_status": hosted_delivery.get("status"),
            "creative_bridge_status": bridge.get("status"),
            "owner_approved": True,
            "stripe_mode": "TEST",
            "paid_generation_authorized": False,
            "customer_outreach_authorized": False,
            "verification": "unverified",
            "note": (
                "Supervised $49/$99 TEST workflow summary for Nova Central Intelligence. "
                "Not live billing or customer outreach."
            ),
        },
        "production_ready": False,
        "independently_verified": False,
    }


def build_both_offer_test_fixtures(*, request_id_prefix="req"):
    """Return distinct request fixtures for $49 and $99 TEST rehearsals."""
    site = "https://example.org/"
    questions = (
        "How do I request a quote?",
        "What services are available?",
        "How long does delivery take?",
    )
    audit_request = GrowthAuditCustomerRequest(
        request_id=f"{request_id_prefix}00049a",
        customer_ref="cust-audit-test",
        site_url=site,
        page_paths=("/",),
        question_texts=questions,
        competitor_urls=(),
        offer_id="growth_website_audit_49",
    )
    monthly_request = GrowthAuditCustomerRequest(
        request_id=f"{request_id_prefix}00099a",
        customer_ref="cust-monthly-test",
        site_url=site,
        page_paths=("/",),
        question_texts=questions,
        competitor_urls=(),
        offer_id="growth_monthly_marketing_99",
    )
    return {
        "growth_website_audit_49": audit_request,
        "growth_monthly_marketing_99": monthly_request,
        "checkout_fixtures": {
            "growth_website_audit_49": mock_test_checkout_session(
                offer_id="growth_website_audit_49",
                request_id=audit_request.request_id,
                scope="test-scope",
            ),
            "growth_monthly_marketing_99": mock_test_checkout_session(
                offer_id="growth_monthly_marketing_99",
                request_id=monthly_request.request_id,
                scope="test-scope",
            ),
        },
    }
