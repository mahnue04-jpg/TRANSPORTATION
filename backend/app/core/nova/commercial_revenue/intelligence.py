"""Commercial intelligence from verified AMICOR catalogs and revenue lanes.

Does not call paid data providers or invent market statistics, competitor
prices, customers, or conversion rates.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.catalog import customer_offers
from app.core.nova.commercial_revenue.government_monitor import government_monitoring_status
from app.core.nova.commercial_revenue.market_discovery import discover_commercial_opportunities
from app.core.nova.commercial_revenue.pipeline import list_pipeline
from app.core.nova.commercial_revenue.revenue_ledger import revenue_lanes
from app.core.nova.moneymaker.discovery import discover_prospects


def _extracted_problems(discovery: dict[str, Any]) -> list[dict[str, Any]]:
    problems = []
    for row in discovery.get("accepted") or []:
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        problems.append(
            {
                "problem": title,
                "source": row.get("source"),
                "source_url": row.get("source_url"),
                "category": row.get("category"),
                "extracted_from_stored_record": True,
                "invented": False,
            }
        )
    return problems[:20]


def _service_matches(discovery: dict[str, Any], offers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    matches = []
    offer_by_category = {}
    for offer in offers:
        category = {
            "moneymaker_website_inspection": "website_assessment",
            "growth_website_audit_49": "website_assessment",
            "growth_monthly_marketing_99": "recurring_service",
            "creative_studio_commercial_49": "small_business_technology",
        }.get(str(offer.get("offer_id")), "private_sector_contract")
        offer_by_category.setdefault(category, offer)
    for lead in discovery.get("buyer_leads") or []:
        offer = offer_by_category.get("website_assessment") or offers[0]
        matches.append(
            {
                "company": lead.get("company"),
                "source": lead.get("source"),
                "source_url": lead.get("source_url"),
                "matched_offer_id": offer.get("offer_id"),
                "matched_offer_name": offer.get("name"),
                "price_cents": offer.get("price_cents"),
                "basis": "existing_first_customer_catalog_match",
                "outreach_sent": False,
            }
        )
    return matches[:25]


def build_commercial_intelligence(db: Session, organization_id: str) -> dict[str, Any]:
    offers = customer_offers()
    discovery = discover_commercial_opportunities(db=db, organization_id=organization_id)
    lanes = revenue_lanes(db, organization_id)
    pipeline = list_pipeline(db, organization_id)
    prospects = discover_prospects(locality="global")
    monitoring = government_monitoring_status()
    public_prices = [
        {
            "offer_id": row["offer_id"],
            "name": row["name"],
            "price_cents": row["price_cents"],
            "billing": row["billing"],
            "source": "amicor_existing_offer_catalog",
        }
        for row in offers
    ]
    actual_cents = int(lanes.get("actual_revenue_cents") or 0)
    verified_outcomes = {
        "actual_revenue_cents": actual_cents,
        "test_revenue_cents": lanes.get("test_revenue_cents", 0),
        "simulated_revenue_cents": lanes.get("simulated_revenue_cents", 0),
        "paying_customer_recorded": actual_cents > 0,
    }
    discovered_count = int(prospects.get("discovered_count") or 0)
    open_follow_ups = int(pipeline.get("open_follow_ups") or 0)
    conversion = {
        "verified_actual_settlements_only": True,
        "actual_revenue_cents": actual_cents,
        "discovered_prospects": discovered_count,
        "pipeline_opportunities": len(pipeline.get("opportunities") or []),
        "conversion_rate": None if actual_cents <= 0 else "requires_owner_verified_customer_count",
        "invented_conversion_rate": False,
    }
    channels = [
        {
            "channel": "inbound_owner_reviewed",
            "automatic_outreach": False,
            "stored_pipeline_count": len(pipeline.get("opportunities") or []),
            "open_follow_ups": open_follow_ups,
            "verified_actual_cents": actual_cents,
        },
        {
            "channel": "existing_website_offer_pages",
            "automatic_outreach": False,
            "pages": [row.get("customer_path") for row in offers],
            "verified_actual_cents": actual_cents,
        },
        {
            "channel": "growth_public_directory",
            "automatic_outreach": False,
            "discovered_count": discovered_count,
            "verified_actual_cents": actual_cents,
        },
    ]
    recommendations = [
        {
            "rank": 1,
            "action": "Offer the disclosed $29 website inspection or $49 website audit to a consented private-sector buyer.",
            "basis": "lowest disclosed catalog price and existing fulfillment path",
            "verified_outcome_required": True,
        },
        {
            "rank": 2,
            "action": "Keep simulated and TEST completions out of actual revenue and past performance.",
            "basis": "verified revenue-lane policy",
            "verified_outcome_required": True,
        },
    ]
    if not verified_outcomes["paying_customer_recorded"]:
        recommendations.append(
            {
                "rank": 3,
                "action": "Do not claim market conversion rates until a verified actual settlement exists.",
                "basis": "no verified paying-customer outcome in this organization",
                "verified_outcome_required": True,
            }
        )
    return {
        "organization_id": organization_id,
        "fabricated": False,
        "paid_data_providers": False,
        "competitor_pricing": {
            "source": "amicor_existing_offer_catalog",
            "external_competitor_prices_collected": False,
            "offers": public_prices,
            "note": "External competitor prices are omitted unless a permitted public source is later verified.",
        },
        "competitor_services": {
            "external_services_collected": False,
            "amicor_services": [row["name"] for row in offers],
            "note": "Competitor service catalogs are not invented.",
        },
        "demand": {
            "source": "existing_growth_and_offer_catalogs",
            "first_customer_opportunities": discovery["first_customer_priority"],
            "accepted_opportunity_count": discovery["accepted_count"],
            "buyer_lead_count": discovery["buyer_lead_count"],
            "invented_demand": False,
        },
        "public_trends": {
            "source": "existing_government_monitoring_status",
            "fetch_performed": bool(monitoring.get("fetch_performed")),
            "paid_api_calls": bool(monitoring.get("paid_api_calls")),
            "monitoring_preserved": bool(monitoring.get("preserved")),
            "invented_trend_statistics": False,
        },
        "business_problems": _extracted_problems(discovery),
        "service_matches": _service_matches(discovery, offers),
        "segments": [
            {"segment": "private_sector_first_customer", "priority": 1},
            {"segment": "small_business_website_assessment", "priority": 1},
            {"segment": "recurring_marketing_support", "priority": 2},
            {"segment": "government_monitoring", "priority": 3, "fetch": False},
        ],
        "acquisition_channels": channels,
        "conversion": conversion,
        "opportunity_ranking": discovery["accepted"],
        "verified_outcomes": verified_outcomes,
        "recommendations": recommendations,
    }
