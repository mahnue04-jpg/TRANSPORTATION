"""Ledger jobs for supervised growth-audit intake and delivery."""
from .commerce_growth_audit_delivery import (
    GrowthAuditDeliveryContext,
    approve_owner_delivery,
    finalize_customer_delivery,
    mock_test_checkout_session,
    prepare_supervised_audit_package,
    record_consent_for_request,
    record_test_payment_for_request,
)
from .commerce_growth_audit_intake import GrowthAuditCustomerRequest, GrowthAuditIntakeStore
from .commerce_growth_audit_consent import GrowthAuditConsentStore, GrowthAuditConsentSubmission
from .commerce_growth_dispatch import dispatch


def run_growth_audit_intake_job(
    ledger,
    *,
    scope,
    now,
    intake_store: GrowthAuditIntakeStore,
    request: GrowthAuditCustomerRequest,
    owner_authenticated,
    enabled=False,
):
    if not enabled:
        return {
            "status": "DISABLED",
            "live_messaging_performed": False,
            "billing_authorized": False,
        }

    holder = {}

    def handler():
        result = intake_store.record_intake(
            authorized_scope=scope,
            owner_authenticated=owner_authenticated,
            request=request,
            now=now,
        )
        holder["result"] = result
        if result["status"] == "DUPLICATE_SUPPRESSED":
            return {"observed": 0, "qualified": 0, "held": 0, "errors": 0}
        return {"observed": 1, "qualified": 0, "held": 1, "errors": 0}

    outcome = dispatch(
        ledger, scope=scope, job="growth_audit_intake", now=now, handler=handler
    )
    payload = {
        **outcome,
        "source_mode": "owner_authenticated_intake",
        "billing_authorized": False,
        "customer_notified": False,
    }
    if "result" in holder:
        payload["intake"] = holder["result"]
    return payload


def run_growth_audit_delivery_job(
    ledger,
    *,
    scope,
    now,
    ctx: GrowthAuditDeliveryContext,
    request_id,
    owner_authenticated,
    stage,
    enabled=False,
    consent_submission=None,
    payment_metadata=None,
    offer_costs=None,
    retrieval_enabled=False,
    fetcher=None,
    supplied_pages=(),
    supplied_competitor_pages=(),
    prepared_package=None,
):
    if not enabled:
        return {
            "status": "DISABLED",
            "billing_authorized": False,
            "customer_delivery_authorized": False,
        }

    holder = {}

    def handler():
        if stage == "record_consent":
            holder["step"] = record_consent_for_request(
                ctx,
                authorized_scope=scope,
                owner_authenticated=owner_authenticated,
                submission=consent_submission,
                now=now,
            )
        elif stage == "record_test_payment":
            holder["step"] = record_test_payment_for_request(
                ctx,
                authorized_scope=scope,
                owner_authenticated=owner_authenticated,
                request_id=request_id,
                payment_metadata=payment_metadata,
                now=now,
            )
        elif stage == "prepare_package":
            holder["step"] = prepare_supervised_audit_package(
                ctx,
                authorized_scope=scope,
                owner_authenticated=owner_authenticated,
                request_id=request_id,
                now=now,
                offer_costs=offer_costs,
                retrieval_enabled=retrieval_enabled,
                fetcher=fetcher,
                supplied_pages=supplied_pages,
                supplied_competitor_pages=supplied_competitor_pages,
            )
        elif stage == "owner_approve":
            holder["step"] = approve_owner_delivery(
                ctx,
                authorized_scope=scope,
                owner_authenticated=owner_authenticated,
                request_id=request_id,
                now=now,
            )
        elif stage == "customer_export":
            if prepared_package is None:
                raise ValueError("Prepared package required")
            holder["step"] = finalize_customer_delivery(
                ctx,
                authorized_scope=scope,
                owner_authenticated=owner_authenticated,
                request_id=request_id,
                package=prepared_package,
                now=now,
            )
        else:
            raise ValueError("Unknown delivery stage")
        return {"observed": 1, "qualified": 0, "held": 1, "errors": 0}

    outcome = dispatch(
        ledger, scope=scope, job="growth_audit_delivery", now=now, handler=handler
    )
    payload = {
        **outcome,
        "delivery_stage": stage,
        "stripe_live_authorized": False,
        "billing_authorized": False,
    }
    if "step" in holder:
        payload["delivery"] = {
            k: v
            for k, v in holder["step"].items()
            if k != "package"
        }
        if stage == "prepare_package" and "package" in holder["step"]:
            payload["owner_review_package"] = holder["step"]["owner_review_package"]
    if stage == "record_test_payment" and payment_metadata is None and request_id:
        session = mock_test_checkout_session(
            offer_id="growth_website_audit_49", request_id=request_id, scope=scope
        )
        payload["test_checkout_fixture"] = session
    return payload