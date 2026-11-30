"""Independent background execution for Central Intelligence agents.

Runs discovery evaluation and automatic report persistence outside the
read-only Master Workspace API. Browser sessions are not required.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.auto_reports import build_automatic_reports
from app.core.nova.central_intelligence.wr_discovery_cycle import run_work_revenue_discovery_cycle
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineSettings
from app.core.nova.work_revenue.flags import live_discovery_enabled

logger = logging.getLogger("amicor.nova.central_intelligence.background_ops")


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def fetch_live_public_candidates(*, queries: list[str] | None = None, limit_per_query: int = 12) -> dict[str, Any]:
    """Contact permitted public providers. Never invents fixtures as live results."""
    if not live_discovery_enabled():
        return {
            "live_fetch_executed": False,
            "live_discovery_enabled": False,
            "candidates": [],
            "sources_contacted": [],
            "sources_unavailable": [],
            "errors": [],
            "status": "live_discovery_off",
            "queried_at_utc": _iso(),
        }

    from app.core.nova.v3.multi_source_discovery import (
        RemotiveLiveProvider,
        RemoteOkLiveProvider,
        MinnesotaOspLiveProvider,
        JobicyLiveProvider,
        SamGovLiveProvider,
        sam_gov_key_configured,
    )

    default_queries = queries or [
        "software development remote contract",
        "website development remote",
        "business automation",
        "administrative support remote",
        "crm implementation",
        "market research remote",
        "database analysis",
        "digital services contractor",
    ]
    providers = [
        RemotiveLiveProvider(),
        RemoteOkLiveProvider(),
        JobicyLiveProvider(),
        MinnesotaOspLiveProvider(),
    ]
    if sam_gov_key_configured():
        providers.append(SamGovLiveProvider())

    candidates: list[dict[str, Any]] = []
    sources_contacted: list[str] = []
    sources_unavailable: list[str] = []
    errors: list[dict[str, str]] = []
    per_source: dict[str, int] = {}

    for provider in providers:
        pid = provider.meta.provider_id
        source_ok = False
        for query in default_queries:
            try:
                rows = list(provider.search(query, limit=limit_per_query) or [])
                source_ok = True
                for raw in rows:
                    item = {
                        "company_name": raw.get("company_name") or raw.get("company") or "Unknown",
                        "opportunity_title": raw.get("title") or raw.get("opportunity_title") or "Untitled",
                        "description": raw.get("description") or raw.get("summary") or "",
                        "requirements": raw.get("requirements") or raw.get("description") or "",
                        "compensation_amount": raw.get("compensation_amount"),
                        "compensation_type": raw.get("compensation_text") or raw.get("contract_type"),
                        "source_url": raw.get("source_url") or "",
                        "source": pid,
                        "source_name": raw.get("source_name") or provider.meta.label,
                        "location": raw.get("geography") or raw.get("location") or "",
                        "deadline": raw.get("publication_date") or raw.get("deadline"),
                        "skills_required": raw.get("skills_required") or [],
                        "physical_presence_required": "false"
                        if str(raw.get("remote_status") or "").lower() == "remote"
                        else "unknown",
                        "is_synthetic": bool(raw.get("simulated")),
                        "provider_query": query,
                    }
                    if item["is_synthetic"]:
                        continue
                    candidates.append(item)
                per_source[pid] = per_source.get(pid, 0) + len(rows)
            except Exception as exc:
                errors.append({"provider": pid, "query": query, "error": type(exc).__name__[:80]})
        if source_ok:
            if pid not in sources_contacted:
                sources_contacted.append(pid)
        else:
            sources_unavailable.append(pid)

    return {
        "live_fetch_executed": True,
        "live_discovery_enabled": True,
        "candidates": candidates,
        "sources_contacted": sources_contacted,
        "sources_unavailable": sources_unavailable,
        "per_source_counts": per_source,
        "errors": errors,
        "queries": default_queries,
        "status": "live" if candidates or sources_contacted else "no_results",
        "queried_at_utc": _iso(),
        "simulated_presented_as_live": False,
    }


def run_independent_discovery_cycle(
    db: Session,
    organization_id: str,
    *,
    actor_user_id: str | None = "ci-background",
) -> dict[str, Any]:
    """Execute one WR discovery cycle against live public sources when enabled."""
    fetch = fetch_live_public_candidates()
    if not fetch["live_fetch_executed"]:
        result = {
            "cycle_id": f"wr-bg-{uuid4().hex[:12]}",
            "organization_id": organization_id,
            "generated_at_utc": _iso(),
            "source_mode": "live_discovery_off",
            "live_fetch_executed": False,
            "live_discovery_enabled": False,
            "auto_submit": False,
            "executive_summary": (
                "Live discovery is off. No public sources were contacted. "
                "Enable NOVA_V3_LIVE_DISCOVERY_ENABLED for genuine research runs."
            ),
            "searched": {
                "sources_contacted": [],
                "sources_unavailable": [],
                "records_considered": 0,
            },
            "evaluation": {
                "evaluated": 0,
                "qualified": 0,
                "rejected": 0,
                "pending_review": 0,
                "items": [],
            },
            "charge": False,
            "live_email": False,
        }
        _persist_discovery_audit(db, organization_id, result, actor_user_id=actor_user_id)
        return result

    cycle = run_work_revenue_discovery_cycle(
        db,
        organization_id,
        candidates=fetch["candidates"],
        actor_user_id=actor_user_id,
        persist_audit=True,
    )
    cycle["live_fetch_executed"] = True
    cycle["source_mode"] = "live_public_providers"
    cycle["sources_contacted"] = fetch["sources_contacted"]
    cycle["sources_unavailable"] = fetch["sources_unavailable"]
    cycle["per_source_counts"] = fetch.get("per_source_counts") or {}
    cycle["fetch_errors"] = fetch.get("errors") or []
    cycle["searched"] = {
        "minnesota": "mn_osp" in fetch["sources_contacted"],
        "nationwide": any(s in fetch["sources_contacted"] for s in ("remotive", "remoteok", "jobicy", "sam_gov")),
        "international": any(s in fetch["sources_contacted"] for s in ("remotive", "remoteok", "jobicy")),
        "records_considered": len(fetch["candidates"]),
        "sources_contacted": fetch["sources_contacted"],
        "sources_unavailable": fetch["sources_unavailable"],
        "queries": fetch.get("queries") or [],
    }
    cycle["simulated_presented_as_live"] = False
    # Enrich the discovery audit payload with live source evidence.
    try:
        db.add(
            GaAuditEvent(
                id=str(uuid4()),
                organization_id=organization_id,
                actor_user_id=actor_user_id or "ci-background",
                action="ci.work_revenue.live_discovery_evidence",
                entity_type="discovery_cycle",
                entity_id=str(cycle.get("cycle_id") or "")[:36],
                summary=(
                    f"Live sources contacted: {', '.join(fetch['sources_contacted']) or 'none'}; "
                    f"evaluated {cycle.get('evaluation', {}).get('evaluated', 0)}."
                )[:500],
                payload_redacted_json={
                    "sources_contacted": fetch["sources_contacted"],
                    "sources_unavailable": fetch["sources_unavailable"],
                    "per_source_counts": fetch.get("per_source_counts"),
                    "queried_at_utc": fetch.get("queried_at_utc"),
                    "live_fetch_executed": True,
                    "auto_submit": False,
                },
            )
        )
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    return cycle


def _persist_discovery_audit(
    db: Session,
    organization_id: str,
    result: dict[str, Any],
    *,
    actor_user_id: str | None,
) -> None:
    try:
        db.add(
            GaAuditEvent(
                id=str(uuid4()),
                organization_id=organization_id,
                actor_user_id=actor_user_id or "ci-background",
                action="ci.work_revenue.discovery_cycle",
                entity_type="discovery_cycle",
                entity_id=str(result.get("cycle_id") or "")[:36],
                summary=str(result.get("executive_summary") or "Discovery cycle")[:500],
                payload_redacted_json={
                    "live_fetch_executed": result.get("live_fetch_executed"),
                    "source_mode": result.get("source_mode"),
                    "evaluated": (result.get("evaluation") or {}).get("evaluated", 0),
                    "qualified": (result.get("evaluation") or {}).get("qualified", 0),
                    "rejected": (result.get("evaluation") or {}).get("rejected", 0),
                    "auto_submit": False,
                },
            )
        )
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass


def load_last_discovery_cycle(db: Session, organization_id: str) -> dict[str, Any]:
    """Read-only retrieval of the latest persisted discovery cycle."""
    row = (
        db.query(GaAuditEvent)
        .filter(
            GaAuditEvent.organization_id == organization_id,
            GaAuditEvent.action == "ci.work_revenue.discovery_cycle",
        )
        .order_by(GaAuditEvent.created_at.desc())
        .first()
    )
    evidence = (
        db.query(GaAuditEvent)
        .filter(
            GaAuditEvent.organization_id == organization_id,
            GaAuditEvent.action == "ci.work_revenue.live_discovery_evidence",
        )
        .order_by(GaAuditEvent.created_at.desc())
        .first()
    )
    if row is None:
        return {
            "available": False,
            "live_fetch_executed": False,
            "executive_summary": "No independent discovery cycle has been recorded yet.",
            "auto_submit": False,
            "source_mode": "none",
            "evaluation": {"evaluated": 0, "qualified": 0, "rejected": 0, "pending_review": 0, "items": []},
            "searched": {"sources_contacted": [], "records_considered": 0},
        }
    payload = dict(row.payload_redacted_json or {})
    evidence_payload = dict(evidence.payload_redacted_json or {}) if evidence else {}
    return {
        "available": True,
        "cycle_id": row.entity_id,
        "generated_at_utc": row.created_at.isoformat() if row.created_at else None,
        "executive_summary": row.summary,
        "live_fetch_executed": bool(payload.get("live_fetch_executed") or evidence_payload.get("live_fetch_executed")),
        "source_mode": payload.get("source_mode") or "persisted",
        "auto_submit": False,
        "evaluation": {
            "evaluated": payload.get("evaluated", 0),
            "qualified": payload.get("qualified", 0),
            "rejected": payload.get("rejected", 0),
            "pending_review": payload.get("pending_review", 0),
            "items": [],
        },
        "searched": {
            "sources_contacted": evidence_payload.get("sources_contacted") or [],
            "sources_unavailable": evidence_payload.get("sources_unavailable") or [],
            "records_considered": payload.get("evaluated", 0),
        },
        "retrieved_only": True,
        "charge": False,
        "live_email": False,
    }


def load_automatic_reports(db: Session, organization_id: str) -> dict[str, Any]:
    """Read-only report retrieval. Does not generate or persist new reports."""
    from app.core.nova.central_intelligence.auto_reports import _local_label

    rows = (
        db.query(GaAuditEvent)
        .filter(
            GaAuditEvent.organization_id == organization_id,
            GaAuditEvent.action.like("ci.auto_report.%"),
        )
        .order_by(GaAuditEvent.created_at.desc())
        .limit(40)
        .all()
    )
    reports: dict[str, Any] = {}
    recent = []
    for row in rows:
        kind = (row.action or "").replace("ci.auto_report.", "", 1)
        payload = dict(row.payload_redacted_json or {})
        recent.append(
            {
                "action": row.action,
                "summary": row.summary,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "report_id": payload.get("report_id"),
            }
        )
        if kind and kind not in reports:
            reports[kind] = {
                "kind": kind,
                "title": kind.replace("_", " ").title(),
                "summary": row.summary,
                "generated_at_local": payload.get("generated_at_local") or _local_label(row.created_at),
                "counts": payload.get("counts"),
                "origin": "persisted_agent_activity",
            }
    return {
        "generated_at_utc": _iso(),
        "generated_at_local": _local_label(),
        "timezone": "America/Chicago",
        "origin": "persisted_agent_activity",
        "manual_chatgpt_summary": False,
        "reports": reports,
        "recent_persisted": recent,
        "retrieved_only": True,
        "available": bool(reports),
        "even_when_zero_qualified": True,
        "charge": False,
        "live_email": False,
        "empty_explanation": (
            None
            if reports
            else "No automatic reports have been persisted by background execution yet."
        ),
    }


def run_organization_background_tick(
    db: Session,
    organization_id: str,
    *,
    actor_user_id: str | None = "ci-background",
) -> dict[str, Any]:
    """One independent tick: live discovery (if enabled) + durable automatic reports."""
    discovery = run_independent_discovery_cycle(
        db,
        organization_id,
        actor_user_id=actor_user_id,
    )
    reports = build_automatic_reports(db, organization_id, persist=True)
    return {
        "organization_id": organization_id,
        "discovery": {
            "cycle_id": discovery.get("cycle_id"),
            "live_fetch_executed": discovery.get("live_fetch_executed"),
            "evaluated": (discovery.get("evaluation") or {}).get("evaluated"),
            "qualified": (discovery.get("evaluation") or {}).get("qualified"),
            "sources_contacted": (discovery.get("searched") or {}).get("sources_contacted"),
        },
        "reports_persisted": list((reports.get("persisted_report_ids") or {}).keys()),
        "generated_at_utc": _iso(),
        "browser_required": False,
        "auto_submit": False,
        "charge": False,
        "live_email": False,
    }


def run_background_ops_once(session_factory) -> dict[str, Any]:
    """Process all Growth/CI organizations once. Used by the schedule loop."""
    db = session_factory()
    processed = 0
    results = []
    try:
        orgs = [row.organization_id for row in db.query(GaEngineSettings).all()]
        if not orgs:
            # Still allow a no-op status when no pilots exist.
            return {
                "status": "no_organizations",
                "organizations": 0,
                "browser_required": False,
                "charge": False,
            }
        for org_id in orgs:
            try:
                results.append(run_organization_background_tick(db, org_id))
                processed += 1
            except Exception:
                logger.exception("CI background tick failed org=%s", org_id)
        return {
            "status": "completed",
            "organizations": processed,
            "results": results,
            "browser_required": False,
            "charge": False,
            "live_email": False,
        }
    finally:
        db.close()
