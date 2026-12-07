"""Persist a supervised growth-audit review into the staging execution ledger.

No network fetch, payment write, or publication. The handler must receive
already-scoped, consent-gated package construction inputs from an authenticated
owner service.
"""
from .commerce_growth_audit_report import build_growth_audit_package
from .commerce_growth_dispatch import dispatch


def run_growth_audit_review(
    ledger,
    *,
    scope,
    now,
    site_url,
    pages,
    questions,
    consent_recorded,
    competitor_pages=(),
    offer_costs=None,
    retrieval_enabled=False,
    allowlisted_host=None,
    page_paths=(),
    fetcher=None,
    offer_id="growth_website_audit_49",
    enabled=False,
):
    if not enabled:
        return {
            "status": "DISABLED",
            "network_access_performed": False,
            "publication_authorized": False,
            "billing_authorized": False,
        }

    package_holder = {}

    def handler():
        package = build_growth_audit_package(
            site_url=site_url,
            pages=pages,
            questions=questions,
            now=now,
            consent_recorded=consent_recorded,
            competitor_pages=competitor_pages,
            offer_costs=offer_costs,
            page_paths=page_paths,
            allowlisted_host=allowlisted_host,
            retrieval_enabled=retrieval_enabled,
            fetcher=fetcher,
            offer_id=offer_id,
        )
        if package.get("status") != "OWNER_REVIEW":
            return {"observed": 1, "qualified": 0, "held": 1, "errors": 1}
        package_holder["package"] = package
        # Aggregate-only ledger summary: never store HTML or article bodies.
        pages_observed = len(package["audit"]["pages"])
        held = pages_observed  # held for owner review; not customer-delivered
        return {
            "observed": pages_observed,
            "qualified": 0,
            "held": held,
            "errors": 0,
        }

    result = dispatch(
        ledger,
        scope=scope,
        job="growth_audit_review",
        now=now,
        handler=handler,
    )
    payload = {
        **result,
        "source_mode": "supplied_unverified",
        "publication_authorized": False,
        "billing_authorized": False,
        "customer_delivery_authorized": False,
    }
    if result.get("status") == "SUCCEEDED" and "package" in package_holder:
        package = package_holder["package"]
        payload["owner_review_package"] = {
            "status": package["status"],
            "site_url": package["site_url"],
            "offer_id": package.get("offer_id"),
            "retrieval_status": package.get("retrieval", {}).get("status"),
            "fix_count": len(package["audit"]["prioritized_fixes"]),
            "brief_count": len(package["audit"]["article_briefs"]),
            "calendar_days": len(package["audit"]["calendar"]),
            "seo_pages_reviewed": (
                package.get("seo_report", {}) or {}
            ).get("pages_reviewed"),
            "competitor_count": (
                len(package["competitor_intelligence"]["competitors"])
                if package.get("competitor_intelligence")
                else 0
            ),
            "offers_prepared": bool(package.get("service_offers")),
            "markdown_bytes": len(package["markdown_report"].encode("utf-8")),
        }
    return payload
