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
from app.core.nova.central_intelligence.marketing_acquisition.google_oauth import (
    owner_oauth_controls_payload,
)
from app.core.nova.central_intelligence.marketing_acquisition.owner_controls import (
    owner_connection_controls,
)
from app.core.nova.central_intelligence.marketing_acquisition.serialize import json_safe_marketing_payload
from app.core.nova.growth_agent.models import GaEngineProspect, GaEngineRun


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


def _prospect_dicts(growth_prospects: list[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in growth_prospects or []:
        if isinstance(row, dict):
            out.append(row)
            continue
        out.append(
            {
                "id": getattr(row, "id", None),
                "company_name": getattr(row, "company_name", None),
                "title": getattr(row, "title", None),
                "status": getattr(row, "status", None),
                "score": getattr(row, "score", None),
                "is_synthetic": bool(getattr(row, "is_synthetic", True)),
                "fingerprint": getattr(row, "fingerprint", None),
                "source_url": getattr(row, "source_url", None),
            }
        )
    return out


def _enrich_from_connectors(connectors: dict[str, Any]) -> dict[str, Any]:
    website_visitors = None
    traffic_sources = None
    social_engagement = None
    drive_docs: list[dict[str, Any]] = []
    correspondence_records: list[dict[str, Any]] = []
    ga4 = next((g for g in (connectors.get("google") or []) if g.get("platform") == "Google Analytics"), None)
    if ga4 and ga4.get("operational"):
        website_visitors = ga4.get("website_visitors")
        traffic_sources = ga4.get("traffic_sources")
    metricool = connectors.get("metricool") or {}
    if metricool.get("operational") and metricool.get("analytics"):
        social_engagement = {
            "available": True,
            "source": "metricool_analytics_timelines",
            "period_days": (metricool.get("analytics") or {}).get("period_days"),
            "networks": metricool.get("connected_networks") or [],
        }
    drive = next((g for g in (connectors.get("google") or []) if g.get("platform") == "Google Drive"), None)
    if drive and drive.get("operational"):
        drive_docs = list(drive.get("records") or [])
    gmail = next(
        (g for g in (connectors.get("google") or []) if "Gmail" in str(g.get("platform") or "")),
        None,
    )
    if gmail and gmail.get("operational"):
        correspondence_records = list(gmail.get("records") or [])
    return {
        "website_visitors": website_visitors,
        "traffic_sources": traffic_sources,
        "social_engagement": social_engagement,
        "drive_documents": drive_docs,
        "gmail_correspondence": correspondence_records,
    }


def marketing_acquisition_snapshot(
    *,
    organization_id: str,
    opportunity_research: dict[str, Any] | None = None,
    mailbox_operations: dict[str, Any] | None = None,
    growth_prospects: list[Any] | None = None,
    db: Session | None = None,
    attempt_live: bool = True,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    connectors = audit_all_connectors(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        attempt_live=attempt_live,
    )
    demand = market_demand_from_research(opportunity_research)
    calendar = content_calendar_prep(days=14)
    campaigns = campaign_tracking_placeholder()
    prospect_rows = _prospect_dicts(growth_prospects)
    if db is not None and not prospect_rows:
        try:
            rows = (
                db.query(GaEngineProspect)
                .filter_by(organization_id=organization_id)
                .order_by(GaEngineProspect.created_at.desc())
                .limit(40)
                .all()
            )
            prospect_rows = _prospect_dicts(rows)
        except Exception:
            prospect_rows = []
    leads = match_leads_to_capabilities(
        opportunity_research=opportunity_research,
        growth_prospects=prospect_rows,
    )
    drive = drive_organization_plan()
    correspondence = correspondence_bridge(mailbox_operations)
    last_sync = _latest_marketing_run(db, organization_id)
    live = _enrich_from_connectors(connectors)
    if live.get("social_engagement"):
        campaigns["engagement_analysis"] = live["social_engagement"]
    if live.get("website_visitors") is not None:
        campaigns["website_visitors"] = live["website_visitors"]
        campaigns["website_traffic_attribution"] = {"available": True, "source": "ga4"}
    if live.get("traffic_sources") is not None:
        campaigns["traffic_sources"] = live["traffic_sources"]
    gmail_row = next(
        (g for g in (connectors.get("google") or []) if "Gmail" in str(g.get("platform") or "")),
        None,
    )
    if live.get("gmail_correspondence"):
        correspondence["retrieved_messages"] = live["gmail_correspondence"]
        correspondence["threads"] = (gmail_row or {}).get("threads") or []
        correspondence["correspondence_meta"] = (gmail_row or {}).get("correspondence") or {}
        correspondence["full_message_bodies"] = True
        correspondence["attachments_metadata"] = True
        correspondence["historical_import"] = bool(((gmail_row or {}).get("correspondence") or {}).get("historical_import"))
        correspondence["opportunity_linking"] = True
        correspondence["monitor_supported_now"] = {
            **(correspondence.get("monitor_supported_now") or {}),
            "business_email_readiness": True,
            "social_comments": False,
            "direct_messages": bool((connectors.get("metricool") or {}).get("operational")),
            "business_reviews": False,
            "product_questions": True,
            "partnership_requests": True,
            "contract_opportunities_via_research": True,
        }
    if live.get("drive_documents"):
        drive["retrieved_documents"] = live["drive_documents"]
        drive["import_status"] = "folder_metadata_retrieved"

    unavailable = []
    for key in ("website_visitors", "traffic_sources", "proposal_conversions", "verified_revenue_by_source", "social_engagement"):
        if key == "website_visitors" and live.get("website_visitors") is not None:
            continue
        if key == "traffic_sources" and live.get("traffic_sources") is not None:
            continue
        if key == "social_engagement" and live.get("social_engagement"):
            continue
        unavailable.append(key)

    failures = [
        f"{row.get('platform')}: {row.get('status')}"
        for row in (connectors.get("missing_or_incomplete") or [])
        if row.get("status") in {"absent", "unconfigured", "auth_or_api_failed", "auth_failed", "api_failed"}
    ]
    platform_limitations = []
    if not connectors.get("metricool_integrated"):
        platform_limitations.append("Metricool not operational — set METRICOOL_API_TOKEN and METRICOOL_USER_ID")
    platform_limitations.append("Direct social publish APIs not called")
    if live.get("website_visitors") is None:
        platform_limitations.append("GA4 reporting awaiting owner OAuth / GA4_PROPERTY_ID")
    if not live.get("drive_documents"):
        platform_limitations.append("Drive folder metadata awaiting GOOGLE_DRIVE_FOLDER_ID + refresh token")
    platform_limitations.append("Social inbox monitoring requires Metricool inbox API authorization")

    payload = {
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
            "metricool_integrated": bool(connectors.get("metricool_integrated")),
            "chatgpt_plugin_transferable": False,
            "permissions": "live_probe_when_credentials_present",
            "operational_only_when_retrieval_succeeds": True,
        },
        "metricool": connectors.get("metricool"),
        "connection_setup": connectors.get("connection_setup"),
        "owner_connection_controls": owner_connection_controls(
            connection_setup=connectors.get("connection_setup")
        ),
        "google_oauth": owner_oauth_controls_payload(
            db,
            organization_id=organization_id,
            user_id=actor_user_id,
        ),
        "maps_enabled": False,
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
        "website_visitors": live.get("website_visitors"),
        "traffic_sources": live.get("traffic_sources"),
        "proposal_conversions": None,
        "customer_acquisitions": demand.get("actual_customers"),
        "verified_revenue_by_source": None,
        "unavailable_metrics": unavailable,
        "google_drive_document_intelligence": drive,
        "failures": failures,
        "required_owner_actions": connectors.get("owner_actions") or [],
        "owner_authorization_workflow": connectors.get("owner_authorization_workflow"),
        "operating_costs": {
            "new_expenses_in_this_release": 0,
            "potential_future_costs": [
                "Metricool subscription (if chosen)",
                "Google Maps Platform (if GOOGLE_MAPS_READ_ENABLED)",
                "Paid social boosts (explicitly blocked until approved)",
                "Google Workspace / API quota overages",
            ],
            "paid_services_activated": False,
        },
        "missing_credentials": connectors.get("missing_or_incomplete") or [],
        "platform_limitations": platform_limitations,
        "deployment_requirements": [
            "Owner-approved production SHA pin on Growth/CI service",
            "Optional connector credentials in Render env (never commit secrets)",
            "Separate owner authorization before any publish, paid API, or live send",
            "No database migration required for this module",
        ],
        "executive_summary": (
            "Marketing and Customer Acquisition intelligence probes authorized connectors, "
            "retrieves genuine records when credentials work, matches verified research leads "
            f"against the {QUALIFICATION_THRESHOLD}/10 contract threshold, and runs gated "
            "two-hour sync ticks. Publishing, live email send, charges, and fabricated metrics stay off."
        ),
    }
    return json_safe_marketing_payload(payload)


def run_marketing_sync_tick(
    db: Session,
    organization_id: str,
    *,
    actor_user_id: str | None = "ci-marketing-background",
) -> dict[str, Any]:
    return _run_tick(db, organization_id, actor_user_id=actor_user_id)
