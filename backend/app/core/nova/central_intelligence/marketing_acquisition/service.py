"""Marketing & Customer Acquisition snapshot for the Master Workspace."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.contract_execution.scoring import QUALIFICATION_THRESHOLD
from app.core.nova.central_intelligence.marketing_acquisition.connectors import audit_all_connectors
from app.core.nova.central_intelligence.marketing_acquisition.drive_taxonomy import drive_organization_plan
from app.core.nova.central_intelligence.marketing_acquisition.intelligence import (
    campaign_tracking_placeholder,
    competitor_analysis_framework,
    content_calendar_prep,
    correspondence_bridge,
    market_demand_from_research,
    match_leads_to_capabilities,
    product_truth_sheet,
)
from app.core.nova.central_intelligence.marketing_acquisition.schedules import (
    next_marketing_window_label,
    run_marketing_sync_tick as _run_tick,
)
from app.core.nova.growth_agent.models import GaEngineRun


def _latest_marketing_run(db: Session | None, organization_id: str) -> dict[str, Any] | None:
    if db is None or not organization_id:
        return None
    try:
        rows = (
            db.query(GaEngineRun)
            .filter(
                GaEngineRun.organization_id == organization_id,
                GaEngineRun.window_key.like("mkt-sync:%"),
            )
            .order_by(GaEngineRun.updated_at.desc())
            .limit(5)
            .all()
        )
    except Exception:
        return None
    for row in rows:
        if row.status == "completed" and isinstance(row.result_json, dict) and row.result_json:
            return {
                "window_key": row.window_key,
                "status": row.status,
                "updated_at_utc": row.updated_at.isoformat() if row.updated_at else None,
                "result": row.result_json,
            }
    return None


def marketing_acquisition_snapshot(
    *,
    organization_id: str,
    opportunity_research: dict[str, Any] | None = None,
    mailbox_operations: dict[str, Any] | None = None,
    growth_prospects: list[dict[str, Any]] | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    connectors = audit_all_connectors()
    demand = market_demand_from_research(opportunity_research)
    calendar = content_calendar_prep(days=14)
    campaigns = campaign_tracking_placeholder()
    leads = match_leads_to_capabilities(
        opportunity_research=opportunity_research,
        growth_prospects=growth_prospects,
    )
    drive = drive_organization_plan()
    correspondence = correspondence_bridge(mailbox_operations)
    last_sync = _latest_marketing_run(db, organization_id)
    failures = [
        f"{row.get('platform')}: {row.get('status')}"
        for row in (connectors.get("missing_or_incomplete") or [])
        if row.get("status") == "absent"
    ]
    return {
        "available": True,
        "title": "Marketing and Customer Acquisition",
        "mode": "preparation_and_gated_background_ops",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "organization_id": organization_id,
        "browser_required": False,
        "external_publishing_enabled": False,
        "authorized_scheduled_publishing": False,
        "live_email": False,
        "charge": False,
        "auto_submit": False,
        "fabricated_metrics_forbidden": True,
        "contract_qualification_threshold": QUALIFICATION_THRESHOLD,
        "connected_social_accounts": connectors.get("social") or [],
        "google_ecosystem": connectors.get("google") or [],
        "connector_health": {
            "audited_count": connectors.get("audited_count"),
            "hosted_runtime_ready_count": connectors.get("connected_count"),
            "metricool_integrated": False,
            "chatgpt_plugin_transferable": False,
            "permissions": "token_presence_audit_only_until_publish_authorized",
        },
        "last_successful_synchronization": last_sync,
        "next_scheduled_operation": (last_sync or {}).get("result", {}).get("next_scheduled_operation")
        or next_marketing_window_label(),
        "market_demand_research": demand,
        "product_marketing_strategies": product_truth_sheet(),
        "competitor_analysis": competitor_analysis_framework(),
        "content_calendars": calendar,
        "creative_studio": {
            "path": "/nova/creative",
            "asset_generation": True,
            "export_packages": True,
            "publish": False,
        },
        "campaign_tracking": campaigns,
        "published_content": campaigns.get("published_content") or [],
        "upcoming_campaigns": calendar.get("items")[:5],
        "incoming_inquiries": correspondence,
        "qualified_leads": leads,
        "website_visitors": None,
        "traffic_sources": None,
        "proposal_conversions": None,
        "customer_acquisitions": demand.get("actual_customers"),
        "verified_revenue_by_source": None,
        "unavailable_metrics": [
            "website_visitors",
            "traffic_sources",
            "proposal_conversions",
            "verified_revenue_by_source",
            "social_engagement",
        ],
        "google_drive_document_intelligence": drive,
        "failures": failures,
        "required_owner_actions": connectors.get("owner_actions") or [],
        "operating_costs": {
            "new_expenses_in_this_release": 0,
            "potential_future_costs": [
                "Metricool subscription (if chosen)",
                "Google Maps Platform (if Places keys enabled)",
                "Paid social boosts (explicitly blocked until approved)",
                "Google Workspace / API quota overages",
            ],
            "paid_services_activated": False,
        },
        "missing_credentials": connectors.get("missing_or_incomplete") or [],
        "platform_limitations": [
            "Metricool not integrated",
            "Direct social publish APIs not called",
            "GA4 / Search Console / Maps / GBP API absent",
            "Drive taxonomy ready but import API absent",
            "Social inbox monitoring not available without platform messaging APIs",
        ],
        "deployment_requirements": [
            "Owner-approved production SHA pin on Growth/CI service",
            "Optional connector credentials in Render env (never commit secrets)",
            "Separate owner authorization before any publish, paid API, or live send",
            "No database migration required for this module",
        ],
        "executive_summary": (
            "Marketing and Customer Acquisition intelligence audits connectors honestly, "
            "prepares Creative Studio content calendars, matches verified research leads "
            f"against the {QUALIFICATION_THRESHOLD}/10 contract threshold, and runs gated "
            "two-hour sync ticks. Publishing, live email, charges, and fabricated metrics stay off."
        ),
    }


def run_marketing_sync_tick(
    db: Session,
    organization_id: str,
    *,
    actor_user_id: str | None = "ci-marketing-background",
) -> dict[str, Any]:
    return _run_tick(db, organization_id, actor_user_id=actor_user_id)
