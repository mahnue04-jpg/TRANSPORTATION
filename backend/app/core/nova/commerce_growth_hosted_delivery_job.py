"""Ledger job for hosted audit delivery prepare packages.

Records aggregate-only counts for NCI visibility. Never emails customers,
authorizes LIVE Stripe, or submits paid Creative generation.
"""
from .commerce_growth_dispatch import dispatch
from .commerce_growth_hosted_delivery import prepare_hosted_audit_delivery_package


def run_growth_hosted_audit_delivery(
    ledger,
    *,
    scope,
    now,
    offer_id,
    seo_report=None,
    marketing_calendar=None,
    article_briefs=None,
    private_grant_count=0,
    dashboard_summary=None,
    creative_bridge=None,
    customer_report=None,
    profitability_evidence=None,
    enabled=False,
):
    if not enabled:
        return {
            "status": "DISABLED",
            "paid_generation_authorized": False,
            "customer_outreach_authorized": False,
            "billing_authorized": False,
            "email_blast_authorized": False,
        }

    package_holder = {}

    def handler():
        package = prepare_hosted_audit_delivery_package(
            now=now,
            offer_id=offer_id,
            seo_report=seo_report,
            marketing_calendar=marketing_calendar,
            article_briefs=article_briefs,
            private_grant_count=private_grant_count,
            dashboard_summary=dashboard_summary,
            creative_bridge=creative_bridge,
            customer_report=customer_report,
            profitability_evidence=profitability_evidence,
        )
        package_holder["package"] = package
        if package.get("status") != "READY_FOR_OWNER_DELIVERY_REVIEW":
            return {"observed": 1, "qualified": 0, "held": 0, "errors": 1}
        return {"observed": 1, "qualified": 0, "held": 1, "errors": 0}

    result = dispatch(
        ledger,
        scope=scope,
        job="growth_hosted_audit_delivery",
        now=now,
        handler=handler,
    )
    payload = {
        **result,
        "source_mode": "hosted_audit_delivery_prepare",
        "paid_generation_authorized": False,
        "customer_outreach_authorized": False,
        "billing_authorized": False,
        "email_blast_authorized": False,
        "stripe_live_authorized": False,
    }
    if result.get("status") == "SUCCEEDED" and "package" in package_holder:
        package = package_holder["package"]
        payload["hosted_delivery_package"] = {
            "status": package["status"],
            "offer_id": package["offer_id"],
            "seo_report_present": package["seo_report_present"],
            "marketing_calendar_count": package["marketing_calendar_count"],
            "article_brief_count": package["article_brief_count"],
            "private_delivery_grant_count": package["private_delivery_grant_count"],
            "creative_bridge_ready": package["creative_bridge_ready"],
            "nci_lane": package.get("nci_summary", {}).get("lane"),
        }
    return payload
