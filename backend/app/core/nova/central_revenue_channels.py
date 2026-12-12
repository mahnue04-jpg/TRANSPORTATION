"""Revenue Division channel inventory for Growth, Work & Revenue, Operations, and marketing.

Reports honest connection status for Metricool, Gmail and authorized Google services.
Never activates uncontrolled outreach, paid ads, or production submissions.
"""
from __future__ import annotations

import os

from .central_agent_registry import AGENT_REGISTRY
from .central_marketing_command import channel_inventory


def revenue_division_connections(*, env=None) -> dict:
    source = env if env is not None else os.environ
    agents = []
    for key in (
        "nova-growth-agent",
        "work-revenue",
        "nova-operations-agent",
        "commerce-intelligence",
        "search-intelligence",
        "ai-receptionist",
    ):
        meta = AGENT_REGISTRY[key]
        agents.append({
            "agent_id": key,
            "name": meta["name"],
            "connection": meta["connection"],
            "capabilities": list(meta["capabilities"]),
            "external_submission_authorized": False,
            "notes": meta["notes"],
        })
    metricool = source.get("NOVA_CENTRAL_METRICOOL_CONFIGURED") == "true"
    gmail = source.get("NOVA_CENTRAL_GMAIL_CONFIGURED") == "true"
    gsc = source.get("NOVA_CENTRAL_SEARCH_CONSOLE_CONFIGURED") == "true"
    google_business = source.get("NOVA_CENTRAL_GOOGLE_BUSINESS_CONFIGURED") == "true"
    return {
        "schema_version": 1,
        "division": "revenue_acquisition",
        "simultaneous_with_development": True,
        "agents": agents,
        "channels": {
            "metricool": {
                "configured": metricool,
                "paid_activation_authorized": False,
                "mass_outreach_authorized": False,
            },
            "gmail": {
                "configured": gmail,
                "approved_communication_only": True,
                "mass_outreach_authorized": False,
            },
            "google_search_console": {
                "configured": gsc,
                "product_visibility_prepare_only": True,
            },
            "google_business_listings": {
                "configured": google_business,
                "eligible_listings_only": True,
            },
            "marketing_inventory": channel_inventory(env=source),
        },
        "work_revenue_scheduler": {
            "cron_id": source.get("NOVA_WORK_REVENUE_CRON_ID", "crn-dca5uqek1f9s738t13p0"),
            "staging_database": source.get(
                "NOVA_WORK_REVENUE_STAGING_DB", "dpg-dca5ubuk1f9s738svo2g-a"
            ),
            "new_scheduler_created": False,
            "new_database_created": False,
        },
        "priorities": [
            "customer_acquisition",
            "product_promotion",
            "qualified_buyer_discovery",
            "google_product_visibility",
            "proposals",
            "customer_fulfillment",
        ],
        "uncontrolled_outreach_authorized": False,
        "unapproved_advertising_authorized": False,
        "production_external_submission_authorized": False,
        "creative_studio_live_payments_authorized": False,
        "fabricated": False,
    }
