"""Central Intelligence view of commercial products (Growth + VoiceLedger signals).

Aggregates verified Growth NCI events and optional VoiceLedger NCI report file.
Never enables live payments or telephony. Never invents hosted success.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.event_bus import nova_event_bus
from app.core.nova.event_models import utc_now_iso


def _vl_events_from_report_path(limit: int = 40) -> list[dict[str, Any]]:
    raw = (os.environ.get("NOVA_NCI_REPORT_PATH") or "").strip()
    if not raw:
        return []
    path = Path(raw)
    if not path.is_file():
        return []
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    if not isinstance(loaded, list):
        return []
    # Newest last in file; present newest first.
    rows = [dict(item) for item in loaded if isinstance(item, dict)]
    return list(reversed(rows))[: max(1, int(limit))]


def _classify_growth_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    activity: list[dict[str, Any]] = []
    readiness: list[dict[str, Any]] = []
    revenue: list[dict[str, Any]] = []
    voice: list[dict[str, Any]] = []
    for event in events:
        et = str(event.get("event_type") or "")
        if not et.startswith("growth."):
            continue
        slim = {
            "event_id": event.get("event_id"),
            "event_type": et,
            "timestamp": event.get("timestamp"),
            "severity": event.get("severity"),
            "correlation_id": event.get("correlation_id"),
        }
        if "readiness" in et:
            readiness.append(slim)
        elif "revenue" in et:
            revenue.append(slim)
        elif "voice" in et or "missed_call" in et:
            voice.append(slim)
        else:
            activity.append(slim)
    return {
        "activity": activity,
        "readiness": readiness,
        "revenue_signals": revenue,
        "voice": voice,
        "counts": {
            "activity": len(activity),
            "readiness": len(readiness),
            "revenue_signals": len(revenue),
            "voice": len(voice),
        },
    }


def _durable_growth_records(db: Session, organization_id: str) -> dict[str, Any] | None:
    """Pull verified org-scoped counts from durable Growth tables (not simulations)."""
    try:
        from app.core.nova.growth_agent.service import GrowthAgentService

        svc = GrowthAgentService(db)
        analytics = svc.analytics(organization_id, days=30)
        health = svc.health(organization_id)
        return {
            "source": "durable_postgres_or_sqlite",
            "analytics": analytics,
            "health": {
                "status": health.get("status"),
                "agent_paused": health.get("agent_paused"),
                "agent_disabled": health.get("agent_disabled"),
                "live_flags": health.get("live_flags"),
            },
            "billed": False,
            "is_attribution": False,
            "verified_records": True,
        }
    except Exception:  # noqa: BLE001 — fall back to event-bus-only view
        return None


def commercial_products_report(
    db: Session | None,
    organization_id: str,
    *,
    limit: int = 80,
) -> dict[str, Any]:
    """Build a Central Intelligence commercial products snapshot for one org."""
    events = nova_event_bus.replay_events(organization_id, limit=max(1, min(200, int(limit))))
    growth = _classify_growth_events(events)
    durable = _durable_growth_records(db, organization_id) if db is not None else None
    vl_events = _vl_events_from_report_path(limit=40)
    vl_safe = [
        {
            "event_id": e.get("event_id"),
            "event_type": e.get("event_type"),
            "timestamp": e.get("timestamp"),
            "severity": e.get("severity"),
            "correlation_id": e.get("correlation_id"),
            "commercial_sale": ((e.get("operational_context") or {}).get("commercial_sale")),
            "live_payments": False,
        }
        for e in vl_events
    ]
    growth_block: dict[str, Any] = {
        "source": "nova.growth_agent / nova_event_bus",
        **growth,
    }
    if durable is not None:
        growth_block["durable_customer_records"] = durable
        growth_block["source"] = "nova.growth_agent durable records + nova_event_bus"
    return {
        "organization_id": organization_id,
        "generated_at": utc_now_iso(),
        "commercial_sale": "BLOCKED",
        "live_payments": False,
        "live_telephony": False,
        "products": {
            "growth_agent": growth_block,
            "voiceledger_pro": {
                "source": "NOVA_NCI_REPORT_PATH (optional operator ingest)",
                "events": vl_safe,
                "counts": {"events": len(vl_safe)},
                "report_path_configured": bool((os.environ.get("NOVA_NCI_REPORT_PATH") or "").strip()),
            },
        },
        "display_hints": [
            "Growth durable_customer_records come from org-scoped DB analytics/health — not invented hosted success.",
            "Event-bus activity/readiness/revenue_signals are verified staging events, not billed revenue.",
            "VoiceLedger events appear only when NOVA_NCI_REPORT_PATH is set on the validation host.",
            "Commercial sale remains BLOCKED until separate owner approvals.",
        ],
        "verified": True,
    }
