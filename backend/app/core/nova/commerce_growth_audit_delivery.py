"""Supervised growth-audit delivery workflow with test-only payment metadata.

No live Stripe, customer messaging, or auto-publish. Owner gates all delivery.
"""
import json
from dataclasses import dataclass

from .commerce_growth_audit_consent import (
    GrowthAuditConsentStore,
    GrowthAuditConsentSubmission,
    consent_gate_for_processing,
)
from .commerce_growth_audit_intake import GrowthAuditIntakeStore
from .commerce_growth_audit_pilot import CustomerQuestion
from .commerce_growth_audit_report import build_growth_audit_package
from .commerce_growth_audit_retrieval import fetch_growth_audit_pages, urls_from_intake
from .commerce_growth_audit_review_state import GrowthAuditReviewStateStore
from .commerce_growth_service_offers import (
    AUDIT_ONE_TIME_MINOR,
    MONTHLY_MARKETING_MINOR,
    OfferCostInputs,
)

_STRIPE_LIVE_AUTHORIZED = False
_TEST_MODE_REQUIRED = True
_OFFER_PRICES = {
    "growth_website_audit_49": AUDIT_ONE_TIME_MINOR,
    "growth_monthly_marketing_99": MONTHLY_MARKETING_MINOR,
}

_TRANSITIONS = {
    "INTAKE_RECEIVED": frozenset({"CONSENT_RECORDED"}),
    "CONSENT_RECORDED": frozenset({"PAYMENT_TEST_RECORDED", "PACKAGE_OWNER_REVIEW"}),
    "PAYMENT_TEST_RECORDED": frozenset({"PACKAGE_OWNER_REVIEW"}),
    "PACKAGE_OWNER_REVIEW": frozenset({"OWNER_APPROVED", "OWNER_REJECTED"}),
    "OWNER_APPROVED": frozenset({"CUSTOMER_EXPORT_READY"}),
    "OWNER_REJECTED": frozenset(),
    "CUSTOMER_EXPORT_READY": frozenset({"CLOSED"}),
    "CLOSED": frozenset(),
}


def _require_test_payment(offer_id):
    return offer_id in _OFFER_PRICES


def mock_test_checkout_session(*, offer_id, request_id, scope):
    if not isinstance(scope, str) or not scope.strip():
        raise ValueError("Scope required")
    if offer_id not in _OFFER_PRICES:
        raise ValueError("Unknown offer")
    if not isinstance(request_id, str) or not request_id.strip():
        raise ValueError("Request identifier required")
    amount = _OFFER_PRICES[offer_id]
    return {
        "id": f"cs_test_mock_{request_id[:12]}",
        "object": "checkout.session",
        "mode": "subscription" if offer_id == "growth_monthly_marketing_99" else "payment",
        "livemode": False,
        "payment_status": "unpaid",
        "amount_total": amount,
        "currency": "usd",
        "metadata": {
            "nova_growth_offer_id": offer_id,
            "nova_growth_request_id": request_id,
            "nova_growth_scope": scope,
            "nova_growth_proposed_price_minor": str(amount),
            "stripe_mode": "TEST",
            "stripe_live_authorized": "false",
        },
        "stripe_live_authorized": _STRIPE_LIVE_AUTHORIZED,
        "stripe_api_called": False,
        "simulation_only": True,
    }


def validate_test_payment_metadata(*, metadata, offer_id, request_id):
    if not isinstance(metadata, dict):
        raise ValueError("Payment metadata required")
    if metadata.get("stripe_mode") != "TEST" or _TEST_MODE_REQUIRED is not True:
        raise ValueError("Test mode required")
    if metadata.get("stripe_live_authorized") in (True, "true", "1"):
        raise ValueError("Live Stripe not authorized")
    if metadata.get("livemode") in (True, "true", "1"):
        raise ValueError("Live Stripe not authorized")
    if metadata.get("nova_growth_offer_id") != offer_id:
        raise ValueError("Offer mismatch")
    if metadata.get("nova_growth_request_id") != request_id:
        raise ValueError("Request mismatch")
    expected_price = str(_OFFER_PRICES[offer_id])
    proposed = metadata.get("nova_growth_proposed_price_minor")
    if proposed is not None and str(proposed) != expected_price:
        raise ValueError("Proposed price mismatch")
    return {
        "status": "PAYMENT_TEST_RECORDED",
        "stripe_mode": "TEST",
        "livemode": False,
        "billing_authorized": False,
        "stripe_live_authorized": _STRIPE_LIVE_AUTHORIZED,
        "stripe_api_called": False,
        "simulation_only": True,
        "proposed_price_minor": _OFFER_PRICES[offer_id],
    }


def simulate_gated_checkout(*, offer_id, request_id, scope, owner_authenticated, stripe_mode="TEST"):
    """Owner-gated $49/$99 checkout simulation. Never calls Stripe."""
    if owner_authenticated is not True:
        raise ValueError("Owner authentication required")
    if stripe_mode != "TEST":
        raise ValueError("Only TEST-mode checkout simulation is authorized")
    if _STRIPE_LIVE_AUTHORIZED is not False:
        raise ValueError("Live Stripe not authorized")
    session = mock_test_checkout_session(offer_id=offer_id, request_id=request_id, scope=scope)
    payment = validate_test_payment_metadata(
        metadata=session["metadata"],
        offer_id=offer_id,
        request_id=request_id,
    )
    return {
        "status": "CHECKOUT_SIMULATED",
        "session": session,
        "payment": payment,
        "stripe_live_authorized": False,
        "billing_authorized": False,
        "customer_charged": False,
    }


@dataclass(frozen=True)
class GrowthAuditDeliveryContext:
    intake_store: GrowthAuditIntakeStore
    consent_store: GrowthAuditConsentStore
    review_store: GrowthAuditReviewStateStore | None = None


def _advance(intake_store, *, scope, request_id, from_status, to_status, now):
    current = intake_store.get_request(authorized_scope=scope, request_id=request_id)
    if current["status"] != from_status:
        raise ValueError("Invalid delivery transition")
    allowed = _TRANSITIONS.get(from_status, frozenset())
    if to_status not in allowed:
        raise ValueError("Transition not allowed")
    intake_store.update_status(
        authorized_scope=scope,
        request_id=request_id,
        status=to_status,
        now=now,
    )
    return to_status


def record_consent_for_request(
    ctx: GrowthAuditDeliveryContext,
    *,
    authorized_scope,
    owner_authenticated,
    submission: GrowthAuditConsentSubmission,
    now,
):
    intake = ctx.intake_store.get_request(
        authorized_scope=authorized_scope, request_id=submission.request_id
    )
    if intake["status"] != "INTAKE_RECEIVED":
        raise ValueError("Consent requires open intake")
    recorded = ctx.consent_store.record_consent(
        authorized_scope=authorized_scope,
        owner_authenticated=owner_authenticated,
        submission=submission,
        now=now,
    )
    _advance(
        ctx.intake_store,
        scope=authorized_scope,
        request_id=submission.request_id,
        from_status="INTAKE_RECEIVED",
        to_status="CONSENT_RECORDED",
        now=now,
    )
    return recorded


def record_test_payment_for_request(
    ctx: GrowthAuditDeliveryContext,
    *,
    authorized_scope,
    owner_authenticated,
    request_id,
    payment_metadata,
    now,
):
    if owner_authenticated is not True:
        raise ValueError("Owner authentication required")
    intake = ctx.intake_store.get_request(authorized_scope=authorized_scope, request_id=request_id)
    if intake["status"] != "CONSENT_RECORDED":
        raise ValueError("Payment requires recorded consent")
    offer_id = intake["request"]["offer_id"]
    if not _require_test_payment(offer_id):
        raise ValueError("Offer does not accept test payment")
    payment = validate_test_payment_metadata(
        metadata=payment_metadata,
        offer_id=offer_id,
        request_id=request_id,
    )
    _advance(
        ctx.intake_store,
        scope=authorized_scope,
        request_id=request_id,
        from_status="CONSENT_RECORDED",
        to_status="PAYMENT_TEST_RECORDED",
        now=now,
    )
    return payment


def prepare_supervised_audit_package(
    ctx: GrowthAuditDeliveryContext,
    *,
    authorized_scope,
    owner_authenticated,
    request_id,
    now,
    offer_costs: OfferCostInputs | None = None,
    retrieval_enabled=False,
    fetcher=None,
    supplied_pages=(),
    supplied_competitor_pages=(),
):
    if owner_authenticated is not True:
        raise ValueError("Owner authentication required")
    intake = ctx.intake_store.get_request(authorized_scope=authorized_scope, request_id=request_id)
    allowed_status = {"CONSENT_RECORDED", "PAYMENT_TEST_RECORDED"}
    if intake["status"] not in allowed_status:
        raise ValueError("Package preparation requires consent and payment when applicable")
    req = intake["request"]
    offer_id = req["offer_id"]
    if _require_test_payment(offer_id) and intake["status"] != "PAYMENT_TEST_RECORDED":
        raise ValueError("Test payment required before package preparation")
    gate = consent_gate_for_processing(
        consent_store=ctx.consent_store,
        authorized_scope=authorized_scope,
        request_id=request_id,
        site_url=req["site_url"],
        now=now,
    )
    pages = tuple(supplied_pages)
    retrieval = {"status": "SKIPPED", "retrieval_performed": False}
    if retrieval_enabled:
        urls = urls_from_intake(
            site_url=req["site_url"],
            page_paths=tuple(req["page_paths"]),
            allowlisted_host=gate["allowlisted_host"],
        )
        retrieval = fetch_growth_audit_pages(
            urls=urls,
            allowlisted_host=gate["allowlisted_host"],
            now=now,
            enabled=True,
            fetcher=fetcher,
        )
        if retrieval["status"] != "RETRIEVED":
            raise ValueError("Retrieval failed")
        pages = retrieval["pages"]
    elif not pages:
        raise ValueError("Supplied snapshots or enabled retrieval required")
    evidence_url = pages[0].url
    questions = tuple(
        CustomerQuestion(text, evidence_url) for text in req["question_texts"]
    )
    package = build_growth_audit_package(
        site_url=req["site_url"],
        pages=pages,
        questions=questions,
        now=now,
        consent_recorded=gate["consent_recorded"],
        competitor_pages=supplied_competitor_pages,
        offer_costs=offer_costs,
        offer_id=offer_id,
    )
    from_status = intake["status"]
    _advance(
        ctx.intake_store,
        scope=authorized_scope,
        request_id=request_id,
        from_status=from_status,
        to_status="PACKAGE_OWNER_REVIEW",
        now=now,
    )
    owner_review_package = {
        "status": package["status"],
        "offer_id": offer_id,
        "fix_count": len(package["audit"]["prioritized_fixes"]),
        "brief_count": len(package["audit"]["article_briefs"]),
        "calendar_days": len(package["audit"]["calendar"]),
        "seo_pages_reviewed": (package.get("seo_report") or {}).get("pages_reviewed"),
        "retrieval_status": retrieval.get("status"),
        "provenance_count": len(retrieval.get("provenance") or ()),
    }
    review_state = None
    if ctx.review_store is not None:
        review_state = ctx.review_store.record_package_for_review(
            authorized_scope=authorized_scope,
            owner_authenticated=owner_authenticated,
            request_id=request_id,
            offer_id=offer_id,
            package_summary=owner_review_package,
            calendar=package["audit"]["calendar"],
            now=now,
        )
    return {
        "status": "PACKAGE_OWNER_REVIEW",
        "request_id": request_id,
        "offer_id": offer_id,
        "retrieval": {
            k: v
            for k, v in retrieval.items()
            if k not in {"pages"}
        },
        "owner_review_package": owner_review_package,
        "review_state": review_state,
        "package": package,
        "customer_delivery_authorized": False,
        "publication_authorized": False,
        "billing_authorized": False,
    }


def approve_owner_delivery(
    ctx: GrowthAuditDeliveryContext,
    *,
    authorized_scope,
    owner_authenticated,
    request_id,
    now,
):
    if owner_authenticated is not True:
        raise ValueError("Owner authentication required")
    intake = ctx.intake_store.get_request(authorized_scope=authorized_scope, request_id=request_id)
    if intake["status"] != "PACKAGE_OWNER_REVIEW":
        raise ValueError("Owner approval requires prepared package")
    _advance(
        ctx.intake_store,
        scope=authorized_scope,
        request_id=request_id,
        from_status="PACKAGE_OWNER_REVIEW",
        to_status="OWNER_APPROVED",
        now=now,
    )
    if ctx.review_store is not None:
        ctx.review_store.update_task_status(
            authorized_scope=authorized_scope,
            owner_authenticated=owner_authenticated,
            request_id=request_id,
            task_id="owner-package-review",
            status="APPROVED",
            now=now,
        )
    return {
        "status": "OWNER_APPROVED",
        "request_id": request_id,
        "customer_delivery_authorized": False,
        "owner_approved": True,
        "auto_publish_authorized": False,
    }


def export_customer_delivery_report(*, package):
    if not isinstance(package, dict) or package.get("status") != "OWNER_REVIEW":
        raise ValueError("Approved owner-review package required")
    export = {
        "status": "CUSTOMER_EXPORT_READY",
        "package_type": "supervised_growth_audit_customer_report",
        "site_url": package["site_url"],
        "offer_id": package.get("offer_id"),
        "seo_report": package.get("seo_report"),
        "prioritized_fixes": package["audit"]["prioritized_fixes"],
        "article_briefs": package["audit"]["article_briefs"],
        "calendar": package["audit"]["calendar"],
        "marketing_calendar": package["audit"].get("marketing_calendar"),
        "competitor_summary": (
            [
                {
                    "competitor_name": row["competitor_name"],
                    "page_url": row["page_url"],
                    "customer_gaps_vs_competitor": row["customer_gaps_vs_competitor"],
                    "customer_advantages_vs_competitor": row["customer_advantages_vs_competitor"],
                }
                for row in package.get("competitor_intelligence", {}).get("competitors", ())
            ]
            if package.get("competitor_intelligence")
            else []
        ),
        "service_offers": package.get("service_offers"),
        "markdown_report": package.get("markdown_report", ""),
        "source_mode": "supplied_unverified",
        "ranking_verified": False,
        "search_demand_verified": False,
        "publication_authorized": False,
        "customer_delivery_authorized": True,
        "email_blast_authorized": False,
        "customer_outreach_authorized": False,
        "billing_authorized": False,
    }
    serialized = json.dumps(export, sort_keys=True)
    if "<html" in serialized.casefold() or "<body" in serialized.casefold():
        raise ValueError("Customer export must not include raw HTML")
    export["json_report"] = serialized
    return export


def finalize_customer_delivery(
    ctx: GrowthAuditDeliveryContext,
    *,
    authorized_scope,
    owner_authenticated,
    request_id,
    package,
    now,
):
    if owner_authenticated is not True:
        raise ValueError("Owner authentication required")
    intake = ctx.intake_store.get_request(authorized_scope=authorized_scope, request_id=request_id)
    if intake["status"] != "OWNER_APPROVED":
        raise ValueError("Customer export requires owner approval")
    report = export_customer_delivery_report(package=package)
    _advance(
        ctx.intake_store,
        scope=authorized_scope,
        request_id=request_id,
        from_status="OWNER_APPROVED",
        to_status="CUSTOMER_EXPORT_READY",
        now=now,
    )
    _advance(
        ctx.intake_store,
        scope=authorized_scope,
        request_id=request_id,
        from_status="CUSTOMER_EXPORT_READY",
        to_status="CLOSED",
        now=now,
    )
    return report