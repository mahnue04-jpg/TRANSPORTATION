"""Ledger job for Growth→Creative bridge prepare packages.

Records aggregate-only counts. Never stores brief bodies in the ledger and
never authorizes paid Creative generation or outreach.
"""
from .commerce_growth_creative_bridge import prepare_creative_commercial_brief_request
from .commerce_growth_dispatch import dispatch


def run_growth_creative_bridge(
    ledger,
    *,
    scope,
    now,
    approved_strategy,
    owner_approved,
    enabled=False,
    brand_name="AMICOR",
    duration_target=30,
):
    if not enabled:
        return {
            "status": "DISABLED",
            "paid_generation_authorized": False,
            "provider_submission_authorized": False,
            "customer_outreach_authorized": False,
            "publication_authorized": False,
            "billing_authorized": False,
        }
    if owner_approved is not True:
        raise ValueError("Owner approval required")

    package_holder = {}

    def handler():
        package = prepare_creative_commercial_brief_request(
            approved_strategy=approved_strategy,
            now=now,
            owner_approved=True,
            brand_name=brand_name,
            duration_target=duration_target,
            include_nci_summary=True,
        )
        if package.get("status") != "READY_FOR_CREATIVE_OWNER_REVIEW":
            return {"observed": 1, "qualified": 0, "held": 0, "errors": 1}
        package_holder["package"] = package
        # One bridge package observed and held for Creative owner review.
        return {"observed": 1, "qualified": 0, "held": 1, "errors": 0}

    result = dispatch(
        ledger,
        scope=scope,
        job="growth_creative_bridge",
        now=now,
        handler=handler,
    )
    payload = {
        **result,
        "source_mode": "approved_growth_strategy",
        "paid_generation_authorized": False,
        "provider_submission_authorized": False,
        "customer_outreach_authorized": False,
        "publication_authorized": False,
        "billing_authorized": False,
        "stripe_live_authorized": False,
    }
    if result.get("status") == "SUCCEEDED" and "package" in package_holder:
        package = package_holder["package"]
        payload["bridge_package"] = {
            "status": package["status"],
            "offer_id": package["source"]["offer_id"],
            "site_url": package["source"]["site_url"],
            "brief_topic": package["creative_brief_request"]["topic"][:180],
            "storyboard_hint_count": len(package["storyboard_hints"]),
            "duration_target": package["creative_brief_request"]["duration_target"],
            "nci_bridge_status": package.get("nci_summary", {}).get("bridge_status"),
        }
    return payload
