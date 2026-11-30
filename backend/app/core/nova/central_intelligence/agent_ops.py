"""Evidence-based individual agent activity dashboards for Central Intelligence.

Database availability alone is not treated as proof of active execution.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.flags import synthetic_fulfillment_enabled
from app.core.nova.central_intelligence.fulfillment import ops_tables_ready
from app.core.nova.central_intelligence.health import verify_agent_health
from app.core.nova.growth_agent.engine_schedule import schedule_windows
from app.core.nova.growth_agent.flags import (
    engine_schedule_enabled,
    growth_agent_enabled,
    live_flags,
)
from app.core.nova.growth_agent.models import (
    GaEngineProspect,
    GaEngineRun,
    GaEngineSettings,
    GaWorkerHeartbeat,
)
from app.core.nova.work_revenue.flags import discovery_diagnostics, live_discovery_enabled


def _zone() -> ZoneInfo:
    try:
        return ZoneInfo("America/Chicago")
    except Exception:
        return ZoneInfo("UTC")


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc).isoformat()
    return value.astimezone(timezone.utc).isoformat()


def _chicago(value: datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(_zone()).strftime("%Y-%m-%d %I:%M %p %Z")


def _next_window_local(window_key: str | None) -> str | None:
    """Translate durable window keys into a human-readable America/Chicago schedule label."""
    if not window_key:
        return None
    kind, _, rest = str(window_key).partition(":")
    labels = {
        "discover": "Daily discovery",
        "monitor": "Two-hour correspondence monitoring",
        "follow": "Two-hour follow-up preparation",
        "report": "Daily activity report",
        "wr-discover": "Work & Revenue discovery",
    }
    title = labels.get(kind, kind.replace("_", " ").title())
    return f"{title} window {rest or window_key} (America/Chicago)"


def _as_human_readable(*parts: Any) -> list[str]:
    """Normalize schedule labels to a list[str] for every agent dashboard.

    Accepts strings, lists/tuples, or None so Growth / Work & Revenue / Operations
    share one schema and older string payloads can be coerced safely.
    """
    out: list[str] = []
    for part in parts:
        if part is None:
            continue
        if isinstance(part, (list, tuple)):
            for item in part:
                text = str(item).strip() if item is not None else ""
                if text and text not in out:
                    out.append(text)
            continue
        text = str(part).strip()
        if text and text not in out:
            out.append(text)
    return out


def _has(db: Session, table: str) -> bool:
    try:
        return inspect(db.get_bind()).has_table(table)
    except Exception:
        return False


def _classify_run_status(status: str | None, error_code: str | None) -> str:
    s = (status or "").lower()
    err = (error_code or "").strip()
    if err == "emergency_paused" or s == "paused":
        return "paused"
    if s in {"failed", "error"} or (err and s not in {"completed", "ok", "success"}):
        return "failed"
    if s in {"skipped", "skip"}:
        return "skipped"
    if s in {"running", "pending", "claimed"}:
        return "interrupted" if s == "running" else s
    if s in {"completed", "ok", "success", "done"}:
        return "completed"
    if s:
        return s
    return "unverified"


def _operational_status(
    *,
    base_state: str,
    activity_level: str,
    paused: bool,
    schedule_on: bool,
    last_execution: datetime | None,
    flag_on: bool | None,
) -> str:
    if paused:
        return "paused"
    if flag_on is False:
        return "disabled"
    if base_state == "offline":
        return "failed"
    if base_state == "unverified":
        return "unverified"
    if activity_level == "active":
        return "working"
    if schedule_on and last_execution is None:
        return "scheduled"
    if schedule_on and activity_level in {"idle", "ready"}:
        # Waiting for the next durable window is scheduled work, not a failure.
        return "scheduled"
    if activity_level in {"idle", "ready"}:
        return "idle" if last_execution else "online"
    return base_state or "online"


def _growth_activity(db: Session, organization_id: str, health_agent: dict[str, Any]) -> dict[str, Any]:
    settings = None
    if _has(db, "nova_ga_engine_settings"):
        settings = db.query(GaEngineSettings).filter_by(organization_id=organization_id).one_or_none()

    runs: list[GaEngineRun] = []
    if _has(db, "nova_ga_engine_runs"):
        runs = (
            db.query(GaEngineRun)
            .filter_by(organization_id=organization_id)
            .order_by(GaEngineRun.created_at.desc())
            .limit(60)
            .all()
        )

    prospects = 0
    if _has(db, "nova_ga_engine_prospects"):
        prospects = (
            db.query(GaEngineProspect)
            .filter_by(organization_id=organization_id)
            .count()
        )

    heartbeat = None
    if _has(db, "nova_ga_worker_heartbeats"):
        heartbeat = (
            db.query(GaWorkerHeartbeat)
            .order_by(GaWorkerHeartbeat.last_beat_at.desc())
            .first()
        )

    classified = []
    completed = failed = skipped = interrupted = 0
    for run in runs:
        kind = _classify_run_status(run.status, run.error_code)
        if kind == "completed":
            completed += 1
        elif kind == "failed":
            failed += 1
        elif kind == "skipped":
            skipped += 1
        elif kind in {"interrupted", "running", "pending"}:
            interrupted += 1
        classified.append(
            {
                "window_key": run.window_key,
                "status": run.status,
                "classified": kind,
                "error_code": run.error_code or None,
                "attempt_number": run.attempt_number,
                "created_at": _iso(run.created_at),
                "created_at_chicago": _chicago(run.created_at),
                "updated_at": _iso(run.updated_at),
                "updated_at_chicago": _chicago(run.updated_at),
                "assignment_label": _next_window_local(run.window_key),
                "duration_hint": (
                    "completed_window"
                    if kind == "completed"
                    else ("failed_or_interrupted" if kind in {"failed", "interrupted"} else kind)
                ),
                "result_summary": {
                    "keys": sorted((run.result_json or {}).keys())[:12],
                    "messages_sent": (run.result_json or {}).get("messages_sent", 0),
                    "qualified": (run.result_json or {}).get("evaluation", {}).get("qualified")
                    if isinstance((run.result_json or {}).get("evaluation"), dict)
                    else None,
                    "rejected": (run.result_json or {}).get("evaluation", {}).get("rejected")
                    if isinstance((run.result_json or {}).get("evaluation"), dict)
                    else None,
                },
            }
        )

    last_run = runs[0] if runs else None
    now = datetime.now(timezone.utc)
    windows = schedule_windows(now, "America/Chicago")
    schedule_on = engine_schedule_enabled()
    paused = bool(settings and settings.emergency_paused)
    flag_on = growth_agent_enabled()
    operational = _operational_status(
        base_state=str(health_agent.get("state") or "unverified"),
        activity_level=str(health_agent.get("activity_level") or "ready"),
        paused=paused,
        schedule_on=schedule_on,
        last_execution=last_run.created_at if last_run else None,
        flag_on=flag_on,
    )

    current_task = "Waiting for next scheduled discovery window"
    if paused:
        current_task = "Emergency pause — external cycles held"
    elif not flag_on:
        current_task = "Growth Agent flag is off"
    elif not schedule_on:
        current_task = "Scheduler flag off — automatic ticks are not running"
    elif last_run and _classify_run_status(last_run.status, last_run.error_code) == "running":
        current_task = f"Executing {_next_window_local(last_run.window_key) or last_run.window_key}"
    elif operational == "scheduled":
        current_task = (
            f"Scheduled — next windows: discovery {windows.get('discover')}, "
            f"monitor {windows.get('monitor')} (America/Chicago)"
        )
    elif operational == "idle":
        current_task = "Idle — last windows recorded; waiting for next due window"

    owner_actions: list[str] = []
    if paused:
        owner_actions.append("Clear emergency pause when ready to resume automatic cycles.")
    if not schedule_on and flag_on:
        owner_actions.append("Enable NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED for browser-independent ticks.")
    if not authorized_mailbox_hint():
        owner_actions.append("Authorize business mailbox before live correspondence monitoring.")
    if failed:
        owner_actions.append("Review failed execution windows in Growth activity detail.")

    hb = None
    if heartbeat is not None:
        age = None
        if heartbeat.last_beat_at:
            beat = heartbeat.last_beat_at
            if beat.tzinfo is None:
                beat = beat.replace(tzinfo=timezone.utc)
            age = (now - beat).total_seconds()
        hb = {
            "worker_id": heartbeat.worker_id if hasattr(heartbeat, "worker_id") else getattr(heartbeat, "id", None),
            "status": heartbeat.status,
            "last_beat_at": _iso(heartbeat.last_beat_at),
            "fresh": age is not None and age < 900,
            "jobs_completed": getattr(heartbeat, "jobs_completed", None),
            "jobs_failed": getattr(heartbeat, "jobs_failed", None),
        }

    return {
        "agent_id": "growth_engine",
        "display_name": "Growth Engine",
        "current_assignment": (settings.pilot if settings and settings.pilot else "AMICOR buyer discovery pilot") or "AMICOR buyer discovery pilot",
        "operational_status": operational,
        "service_state": health_agent.get("state"),
        "current_task": current_task,
        "last_execution_at": _iso(last_run.created_at if last_run else None),
        "last_execution_at_chicago": _chicago(last_run.created_at if last_run else None),
        "next_scheduled_execution": {
            "discover_window": windows.get("discover"),
            "monitor_window": windows.get("monitor"),
            "follow_up_window": windows.get("follow_up"),
            "report_window": windows.get("report"),
            "human_readable": _as_human_readable(
                _next_window_local(windows.get("discover")),
                _next_window_local(windows.get("monitor")),
                _next_window_local(windows.get("follow_up")),
                _next_window_local(windows.get("report")),
            ),
            "timezone": "America/Chicago",
            "schedule_enabled": schedule_on,
            "note": "Two-hour monitor/follow-up windows and daily discovery/report. Independent of browser sessions when schedule flag is on.",
        },
        "execution_duration": "Per durable window claim; see individual run timestamps",
        "completed_assignments": completed,
        "failed_or_interrupted_assignments": failed + interrupted,
        "skipped_assignments": skipped,
        "rejected_listings_are_not_skipped_assignments": True,
        "pending_tasks": [
            "Daily discovery under the 20 qualified-prospect cap",
            "Two-hour correspondence monitoring (mailbox authorization required)",
            "Two-hour follow-up preparation (no live send until authorized)",
            "Daily activity report",
        ],
        "sources_researched": [],
        "sources_actually_contacted": [],
        "sources_note": "Growth execution windows record durable claims; contacted research sources appear on Work & Revenue discovery evidence.",
        "results_obtained": {
            "execution_windows_recorded": len(runs),
            "completed_execution_runs": completed,
            "prospects_persisted": prospects,
            "daily_cap": int(settings.daily_cap) if settings else 20,
            "live_outreach": False,
            "qualified_opportunities_are_separate_from_execution_runs": True,
        },
        "required_owner_actions": owner_actions,
        "execution_windows": classified,
        "execution_window_explanation": (
            "Each recorded window is a durable schedule claim (discover/monitor/follow_up/report). "
            "Statuses map to completed, skipped, failed, interrupted, or paused — not invented activity."
        ),
        "worker_heartbeat": hb,
        "emergency_paused": paused,
        "flag_enabled": flag_on,
        "schedule_enabled": schedule_on,
        "live_flags": {
            "ENGINE_SCHEDULE_ENABLED": schedule_on,
            "ENGINE_LIVE_OUTREACH": False,
            "AUTHORIZED_INBOX": bool(live_flags().get("AUTHORIZED_INBOX")),
        },
        "database_ready_is_not_active_execution": True,
        "browser_session_required": False,
        "charge": False,
        "live_email": False,
    }


def authorized_mailbox_hint() -> bool:
    return bool(live_flags().get("AUTHORIZED_INBOX"))


def _wr_activity(db: Session, organization_id: str, health_agent: dict[str, Any]) -> dict[str, Any]:
    discovery = discovery_diagnostics()
    live_on = live_discovery_enabled()
    last_cycle: dict[str, Any] = {}
    try:
        from app.core.nova.central_intelligence.background_ops import load_last_discovery_cycle

        last_cycle = load_last_discovery_cycle(db, organization_id)
    except Exception:
        last_cycle = {}
    table = _has(db, "nova_work_opportunities")
    jobs_table = _has(db, "nova_work_scheduler_jobs")
    opportunities = 0
    recent = 0
    last_discovered = None
    rejected = 0
    qualified = 0
    if table:
        from sqlalchemy import text

        try:
            opportunities = int(
                db.execute(
                    text("SELECT COUNT(*) FROM nova_work_opportunities WHERE organization_id = :org"),
                    {"org": organization_id},
                ).scalar()
                or 0
            )
            cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
            recent = int(
                db.execute(
                    text(
                        "SELECT COUNT(*) FROM nova_work_opportunities "
                        "WHERE organization_id = :org AND discovered_at >= :cutoff"
                    ),
                    {"org": organization_id, "cutoff": cutoff.replace(tzinfo=None)},
                ).scalar()
                or 0
            )
        except Exception:
            opportunities = health_agent.get("opportunity_count") or 0
            recent = 0
        try:
            from app.core.nova.work_revenue.models import NovaWorkOpportunity

            rows = (
                db.query(NovaWorkOpportunity)
                .filter_by(organization_id=organization_id)
                .order_by(NovaWorkOpportunity.discovered_at.desc())
                .limit(40)
                .all()
            )
            if rows:
                last_discovered = rows[0].discovered_at
            for row in rows:
                status = str(getattr(row, "status", "") or "").upper()
                if "REJECT" in status or "DISQUAL" in status:
                    rejected += 1
                elif "QUALIF" in status or status in {"READY", "APPROVED"}:
                    qualified += 1
        except Exception:
            pass

    scheduler_jobs = 0
    next_job = None
    if jobs_table:
        try:
            from app.core.nova.work_revenue.models import NovaWorkSchedulerJob

            jobs = (
                db.query(NovaWorkSchedulerJob)
                .filter_by(organization_id=organization_id)
                .order_by(NovaWorkSchedulerJob.created_at.desc())
                .limit(20)
                .all()
            )
            scheduler_jobs = len(jobs)
            for job in jobs:
                if str(getattr(job, "status", "") or "").lower() in {"pending", "prepared", "ready"}:
                    next_job = {
                        "job_kind": getattr(job, "job_kind", None),
                        "status": getattr(job, "status", None),
                        "period_key": getattr(job, "period_key", None),
                    }
                    break
        except Exception:
            scheduler_jobs = 0

    operational = _operational_status(
        base_state=str(health_agent.get("state") or "unverified"),
        activity_level=str(health_agent.get("activity_level") or "ready"),
        paused=False,
        schedule_on=live_on,
        last_execution=last_discovered,
        flag_on=True,
    )
    if not table:
        operational = "failed"

    current_task = "Contract discovery evaluation (no auto-submit)"
    if not table:
        current_task = "Work & Revenue storage unavailable"
    elif not live_on:
        current_task = "Discovery flag off — evaluation pipeline ready; live fetch stays gated"
    elif last_cycle.get("live_fetch_executed"):
        current_task = last_cycle.get("executive_summary") or "Last live discovery cycle recorded"
    elif recent == 0:
        current_task = "Idle — waiting for next independent discovery evaluation"

    owner_actions = []
    if not live_on:
        owner_actions.append("Set NOVA_V3_LIVE_DISCOVERY_ENABLED only when owner-authorized for read-only discovery.")
    owner_actions.append("Review qualified opportunities before any application — automatic submit stays off.")

    contacted = list(((last_cycle.get("searched") or {}).get("sources_contacted") or []))
    evaluation = last_cycle.get("evaluation") or {}
    cycle_qualified = int(evaluation.get("qualified") or 0)
    cycle_rejected = int(evaluation.get("rejected") or 0)
    cycle_evaluated = int(evaluation.get("evaluated") or 0)

    return {
        "agent_id": "work_revenue",
        "display_name": "Work & Revenue",
        "current_assignment": "Automatic contract discovery and qualification (no auto-submit)",
        "operational_status": operational if live_on else "scheduled",
        "service_state": health_agent.get("state"),
        "current_task": current_task,
        "last_execution_at": last_cycle.get("generated_at_utc") or _iso(last_discovered),
        "last_execution_at_chicago": _chicago(last_cycle.get("generated_at_utc") or last_discovered),
        "next_scheduled_execution": {
            "mode": "independent_background_with_growth_schedule" if live_on else "prepare_only_until_live_flag",
            "window_key": last_cycle.get("window_key"),
            "human_readable": _as_human_readable(
                _next_window_local(last_cycle.get("window_key"))
                or "Next Work & Revenue discovery rides the Growth schedule loop (America/Chicago)"
            ),
            "next_job": next_job,
            "timezone": "America/Chicago",
            "schedule_note": "Background discovery/report ticks ride the Growth schedule loop and do not require an open browser.",
            "live_discovery_enabled": live_on,
        },
        "execution_duration": "Per discovery evaluation batch",
        "completed_assignments": 1 if last_cycle.get("available") and last_cycle.get("live_fetch_executed") else 0,
        "failed_or_interrupted_assignments": 0,
        "skipped_assignments": 0,
        "rejected_listings": cycle_rejected or rejected,
        "qualified_opportunities": cycle_qualified or qualified,
        "rejected_listings_are_not_skipped_assignments": True,
        "pending_tasks": [
            "Search Minnesota, nationwide, and international permitted sources",
            "Reject expired, awarded, fee-gated, duplicate, employment-only, and unmet-qualification listings",
            "Record compensation, source links, deadlines, and fit scores",
            "Never auto-submit applications or accept contracts",
        ],
        "sources_researched": contacted,
        "sources_actually_contacted": contacted,
        "sources_note": (
            "Only sources contacted in the latest discovery cycle are listed. "
            "Configured-but-unused providers are omitted."
            if contacted
            else "No live discovery sources have been contacted yet for this account."
        ),
        "results_obtained": {
            "opportunities_persisted": opportunities,
            "recent_72h": recent,
            "scheduler_jobs_recorded": scheduler_jobs,
            "last_cycle_evaluated": cycle_evaluated or evaluation.get("evaluated"),
            "last_cycle_qualified": cycle_qualified or evaluation.get("qualified"),
            "last_cycle_rejected": cycle_rejected or evaluation.get("rejected"),
            "auto_submit": False,
            "discovery_diagnostics": discovery,
            "last_discovery_available": bool(last_cycle.get("available")),
            "execution_runs_separate_from_qualified_and_rejected": True,
        },
        "required_owner_actions": owner_actions,
        "database_ready_is_not_active_execution": True,
        "browser_session_required": False,
        "charge": False,
        "live_email": False,
    }


def _ops_activity(db: Session, organization_id: str, health_agent: dict[str, Any]) -> dict[str, Any]:
    ready = ops_tables_ready(db)
    task_count = health_agent.get("task_count")
    operational = "disabled"
    if ready:
        operational = "online" if health_agent.get("activity_level") != "idle" else "idle"
        if health_agent.get("activity_level") == "active":
            operational = "working"
    else:
        operational = "failed"

    return {
        "agent_id": "operations_agent",
        "display_name": "Operations Agent",
        "current_assignment": "Commercial delivery readiness (autonomous execution disabled)",
        "operational_status": operational,
        "service_state": health_agent.get("state"),
        "current_task": (
            "Advisory monitoring only — autonomous fulfillment stays disabled"
            if ready
            else "Operations storage unavailable"
        ),
        "last_execution_at": None,
        "next_scheduled_execution": {
            "autonomous_execution": False,
            "synthetic_fulfillment_enabled": synthetic_fulfillment_enabled(),
            "human_readable": _as_human_readable(
                "No autonomous external actions. Owner-approved fulfillment remains gated."
            ),
            "note": "No autonomous external actions. Owner-approved fulfillment remains gated.",
        },
        "execution_duration": "n/a — autonomous execution disabled",
        "completed_assignments": 0,
        "failed_or_interrupted_assignments": 0,
        "skipped_assignments": 0,
        "pending_tasks": [
            "Track assigned delivery work when present",
            "Keep synthetic fulfillment separate from commercial readiness",
        ],
        "sources_researched": [],
        "results_obtained": {
            "task_count": task_count if task_count is not None else "unavailable",
            "tables_ready": ready,
            "execution_disabled": True,
        },
        "required_owner_actions": [
            "Do not enable synthetic production fulfillment without explicit approval.",
        ],
        "database_ready_is_not_active_execution": True,
        "browser_session_required": False,
        "charge": False,
        "live_email": False,
    }


def agent_activity_dashboards(db: Session, organization_id: str) -> dict[str, Any]:
    health = verify_agent_health(db, organization_id)
    by_id = {item["id"]: item for item in health.get("agents") or []}
    growth = _growth_activity(db, organization_id, by_id.get("growth_engine") or {})
    wr = _wr_activity(db, organization_id, by_id.get("work_revenue") or {})
    ops = _ops_activity(db, organization_id, by_id.get("operations_agent") or {})
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "assumed_active_from_database_alone": False,
        "agents": [growth, wr, ops],
        "by_id": {
            "growth_engine": growth,
            "work_revenue": wr,
            "operations_agent": ops,
        },
        "health_summary": {
            "state_counts": health.get("state_counts"),
            "verified_online": health.get("verified_online"),
            "emergency_paused": health.get("emergency_paused"),
        },
        "scheduling_reliability": {
            "growth_schedule_enabled": engine_schedule_enabled(),
            "growth_browser_independent": True,
            "work_revenue_browser_independent": True,
            "concurrent_execution_protection": "durable_window_claims",
            "duplicate_task_prevention": True,
            "emergency_pause_enforced": True,
            "missed_run_recovery": "unclaimed_windows_remain_runnable_after_pause_clear",
            "failure_alerts": "surfaced_in_auto_reports_and_agent_dashboards",
        },
        "charge": False,
        "live_email": False,
    }
