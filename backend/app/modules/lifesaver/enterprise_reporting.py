"""Offline aggregate bridge; no patient records, network or credentials."""
from .unified_preview import fictional_preview

def fictional_enterprise_report():
    preview = fictional_preview()
    aggregate = preview["enterprise_preview"]
    if (preview["simulation"] is not True or preview["release_stop"] is not True
        or aggregate["simulation"] is not True or aggregate["release_stop"] is not True
        or aggregate["external_connected"] is not False
        or aggregate["outreach_enabled"] is not False
        or type(aggregate["actual_revenue_cents"]) is not int
        or aggregate["actual_revenue_cents"] != 0):
        raise ValueError("Unsafe fictional workflow")
    # Match existing Enterprise owner_panel schema exactly.
    # No configured customer or subscription is implied by a fictional workflow.
    return {"product": "amicor-health", "simulation": True, "release_stop": True,
            "configured_clinics": 0, "active_subscriptions": 0,
            "simulated_monthly_cents": 0, "simulated_invoice_cents": 0,
            "actual_revenue_cents": 0, "outreach_enabled": False,
            "external_connected": False}
