"""Owner-facing staging summary for customer acceptance of growth audits.

Honest/unverified labels only. No production claims, live billing, or messaging.
Suitable as a staging UI/API payload for customer-acceptance rehearsals.
"""
from datetime import timezone

from .commerce_growth_service_offers import AUDIT_ONE_TIME_MINOR, MONTHLY_MARKETING_MINOR


def _label(status):
    if status in {None, "", "UNAVAILABLE"}:
        return "UNAVAILABLE"
    return "RECORDED_UNVERIFIED"


def build_customer_dashboard_summary(
    *,
    authorized_scope,
    now,
    intake_row=None,
    review_package=None,
    review_tasks=(),
    private_grants=(),
    customer_report=None,
    central_summary=None,
    creative_bridge=None,
):
    if not isinstance(authorized_scope, str) or not authorized_scope.strip():
        raise ValueError("Authenticated scope required")
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")

    intake_status = None
    offer_id = None
    request_id = None
    site_url = None
    if intake_row is not None:
        if not isinstance(intake_row, dict):
            raise ValueError("Invalid intake row")
        intake_status = intake_row.get("status")
        request = intake_row.get("request") or {}
        offer_id = request.get("offer_id")
        request_id = intake_row.get("request_id") or request.get("request_id")
        site_url = request.get("site_url")

    review_status = None
    calendar_open = 0
    calendar_completed = 0
    if review_package is not None:
        if not isinstance(review_package, dict):
            raise ValueError("Invalid review package")
        review_status = review_package.get("status")
        offer_id = offer_id or review_package.get("offer_id")
    for task in review_tasks or ():
        if not isinstance(task, dict):
            raise ValueError("Invalid review task")
        if task.get("task_type") != "CALENDAR_DAY":
            continue
        if task.get("status") in {"COMPLETED", "APPROVED"}:
            calendar_completed += 1
        elif task.get("status") in {"OPEN", "IN_REVIEW"}:
            calendar_open += 1

    grant_count = len(tuple(private_grants or ()))
    export_ready = bool(
        isinstance(customer_report, dict)
        and customer_report.get("status") == "CUSTOMER_EXPORT_READY"
    )

    proposed_price = None
    if offer_id == "growth_website_audit_49":
        proposed_price = AUDIT_ONE_TIME_MINOR
    elif offer_id == "growth_monthly_marketing_99":
        proposed_price = MONTHLY_MARKETING_MINOR

    central_labels = {}
    commercial_readiness = None
    bridge_status = "UNAVAILABLE"
    if central_summary is not None:
        if not isinstance(central_summary, dict):
            raise ValueError("Invalid central summary")
        central_labels = {
            "growth_audit_intake_status": central_summary.get(
                "growth_audit_intake_status", "UNAVAILABLE"
            ),
            "growth_audit_delivery_status": central_summary.get(
                "growth_audit_delivery_status", "UNAVAILABLE"
            ),
            "growth_creative_bridge_status": central_summary.get(
                "growth_creative_bridge_status",
                central_summary.get("bridge_status", "UNAVAILABLE"),
            ),
            "commercial_results_independently_verified": False,
        }
        commercial_readiness = central_summary.get("commercial_readiness")
        bridge_status = central_labels["growth_creative_bridge_status"]

    bridge_ready = bool(
        isinstance(creative_bridge, dict)
        and creative_bridge.get("status") == "READY_FOR_CREATIVE_OWNER_REVIEW"
    )
    if bridge_ready:
        bridge_status = "RECORDED_UNVERIFIED"

    seo_pages = None
    brief_count = 0
    if isinstance(customer_report, dict):
        seo = customer_report.get("seo_report") or {}
        if isinstance(seo, dict):
            seo_pages = seo.get("pages_reviewed")
        briefs = customer_report.get("article_briefs") or ()
        brief_count = len(briefs) if isinstance(briefs, (tuple, list)) else 0

    stages = [
        {
            "stage": "intake",
            "label": _label(intake_status),
            "raw_status": intake_status or "UNAVAILABLE",
        },
        {
            "stage": "owner_review",
            "label": _label(review_status),
            "raw_status": review_status or "UNAVAILABLE",
        },
        {
            "stage": "customer_export",
            "label": "RECORDED_UNVERIFIED" if export_ready else "UNAVAILABLE",
            "raw_status": "CUSTOMER_EXPORT_READY" if export_ready else "UNAVAILABLE",
        },
        {
            "stage": "private_delivery",
            "label": "RECORDED_UNVERIFIED" if grant_count else "UNAVAILABLE",
            "raw_status": "PRIVATE_GRANT_RECORDED" if grant_count else "UNAVAILABLE",
        },
        {
            "stage": "creative_bridge",
            "label": _label(bridge_status if bridge_ready or bridge_status != "UNAVAILABLE" else None),
            "raw_status": (
                "READY_FOR_CREATIVE_OWNER_REVIEW"
                if bridge_ready
                else (bridge_status or "UNAVAILABLE")
            ),
        },
    ]

    return {
        "schema_version": 1,
        "dashboard_type": "growth_customer_acceptance_staging",
        "authorized_scope": authorized_scope,
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "request_id": request_id,
        "offer_id": offer_id,
        "proposed_price_minor": proposed_price,
        "site_url": site_url,
        "stages": stages,
        "calendar_tasks_open": calendar_open,
        "calendar_tasks_completed": calendar_completed,
        "private_delivery_grant_count": grant_count,
        "seo_pages_reviewed": seo_pages,
        "article_brief_count": brief_count,
        "creative_bridge_status": bridge_status if bridge_ready else _label(bridge_status),
        "central_labels": central_labels,
        "commercial_readiness": commercial_readiness,
        "mode": "read_only_staging",
        "source_mode": "recorded_unverified",
        "independently_verified": False,
        "production_ready": False,
        "live_activity_verified": False,
        "payment_verification_performed": False,
        "billing_authorized": False,
        "stripe_live_authorized": False,
        "email_blast_authorized": False,
        "customer_outreach_authorized": False,
        "publication_authorized": False,
        "paid_generation_authorized": False,
        "note": (
            "Staging customer-acceptance dashboard only. Counts and statuses "
            "are recorded/unverified and must not be presented as live metrics."
        ),
    }
