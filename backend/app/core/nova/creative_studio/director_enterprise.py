"""Additive Creative Director → Enterprise read-only reporting.

Tenant-safe aggregate metadata and IDs only. Never private media, scripts,
voices, or credentials. Distinguishes simulated vs live reporting.
"""

from __future__ import annotations

from typing import Any

from app.core.nova.creative_studio.creative_ops_report import (
    build_creative_production_cost_report,
    build_creative_status_strip,
    get_creative_ops_report,
)
from app.core.nova.creative_studio.director import IsolatedDirectorStore
from app.core.nova.creative_studio.director_protect import is_protected_project, text_mentions_protected
from app.core.nova.creative_studio.flags import RELEASE_STOP_ACTIVE, director_v2_enabled

PLANNING_CATALOG = (
    {"category": "social_media_video", "deliverable": "30–60s vertical MP4", "planning_range_usd": "29-49", "activated": False},
    {"category": "business_commercial", "deliverable": "15/30/60s MP4", "planning_range_usd": "99-299", "activated": False},
    {"category": "childrens_story", "deliverable": "2–5 min landscape MP4", "planning_range_usd": "99-499", "activated": False},
    {"category": "music_video", "deliverable": "3–5 min MP4", "planning_range_usd": "149-499", "activated": False},
    {"category": "movie", "deliverable": "custom 30-minute animated movie", "planning_range_usd": "499-1499", "activated": False},
    {"category": "business_production_package", "deliverable": "commercial + social + images + brief", "planning_range_usd": "999+", "activated": False},
    {"category": "original_soundtrack", "deliverable": "2–3 min original WAV", "planning_range_usd": "unpriced_pending_validation", "activated": False},
    {"category": "image_production", "deliverable": "character/background/marketing stills", "planning_range_usd": "unpriced_pending_validation", "activated": False},
)


def _counts(sessions: list[dict[str, Any]]) -> dict[str, int]:
    tallies = {
        "planned": 0,
        "queued": 0,
        "running": 0,
        "blocked": 0,
        "failed": 0,
        "reviewed": 0,
        "delivered": 0,
        "owner_accepted": 0,
    }
    for row in sessions:
        status = str(row.get("status") or "")
        stage = str(row.get("stage") or "")
        if status == "delivered":
            tallies["delivered"] += 1
        elif status == "failed":
            tallies["failed"] += 1
        elif status == "cancelled":
            tallies["blocked"] += 1
        elif stage in {"rendering"}:
            tallies["running"] += 1
        elif stage in {"approved_render"}:
            tallies["queued"] += 1
        elif stage in {"review_revise", "export_ready"}:
            tallies["reviewed"] += 1
        elif status == "blocked" or stage == "blocked":
            tallies["blocked"] += 1
        else:
            tallies["planned"] += 1
    return tallies


def build_director_enterprise_report(
    owner_id: str,
    *,
    organization_id: str | None = None,
    live_round_trip: bool = False,
) -> dict[str, Any]:
    store = IsolatedDirectorStore()
    sessions = []
    for row in store.list(owner_id):
        if is_protected_project(
            project_id=row.get("studio_project_id"),
            title=row.get("title"),
            metadata=row.get("metadata") if isinstance(row.get("metadata"), dict) else None,
            extra_text=row.get("prompt"),
        ) or text_mentions_protected(row.get("title"), row.get("prompt")):
            continue
        sessions.append(row)
    compact = [
        {
            "session_id": row.get("id"),
            "category": row.get("category"),
            "stage": row.get("stage"),
            "status": row.get("status"),
            "mode": row.get("mode"),
            "plan_version": row.get("plan_version"),
            "studio_project_id": row.get("studio_project_id"),
            "updated_at": row.get("updated_at"),
            "artifact_count": len(row.get("artifacts") or []),
        }
        for row in sessions
    ]
    strip = build_creative_status_strip()
    cost = build_creative_production_cost_report(organization_id)
    ops = get_creative_ops_report(organization_id)
    return {
        "product_id": "creative_studio_director_v2",
        "name": "AMICOR AI Creative Director",
        "reporting": "read_only",
        "live_round_trip": bool(live_round_trip),
        "evidence_class": "live" if live_round_trip else "simulated_or_local",
        "director_enabled": director_v2_enabled(),
        "release_stop_active": RELEASE_STOP_ACTIVE,
        "commercial_sale": "BLOCKED",
        "external_publishing": False,
        "paid_generation": False,
        "live_ai": "BLOCKED",
        "revenue_confirmed": False,
        "revenue_note": "No verified payment records in this review candidate. Planning ranges are not prices.",
        "handoff": {
            "growth_agent": "prepare_leads_only",
            "work_revenue": "identify_potential_paid_production_opportunities_only",
            "operations_agent": "scope_and_manage_orders_when_authorized",
            "creative_director": "produce_approved_customer_projects",
            "enterprise_dashboard": "display_status",
            "outreach": False,
            "publishing": False,
            "real_orders": False,
            "customer_billing": False,
        },
        "counts": _counts(sessions),
        "sessions": compact,
        "studio_status": {
            "product_id": strip.get("product_id"),
            "status": strip.get("status"),
            "commercial_sale": strip.get("commercial_sale"),
            "publish_ready": strip.get("publish_ready"),
        },
        "production_cost_report": {
            "organization_id": cost.get("organization_id"),
            "estimated_total_usd": (cost.get("planning_quote") or {}).get("estimated_total_usd"),
            "cost_source": cost.get("cost_source"),
            "actual_usage": "unknown",
            "paid_render_allowed": False,
        },
        "ops_report_present": bool(ops and isinstance(ops.get("report"), dict)),
        "service_catalog_planning_only": PLANNING_CATALOG,
        "private_media_included": False,
        "scripts_included": False,
        "credentials_included": False,
    }
