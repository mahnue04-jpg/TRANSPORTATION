"""Durable agent-generated reports for Central Intelligence.

Reports originate from persisted agent activity evidence, not manual ChatGPT summaries.
A report is produced even when zero opportunities qualify.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.agent_ops import agent_activity_dashboards
from app.core.nova.central_intelligence.mailbox_ops import business_mailbox_status
from app.core.nova.central_intelligence.opportunity_research import opportunity_research_history
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineRun


def _zone() -> ZoneInfo:
    try:
        return ZoneInfo("America/Chicago")
    except Exception:
        return ZoneInfo("UTC")


def _local_label(moment: datetime | None = None) -> str:
    value = moment or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    local = value.astimezone(_zone())
    return f"{local.strftime('%Y-%m-%d %H:%M:%S %Z')} (America/Chicago)"


def _has(db: Session, table: str) -> bool:
    try:
        return inspect(db.get_bind()).has_table(table)
    except Exception:
        return False


def _persist_report(db: Session, organization_id: str, *, kind: str, summary: str, payload: dict[str, Any]) -> str | None:
    report_id = f"ci-rpt-{uuid4().hex[:12]}"
    try:
        db.add(
            GaAuditEvent(
                id=str(uuid4()),
                organization_id=organization_id,
                actor_user_id="ci-auto-report",
                action=f"ci.auto_report.{kind}",
                entity_type="auto_report",
                entity_id=report_id[:36],
                summary=summary[:500],
                payload_redacted_json={
                    "report_id": report_id,
                    "kind": kind,
                    "summary": summary[:500],
                    "counts": payload.get("counts"),
                    "generated_at_local": payload.get("generated_at_local"),
                },
            )
        )
        db.commit()
        return report_id
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return None


def _already_persisted_today(db: Session, organization_id: str, kind: str) -> bool:
    if not _has(db, "nova_ga_audit_events"):
        return False
    local_day = datetime.now(_zone()).date().isoformat()
    rows = (
        db.query(GaAuditEvent)
        .filter(
            GaAuditEvent.organization_id == organization_id,
            GaAuditEvent.action == f"ci.auto_report.{kind}",
        )
        .order_by(GaAuditEvent.created_at.desc())
        .limit(5)
        .all()
    )
    for row in rows:
        payload = row.payload_redacted_json or {}
        if local_day in str(payload.get("generated_at_local") or ""):
            return True
        if row.created_at:
            created = row.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if created.astimezone(_zone()).date().isoformat() == local_day:
                return True
    return False


def build_automatic_reports(
    db: Session,
    organization_id: str,
    *,
    persist: bool = True,
) -> dict[str, Any]:
    activity = agent_activity_dashboards(db, organization_id)
    research = opportunity_research_history(db, organization_id, limit=100)
    mailbox = business_mailbox_status(probe=False)
    by_id = activity.get("by_id") or {}
    growth = by_id.get("growth_engine") or {}
    wr = by_id.get("work_revenue") or {}

    runs: list[GaEngineRun] = []
    if _has(db, "nova_ga_engine_runs"):
        runs = (
            db.query(GaEngineRun)
            .filter_by(organization_id=organization_id)
            .order_by(GaEngineRun.created_at.desc())
            .limit(40)
            .all()
        )

    filters = research.get("filters") or {}
    qualified = int(filters.get("qualified") or 0)
    rejected = int(filters.get("rejected") or 0)
    pending = int(filters.get("pending_review") or 0)
    expired = int(filters.get("expired") or 0)
    evaluated = int(research.get("total_evaluated") or 0)

    rejection_reasons: dict[str, int] = {}
    for item in research.get("items") or []:
        if item.get("filter_status") != "rejected":
            continue
        reason = str(item.get("qualification_or_rejection_reason") or "unspecified")[:80]
        rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1

    searched = {
        "growth_sources": growth.get("sources_researched") or [],
        "work_revenue_sources": wr.get("sources_researched") or [],
        "records_evaluated": evaluated,
        "qualified": qualified,
        "rejected": rejected,
        "pending_review": pending,
        "expired": expired,
    }

    zero_qualify_explanation = (
        "No opportunities qualified in this period. "
        f"The agents still searched the configured sources and evaluated {evaluated} record(s). "
        + (
            "Leading rejection reasons: "
            + "; ".join(f"{k} ({v})" for k, v in list(rejection_reasons.items())[:5])
            + "."
            if rejection_reasons
            else "No rejection detail was recorded because the research history is empty."
        )
    )

    daily = {
        "kind": "daily_activity",
        "title": "Daily activity report",
        "generated_at_local": _local_label(),
        "summary": (
            zero_qualify_explanation
            if qualified == 0
            else (
                f"{qualified} qualified opportunit{'y' if qualified == 1 else 'ies'} from {evaluated} evaluated records. "
                f"{rejected} rejected; {pending} pending review."
            )
        ),
        "counts": searched,
        "agent_status": {
            "growth": growth.get("operational_status"),
            "work_revenue": wr.get("operational_status"),
            "operations": (by_id.get("operations_agent") or {}).get("operational_status"),
        },
        "origin": "persisted_agent_activity",
    }

    weekly = {
        "kind": "weekly_performance",
        "title": "Weekly performance summary",
        "generated_at_local": _local_label(),
        "summary": (
            f"Growth windows recorded: {growth.get('results_obtained', {}).get('execution_windows_recorded', 0)}. "
            f"Work & Revenue opportunities persisted: {wr.get('results_obtained', {}).get('opportunities_persisted', 0)}. "
            f"Qualified in research history: {qualified}."
        ),
        "counts": {
            "growth_windows": growth.get("results_obtained", {}).get("execution_windows_recorded", 0),
            "growth_completed": growth.get("completed_assignments", 0),
            "growth_failed_or_interrupted": growth.get("failed_or_interrupted_assignments", 0),
            "wr_opportunities": wr.get("results_obtained", {}).get("opportunities_persisted", 0),
            "qualified": qualified,
            "rejected": rejected,
        },
        "origin": "persisted_agent_activity",
    }

    monthly = {
        "kind": "monthly_performance",
        "title": "Monthly performance summary",
        "generated_at_local": _local_label(),
        "summary": weekly["summary"],
        "counts": weekly["counts"],
        "origin": "persisted_agent_activity",
    }

    execution_reports = []
    for run in runs[:12]:
        execution_reports.append(
            {
                "kind": "individual_execution",
                "window_key": run.window_key,
                "status": run.status,
                "error_code": run.error_code or None,
                "created_at": run.created_at.isoformat() if run.created_at else None,
                "summary": (
                    f"Execution window {run.window_key} ended as {run.status}"
                    + (f" ({run.error_code})" if run.error_code else "")
                    + "."
                ),
                "origin": "nova_ga_engine_runs",
            }
        )

    opportunity_report = {
        "kind": "opportunity_discovery",
        "title": "Opportunity discovery report",
        "generated_at_local": _local_label(),
        "summary": daily["summary"],
        "searched": searched,
        "rejection_reasons": rejection_reasons,
        "zero_qualified": qualified == 0,
        "origin": "opportunity_research_history",
    }

    email_report = {
        "kind": "email_activity",
        "title": "Email activity report",
        "generated_at_local": _local_label(),
        "summary": mailbox.get("executive_summary"),
        "mailbox_configured": mailbox.get("configured"),
        "authorized_send": mailbox.get("authorized_send"),
        "authorized_inbox": mailbox.get("authorized_inbox"),
        "external_send": False,
        "messages_sent": 0,
        "origin": "mailbox_readiness",
    }

    failure_report = {
        "kind": "failure_and_interruption",
        "title": "Failure and interruption report",
        "generated_at_local": _local_label(),
        "growth_failed_or_interrupted": growth.get("failed_or_interrupted_assignments", 0),
        "growth_skipped": growth.get("skipped_assignments", 0),
        "items": [
            item
            for item in (growth.get("execution_windows") or [])
            if item.get("classified") in {"failed", "interrupted", "paused"}
        ][:15],
        "summary": (
            f"{growth.get('failed_or_interrupted_assignments', 0)} failed or interrupted Growth windows; "
            f"{growth.get('skipped_assignments', 0)} skipped."
        ),
        "origin": "nova_ga_engine_runs",
    }

    reports = {
        "daily": daily,
        "weekly": weekly,
        "monthly": monthly,
        "opportunity_discovery": opportunity_report,
        "email_activity": email_report,
        "failures": failure_report,
        "individual_executions": execution_reports,
    }

    persisted_ids = {}
    if persist:
        for key, report in (
            ("daily", daily),
            ("weekly", weekly),
            ("monthly", monthly),
            ("opportunity_discovery", opportunity_report),
            ("email_activity", email_report),
            ("failures", failure_report),
        ):
            if _already_persisted_today(db, organization_id, key):
                continue
            rid = _persist_report(
                db,
                organization_id,
                kind=key,
                summary=str(report.get("summary") or report.get("title") or key),
                payload=report,
            )
            if rid:
                persisted_ids[key] = rid

    # Recent durable auto-report audits for the diagnostics pane.
    recent = []
    if _has(db, "nova_ga_audit_events"):
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        rows = (
            db.query(GaAuditEvent)
            .filter(
                GaAuditEvent.organization_id == organization_id,
                GaAuditEvent.action.like("ci.auto_report.%"),
            )
            .order_by(GaAuditEvent.created_at.desc())
            .limit(20)
            .all()
        )
        for row in rows:
            if row.created_at and row.created_at.replace(tzinfo=timezone.utc) < cutoff:
                continue
            recent.append(
                {
                    "action": row.action,
                    "summary": row.summary,
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                    "report_id": (row.payload_redacted_json or {}).get("report_id"),
                }
            )

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "generated_at_local": _local_label(),
        "timezone": "America/Chicago",
        "origin": "actual_agent_activity",
        "manual_chatgpt_summary": False,
        "reports": reports,
        "persisted_report_ids": persisted_ids,
        "recent_persisted": recent,
        "even_when_zero_qualified": True,
        "charge": False,
        "live_email": False,
    }
