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


def _event_organization_id(event: dict[str, Any]) -> str | None:
    """Resolve org scope from top-level or operational_context; fail closed if absent."""
    top = event.get("organization_id")
    if isinstance(top, str) and top.strip():
        return top.strip()
    ctx = event.get("operational_context")
    if isinstance(ctx, dict):
        nested = ctx.get("organization_id")
        if isinstance(nested, str) and nested.strip():
            return nested.strip()
    return None


def _vl_events_from_report_path(
    organization_id: str, *, limit: int = 40
) -> list[dict[str, Any]]:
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
    org = str(organization_id or "").strip()
    # Newest last in file; present newest first. Tenant-filter fail-closed.
    rows = [
        dict(item)
        for item in loaded
        if isinstance(item, dict) and _event_organization_id(item) == org
    ]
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


def _assignment_progress(db: Session, organization_id: str) -> dict[str, Any]:
    """Durable handoff + workflow approval counts (no PII)."""
    from app.core.nova.growth_agent.models import GaHandoffRequest, GaWorkflowRun

    handoffs = (
        db.query(GaHandoffRequest)
        .filter(GaHandoffRequest.organization_id == organization_id)
        .all()
    )
    by_status: dict[str, int] = {}
    for row in handoffs:
        key = str(row.status or "unknown")
        by_status[key] = by_status.get(key, 0) + 1
    open_handoffs = sum(
        by_status.get(status, 0) for status in ("open", "acknowledged", "pending")
    )
    awaiting = 0
    try:
        awaiting = (
            db.query(GaWorkflowRun)
            .filter(
                GaWorkflowRun.organization_id == organization_id,
                GaWorkflowRun.status == "awaiting_approval",
            )
            .count()
        )
    except Exception:  # noqa: BLE001
        awaiting = 0
    notes_with_text = 0
    try:
        from app.core.nova.growth_agent.models import GaContact

        notes_with_text = (
            db.query(GaContact)
            .filter(
                GaContact.organization_id == organization_id,
                GaContact.notes.isnot(None),
                GaContact.notes != "",
            )
            .count()
        )
    except Exception:  # noqa: BLE001
        notes_with_text = 0
    return {
        "open_handoffs": open_handoffs,
        "handoffs_by_status": by_status,
        "handoffs_total": len(handoffs),
        "workflow_runs_awaiting_approval": awaiting,
        "leads_with_owner_notes": notes_with_text,
        "synthetic": False,
        "verified_records": True,
    }


def _durable_growth_records(db: Session, organization_id: str) -> dict[str, Any] | None:
    """Pull verified org-scoped counts from durable Growth tables (not simulations)."""
    assignments: dict[str, Any] | None = None
    try:
        assignments = _assignment_progress(db, organization_id)
    except Exception:  # noqa: BLE001
        assignments = None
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
            "assignments": assignments,
            "billed": False,
            "is_attribution": False,
            "verified_records": True,
        }
    except Exception:  # noqa: BLE001 — still surface assignment progress when available
        if assignments is None:
            return None
        return {
            "source": "durable_postgres_or_sqlite_partial",
            "analytics": None,
            "health": None,
            "assignments": assignments,
            "billed": False,
            "is_attribution": False,
            "verified_records": True,
        }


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
    vl_events = _vl_events_from_report_path(organization_id, limit=40)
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
            "creative_studio": _creative_studio_product_block(organization_id),
            "moneymaker": _moneymaker_product_block(organization_id),
            "operations_agent": _operations_agent_product_block(organization_id),
            "commercial_revenue": _commercial_revenue_product_block(db, organization_id),
            "software_factory": _software_factory_product_block(db, organization_id),
            "tax_ai": _tax_ai_product_block(),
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


def _commercial_revenue_product_block(db: Session | None, organization_id: str) -> dict[str, Any]:
    """Central Intelligence view of commercial-first coordination. Never invents revenue."""
    if db is None:
        return {
            "source": "nova.commercial_revenue",
            "connected": False,
            "fabricated": False,
            "stripe_live_authorized": False,
            "automatic_outreach_authorized": False,
        }
    try:
        from app.core.nova.commercial_revenue.reporting import build_enterprise_strip

        strip = build_enterprise_strip(db, organization_id)
        return {"source": "nova.commercial_revenue", **strip}
    except Exception:
        return {
            "source": "nova.commercial_revenue",
            "connected": False,
            "fabricated": False,
            "stripe_live_authorized": False,
            "automatic_outreach_authorized": False,
        }


def _software_factory_product_block(db: Session | None, organization_id: str) -> dict[str, Any]:
    if db is None:
        return {"source": "nova.software_factory", "connected": False, "deploy_authorized": False}
    try:
        from app.core.nova.software_factory.reporting import build_enterprise_strip

        strip = build_enterprise_strip(db, organization_id)
        return {"source": "nova.software_factory", **strip}
    except Exception:
        return {"source": "nova.software_factory", "connected": False, "deploy_authorized": False}


def _tax_ai_product_block() -> dict[str, Any]:
    try:
        from app.core.nova.tax_ai.foundation import foundation_report

        report = foundation_report()
        return {
            "source": "nova.tax_ai",
            "connected": True,
            "real_taxpayer_data": False,
            "returns_transmitted": False,
            "sample_tax_dollars": ((report.get("sample_calculation") or {}).get("federal") or {}).get("tax_dollars"),
            "certified": False,
        }
    except Exception:
        return {"source": "nova.tax_ai", "connected": False, "returns_transmitted": False}


def _operations_agent_product_block(organization_id: str | None = None) -> dict[str, Any]:
    """Operations Agent read-only view of MoneyMaker jobs. Does not alter Operations billing."""
    try:
        from app.core.nova.moneymaker.reporting import build_enterprise_strip

        strip = build_enterprise_strip(organization_id)
        return {
            "source": "nova.operations_agent + moneymaker ops snapshot",
            "product_id": "nova_operations_agent",
            "moneymaker_linked": bool(strip.get("operations_linked") or strip.get("connected")),
            "discovered_count": strip.get("discovered_count", 0),
            "qualified_count": strip.get("qualified_count", 0),
            "actual_revenue_cents": strip.get("actual_revenue_cents", 0),
            "verified_test_revenue_cents": strip.get("verified_test_revenue_cents", 0),
            "simulated_revenue_cents": strip.get("simulated_revenue_cents", 0),
            "live_settled_revenue_cents": None,
            "automatic_outreach_authorized": False,
            "fabricated": False,
            "bidirectional": bool(strip.get("bidirectional")),
        }
    except Exception as exc:
        return {
            "source": "nova.operations_agent",
            "status": "unavailable",
            "error": str(exc)[:200],
            "fabricated": False,
        }


def _moneymaker_product_block(organization_id: str | None = None) -> dict[str, Any]:
    """Central Intelligence / Enterprise strip for MoneyMaker (no new infra)."""
    try:
        from app.core.nova.moneymaker.reporting import build_enterprise_strip

        strip = build_enterprise_strip(organization_id)
        return {
            **strip,
            "billed": False,
            "live_payments": False,
        }
    except Exception as exc:
        return {
            "source": "nova.moneymaker",
            "status": "unavailable",
            "error": str(exc)[:200],
            "commercial_sale": "OWNER_GATED",
            "fabricated": False,
        }


def _creative_studio_product_block(organization_id: str | None = None) -> dict[str, Any]:
    """Central Intelligence / Enterprise strip for Creative Studio (no new infra)."""
    try:
        from app.core.nova.creative_studio.creative_ops_report import (
            build_creative_status_strip,
            get_creative_ops_report,
        )

        strip = build_creative_status_strip()
        ops = get_creative_ops_report(organization_id)
        return {
            "source": "nova.creative_studio + durable disk ops snapshot",
            **strip,
            "ops_report_present": bool(ops and ops.get("report")),
            "ops_received_at": (ops or {}).get("received_at"),
            "billed": False,
            "live_payments": False,
        }
    except Exception as exc:
        return {
            "source": "nova.creative_studio",
            "status": "unavailable",
            "error": str(exc)[:200],
            "commercial_sale": "BLOCKED",
            "paid_photoreal_motion": "owner_approval_required",
        }
