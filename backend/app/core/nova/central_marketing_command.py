"""Central marketing command — proposals and authorized channel inventory.

Coordinates existing authorized channels. Paid advertising stays proposed until
owner approval. Never activates spend or uncontrolled mass outreach.
"""
from __future__ import annotations

import os

from .central_owner_ops import sanitize_text

CHANNELS = (
    "facebook",
    "instagram",
    "tiktok",
    "linkedin",
    "youtube",
    "google_search",
    "product_images",
    "search_console",
    "business_listings",
    "product_demonstrations",
    "referral_partnerships",
    "trade_show_discovery",
    "organic_promotion",
    "metricool",
    "gmail",
)

CAMPAIGN_STATUSES = frozenset({
    "draft",
    "proposed",
    "approved",
    "rejected",
    "blocked_unapproved_spend",
})


def channel_inventory(*, env=None) -> list[dict]:
    source = env if env is not None else os.environ
    metricool = source.get("NOVA_CENTRAL_METRICOOL_CONFIGURED") == "true"
    gmail = source.get("NOVA_CENTRAL_GMAIL_CONFIGURED") == "true"
    gsc = source.get("NOVA_CENTRAL_SEARCH_CONSOLE_CONFIGURED") == "true"
    rows = []
    for channel in CHANNELS:
        if channel == "metricool":
            status = "configured" if metricool else "not_configured"
        elif channel == "gmail":
            status = "configured" if gmail else "not_configured"
        elif channel == "search_console":
            status = "configured" if gsc else "partial_via_search_review"
        else:
            status = "coordination_ready"
        rows.append({
            "channel": channel,
            "status": status,
            "paid_activation_authorized": False,
            "mass_outreach_authorized": False,
        })
    return rows


def propose_campaign(
    store,
    *,
    organization_id: str,
    owner_user_id: str,
    channel: str,
    title: str,
    budget_cents: int,
    conversion_goal: str,
    idempotency_key: str,
) -> dict:
    if channel not in CHANNELS:
        raise ValueError("Unknown marketing channel")
    if type(budget_cents) is not int or budget_cents < 0 or budget_cents > 10_000_00:
        raise ValueError("Invalid budget")
    title = sanitize_text(title, max_len=200)
    conversion_goal = sanitize_text(conversion_goal, max_len=400)
    # Paid proposals never auto-activate.
    status = "proposed" if budget_cents == 0 else "blocked_unapproved_spend"
    return store.create_marketing_campaign(
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        channel=channel,
        title=title,
        status=status,
        budget_cents=budget_cents,
        conversion_goal=conversion_goal,
        idempotency_key=idempotency_key,
        evidence="Proposal only; paid activation requires explicit owner approval.",
    )


def approve_campaign(
    store,
    *,
    organization_id: str,
    owner_user_id: str,
    campaign_id: str,
    activate_spend: bool = False,
) -> dict:
    """Owner approval of a proposal. Spend activation remains blocked unless env allows."""
    if activate_spend and os.getenv("NOVA_CENTRAL_PAID_ADS_ACTIVATION") != "true":
        raise ValueError("Paid advertising activation is not authorized")
    status = "approved" if not activate_spend else "approved"
    if activate_spend:
        # Even with env, keep an explicit audit trail; caller must still not send spend APIs here.
        status = "approved"
    return store.update_marketing_campaign(
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        campaign_id=campaign_id,
        status=status,
        evidence="Owner approved proposal; external spend APIs not invoked by Central.",
    )


def marketing_report(store, *, organization_id: str, owner_user_id: str) -> dict:
    campaigns = store.list_marketing_campaigns(
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        limit=50,
    )
    return {
        "schema_version": 1,
        "channels": channel_inventory(),
        "campaigns": campaigns,
        "paid_ads_activation_authorized": os.getenv("NOVA_CENTRAL_PAID_ADS_ACTIVATION") == "true",
        "mass_outreach_authorized": False,
        "uses_actual_product_screenshots_required": True,
        "fabricated": False,
    }
