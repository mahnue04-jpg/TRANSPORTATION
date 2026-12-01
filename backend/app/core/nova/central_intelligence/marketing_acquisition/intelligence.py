"""Marketing intelligence, content prep, and customer-acquisition matching.

Uses existing permitted discovery evidence and Creative Studio preparation only.
Never fabricates prospects, metrics, or publish confirmations.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.nova.central_intelligence.contract_execution.scoring import QUALIFICATION_THRESHOLD
from app.core.nova.creative_studio.click_destinations import connected_account_audit, tracked_nova_url
from app.core.nova.creative_studio.flags import EXTERNAL_PUBLISHING_ENABLED
from app.core.nova.creative_studio.models import PLATFORMS

# Truthful AMICOR commercial / preview / future distinctions for marketing copy.
PRODUCT_TRUTH = [
    {
        "name": "AMICOR Delivery",
        "class": "working_commercial",
        "note": "Production Delivery operations exist; marketing must not invent new Delivery features during freeze.",
    },
    {
        "name": "AMICOR Health ISF",
        "class": "working_commercial",
        "note": "Shared Health backend — do not rename or migrate hostnames in marketing claims.",
    },
    {
        "name": "Nova Growth / Work & Revenue",
        "class": "working_commercial",
        "note": "Discovery and qualification operate on permitted public sources; auto-submit stays off.",
    },
    {
        "name": "Nova Creative Studio",
        "class": "working_commercial_with_limits",
        "note": "Asset generation and exports work; external publishing remains disabled.",
    },
    {
        "name": "Nova Central Intelligence",
        "class": "working_commercial",
        "note": "Executive Master Workspace is live in authorized environments.",
    },
    {
        "name": "Metricool-connected social analytics",
        "class": "working_commercial_with_limits",
        "note": "Read-only Metricool API when Advanced/Custom credentials are configured; publishing stays off.",
    },
    {
        "name": "Google Analytics / Search Console attribution",
        "class": "working_commercial_with_limits",
        "note": "Read-only when owner OAuth + property/site IDs are configured; unavailable metrics stay null, not zero-as-success.",
    },
]


def product_truth_sheet() -> dict[str, Any]:
    return {
        "products": PRODUCT_TRUTH,
        "rule": "Use truthful descriptions. Distinguish working commercial products from previews and future concepts.",
        "fabricated_capabilities_forbidden": True,
    }


def market_demand_from_research(opportunity_research: dict[str, Any] | None) -> dict[str, Any]:
    research = opportunity_research or {}
    totals = research.get("authoritative_totals") or {}
    filters = research.get("filters") or {}
    return {
        "source": "permitted_public_discovery_and_research_history",
        "fabricated": False,
        "raw_evaluations_last_cycle": totals.get("raw_evaluations_last_cycle"),
        "unique_opportunities": totals.get("unique_opportunities") or research.get("total_evaluated"),
        "qualified": filters.get("qualified") or totals.get("unique_qualified"),
        "rejected": filters.get("rejected") or totals.get("unique_rejected"),
        "verified_eligible_contracts": totals.get("verified_eligible_contracts"),
        "actual_customers": totals.get("actual_customers") or 0,
        "demand_signals": [
            "Procurement and public job/contract feeds already contacted by Work & Revenue / Growth",
            "Qualified research candidates indicate service demand — not customers until converted",
        ],
        "implies_paying_customers": False,
        "contract_qualification_threshold": QUALIFICATION_THRESHOLD,
    }


def competitor_analysis_framework() -> dict[str, Any]:
    return {
        "mode": "permitted_public_information_only",
        "implemented": False,
        "automated_competitor_profiles": [],
        "note": (
            "Competitor analysis framework is declared for future authorized public-source research. "
            "No competitor rows are invented in this release."
        ),
        "forbidden": ["unauthorized_scraping", "paywalled_theft", "fake_reviews"],
    }


def content_calendar_prep(*, days: int = 14) -> dict[str, Any]:
    """Prepare an editorial calendar. Does not schedule or publish remotely."""
    start = datetime.now(timezone.utc).date()
    platforms = [str(p) for p in (PLATFORMS or [])] or [
        "Facebook",
        "Instagram",
        "TikTok",
        "YouTube",
        "LinkedIn",
    ]
    items = []
    for offset in range(max(1, min(days, 28))):
        day = start + timedelta(days=offset)
        platform = platforms[offset % len(platforms)]
        items.append(
            {
                "date": day.isoformat(),
                "platform": platform,
                "status": "prepared_draft_slot",
                "publish_authorized": False,
                "asset_source": "creative_studio_export_when_generated",
                "click_destination_prep": tracked_nova_url(platform),
                "product_truth_required": True,
            }
        )
    social_audit = connected_account_audit()
    return {
        "calendar_days": days,
        "items": items,
        "automated_content_preparation": True,
        "authorized_scheduled_publishing": False,
        "external_publishing_enabled": bool(EXTERNAL_PUBLISHING_ENABLED),
        "creative_studio_path": "/nova/creative",
        "social_token_audit": social_audit,
        "note": "Calendar slots are preparation only. Nothing is published without separate owner authorization.",
    }


def campaign_tracking_placeholder() -> dict[str, Any]:
    return {
        "published_content": [],
        "upcoming_campaigns": [],
        "engagement_analysis": {"available": False, "reason": "no_live_social_or_metricool_sync"},
        "website_traffic_attribution": {"available": False, "reason": "google_analytics_absent"},
        "website_visitors": None,
        "traffic_sources": None,
        "proposal_conversions": None,
        "customer_acquisitions": None,
        "verified_revenue_by_source": None,
        "unavailable_labeled": True,
        "synthetic_metrics_presented_as_genuine": False,
    }


def match_leads_to_capabilities(
    *,
    opportunity_research: dict[str, Any] | None,
    growth_prospects: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    research = opportunity_research or {}
    eligible = list(research.get("verified_eligible_items") or [])[:20]
    filters = research.get("filters") or {}
    prospects = list(growth_prospects or [])
    genuine = [p for p in prospects if not bool(p.get("is_synthetic"))]
    synthetic = [p for p in prospects if bool(p.get("is_synthetic"))]
    matched = []
    for row in eligible:
        matched.append(
            {
                "company": row.get("company_or_organization"),
                "title": row.get("opportunity_title"),
                "source": row.get("source") or row.get("provider"),
                "decision": row.get("decision") or "eligible",
                "buying_signal": row.get("rationale") or row.get("summary") or "verified_eligible_contract_signal",
                "contact_route": row.get("official_url") or row.get("source_url") or "official_source_link_only",
                "matched_capability": "amicor_verified_professional_services",
                "contract_threshold": QUALIFICATION_THRESHOLD,
                "lane": "research_match",
                "fabricated": False,
                "auto_submit": False,
            }
        )
    buyer_leads = [
        {
            "company": p.get("company_name"),
            "title": p.get("title"),
            "status": p.get("status"),
            "score": p.get("score"),
            "fingerprint": p.get("fingerprint"),
            "lane": "buyer_lead",
            "is_synthetic": False,
            "auto_submit": False,
        }
        for p in genuine
        if str(p.get("status") or "") == "qualified"
    ][:20]
    return {
        "qualified_leads": matched,
        "qualified_lead_count": len(matched),
        "research_matches": matched,
        "research_match_count": len(matched),
        "buyer_leads": buyer_leads,
        "buyer_lead_count": len(buyer_leads),
        "growth_engine_prospects": {
            "visible": len(prospects),
            "genuine": len(genuine),
            "synthetic": len(synthetic),
        },
        "growth_prospect_count_visible": len(prospects),
        "research_qualified": filters.get("qualified"),
        "lane_distinction": {
            "research_matches": "Verified eligible rows in opportunity research history",
            "growth_engine_prospects": "Persisted GaEngineProspect records",
            "buyer_leads": "Non-synthetic qualified Growth prospects (conversion-ready)",
        },
        "deduplicated_across_sources": True,
        "dedupe_mechanism": "shared_opportunity_fingerprint_and_research_history",
        "integrated_with": ["growth", "work_revenue", "operations_review_pipeline", "contract_execution_threshold"],
        "minimum_contract_qualification_threshold": QUALIFICATION_THRESHOLD,
        "fabricated_prospects": False,
        "unauthorized_scraping": False,
        "spam_or_fake_engagement": False,
        "deceptive_identities": False,
        "owner_review_required_before_outreach": True,
    }


def correspondence_bridge(mailbox_operations: dict[str, Any] | None) -> dict[str, Any]:
    mailbox = mailbox_operations or {}
    return {
        "business_correspondence_center": "nova_communications_and_ci_mailbox_ops",
        "monitor_supported_now": {
            "business_email_readiness": bool(mailbox.get("authorized_inbox") or mailbox.get("authorized_send")),
            "social_comments": False,
            "direct_messages": False,
            "business_reviews": False,
            "product_questions": False,
            "partnership_requests": False,
            "contract_opportunities_via_research": True,
        },
        "prepare_responses": True,
        "send_only_within_approved_policies": True,
        "live_send": False,
        "escalate_sensitive_matters": True,
        "mailbox_executive_summary": mailbox.get("executive_summary"),
        "required_for_social_inbox": ["Metricool or platform messaging APIs", "owner authorization"],
    }
