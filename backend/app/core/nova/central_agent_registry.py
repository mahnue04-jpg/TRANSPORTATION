"""Honest registry of Nova agent connection status for Central Intelligence.

Connected means a supported worker/API surface exists that Central can call for
prepare-only or read-only coordination. Display-only cards stay disconnected.
Never claims control of Cursor or unauthenticated external agents.
"""
from __future__ import annotations

import os

DIVISIONS = frozenset({"revenue_acquisition", "product_development"})

# product_id / agent key → division + connection classification
AGENT_REGISTRY = {
    "nova-growth-agent": {
        "name": "Growth Agent",
        "division": "revenue_acquisition",
        "connection": "partial_api",
        "capabilities": (
            "lead_discovery_prepare",
            "qualification_review",
            "approved_outreach_prepare",
            "follow_up_prepare",
            "appointment_prepare",
            "website_audit",
        ),
        "external_submission_default": False,
        "notes": "Commerce Growth jobs and Growth owner APIs; outreach stays owner-gated.",
    },
    "work-revenue": {
        "name": "Work & Revenue",
        "division": "revenue_acquisition",
        "connection": "connected_api",
        "capabilities": (
            "two_hour_scheduler_evidence",
            "opportunity_tracking",
            "owner_facts",
            "application_lifecycle",
        ),
        "external_submission_default": False,
        "notes": "Existing independent two-hour scheduler; Central reads evidence and posts assignments only.",
    },
    "nova-operations-agent": {
        "name": "Operations Agent",
        "division": "revenue_acquisition",
        "connection": "partial_api",
        "capabilities": (
            "paid_task_prepare",
            "onboarding_prepare",
            "fulfillment_assignment",
            "quality_review_prepare",
        ),
        "external_submission_default": False,
        "notes": "Fulfillment assignments and handoff contracts; live customer delivery requires acceptance evidence.",
    },
    "nova-creative-studio": {
        "name": "Creative Studio",
        "division": "product_development",
        "connection": "partial_api",
        "capabilities": (
            "development_assignment",
            "marketing_asset_prepare",
            "production_progress",
            "quality_inspection_prepare",
            "cost_record",
        ),
        "external_submission_default": False,
        "notes": "Studio APIs for gated planning; customer payments for unfinished media stay disabled.",
    },
    "ai-receptionist": {
        "name": "AI Receptionist",
        "division": "revenue_acquisition",
        "connection": "partial_api",
        "capabilities": (
            "intake_prepare",
            "inquiry_routing",
            "appointment_request_prepare",
            "approved_communication_prepare",
        ),
        "external_submission_default": False,
        "notes": "Intake/simulator surfaces; live calling remains closed.",
    },
    "commerce-intelligence": {
        "name": "Commerce Intelligence",
        "division": "revenue_acquisition",
        "connection": "connected_api",
        "capabilities": (
            "checkout_read",
            "payment_read",
            "order_read",
            "subscription_read",
            "refund_read",
            "fulfillment_read",
        ),
        "external_submission_default": False,
        "notes": "Stripe restricted snapshot + growth ledger; TEST and LIVE stay separated.",
    },
    "search-intelligence": {
        "name": "Search Intelligence",
        "division": "revenue_acquisition",
        "connection": "partial_api",
        "capabilities": (
            "search_review",
            "indexing_observation",
            "competitor_research_prepare",
        ),
        "external_submission_default": False,
        "notes": "Search review jobs when authorized; never fabricates rankings.",
    },
    "central-intelligence": {
        "name": "Central Intelligence",
        "division": "product_development",
        "connection": "connected_api",
        "capabilities": (
            "objective_planning",
            "assignment_dispatch_prepare",
            "execution_monitoring",
            "progress_reporting",
        ),
        "external_submission_default": False,
        "notes": "Enterprise headquarters coordination engine.",
    },
    "financial-intelligence": {
        "name": "Financial Intelligence",
        "division": "product_development",
        "connection": "partial_api",
        "capabilities": (
            "verified_revenue_read",
            "expense_record",
            "profit_estimate_prepare",
            "operating_cost_record",
        ),
        "external_submission_default": False,
        "notes": "Uses verified Stripe/ledger evidence only; VoiceLedger private offline records stay unauthorized.",
    },
}


def connection_class(agent_key: str) -> str:
    row = AGENT_REGISTRY.get(agent_key)
    return row["connection"] if row else "disconnected"


def build_agent_connection_report(*, env=None) -> dict:
    """Return connected vs disconnected agents without fabricating live control."""
    source = env if env is not None else os.environ
    dispatch_enabled = source.get("NOVA_CENTRAL_DISPATCH_ENABLED") == "true"
    connected = []
    disconnected = []
    for key, meta in AGENT_REGISTRY.items():
        entry = {
            "agent_id": key,
            "name": meta["name"],
            "division": meta["division"],
            "connection": meta["connection"],
            "capabilities": list(meta["capabilities"]),
            "external_submission_authorized": False,
            "central_dispatch_enabled": dispatch_enabled and meta["connection"] in {
                "connected_api", "partial_api",
            },
            "notes": meta["notes"],
        }
        if meta["connection"] in {"connected_api", "partial_api"}:
            connected.append(entry)
        else:
            disconnected.append(entry)
    # Honest extras that are display-only in the UID catalog
    for display_only in (
        ("wealth-intelligence", "Wealth Intelligence"),
        ("global-visibility", "Global Visibility"),
        ("nova-snap", "Nova Snap"),
        ("nova-casting", "Nova Casting"),
        ("ask-nova", "Ask Nova"),
    ):
        disconnected.append({
            "agent_id": display_only[0],
            "name": display_only[1],
            "division": None,
            "connection": "display_only",
            "capabilities": [],
            "external_submission_authorized": False,
            "central_dispatch_enabled": False,
            "notes": "Catalog or planned surface; no Central execution interface.",
        })
    return {
        "schema_version": 1,
        "dispatch_authorized": dispatch_enabled,
        "cursor_control_claimed": False,
        "external_agent_control_claimed": False,
        "connected_agents": connected,
        "disconnected_agents": disconnected,
        "connected_count": len(connected),
        "disconnected_count": len(disconnected),
    }


def agent_for_product(product_id: str) -> str | None:
    if product_id in AGENT_REGISTRY:
        return product_id
    return None


def division_for_product(product_id: str) -> str | None:
    row = AGENT_REGISTRY.get(product_id)
    return row["division"] if row else None
