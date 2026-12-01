"""Independent background execution for Central Intelligence agents.

Durable once-per-window discovery with concurrency protection.
Browser sessions are not required. Simulated fixtures are never presented as live research.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.auto_reports import build_automatic_reports
from app.core.nova.central_intelligence.marketing_acquisition import run_marketing_sync_tick
from app.core.nova.central_intelligence.wr_discovery_cycle import run_work_revenue_discovery_cycle
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineRun, GaEngineSettings
from app.core.nova.work_revenue.flags import live_discovery_enabled

logger = logging.getLogger("amicor.nova.central_intelligence.background_ops")

_LEASE = timedelta(minutes=20)
_CONTRACT_PROVIDERS = ("mn_osp", "sam_gov")
_EMPLOYMENT_PROVIDERS = ("remotive", "remoteok", "jobicy")
_EMPLOYMENT_TEXT = re.compile(
    r"\b(full[- ]time|w-?2|employee|staff position|permanent hire|benefits package)\b",
    re.I,
)
_CONTRACT_TEXT = re.compile(
    r"\b(contract|contractor|1099|freelance|vendor|rfp|solicitation|statement of work|sow)\b",
    re.I,
)


def _iso(moment: datetime | None = None) -> str:
    value = moment or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _zone() -> ZoneInfo:
    try:
        return ZoneInfo("America/Chicago")
    except Exception:
        return ZoneInfo("UTC")


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def wr_discovery_window_key(moment: datetime | None = None) -> str:
    local = _aware(moment or datetime.now(timezone.utc)).astimezone(_zone())
    return f"wr-discover:{local.date().isoformat()}"


def product_health_window_key(moment: datetime | None = None) -> str:
    """Daily durable window for safe product health probes (rides existing schedule loop)."""
    local = _aware(moment or datetime.now(timezone.utc)).astimezone(_zone())
    return f"prod-health:{local.date().isoformat()}"


def report_period_keys(moment: datetime | None = None) -> dict[str, str]:
    local = _aware(moment or datetime.now(timezone.utc)).astimezone(_zone())
    iso_year, iso_week, _ = local.isocalendar()
    return {
        "daily": f"daily:{local.date().isoformat()}",
        "weekly": f"weekly:{iso_year}-W{iso_week:02d}",
        "monthly": f"monthly:{local.year:04d}-{local.month:02d}",
    }


def _claim_wr_window(db: Session, organization_id: str, window_key: str, moment: datetime) -> tuple[GaEngineRun | None, str]:
    """Durable claim. Returns (run, action) where action is execute|replay|busy|exhausted|paused."""
    settings = db.query(GaEngineSettings).filter_by(organization_id=organization_id).one_or_none()
    if settings and settings.emergency_paused:
        return None, "paused"

    run = db.query(GaEngineRun).filter_by(organization_id=organization_id, window_key=window_key).one_or_none()
    if run is None:
        run = GaEngineRun(
            id=str(uuid4()),
            organization_id=organization_id,
            window_key=window_key,
            status="running",
            attempt_number=1,
            max_attempts=3,
            result_json={},
            error_code="",
        )
        db.add(run)
        db.commit()
        return run, "execute"
    if run.status == "completed" and run.result_json:
        return run, "replay"
    if run.status == "running":
        updated = run.updated_at or run.created_at
        if updated is not None and _aware(updated) > moment - _LEASE:
            return run, "busy"
    if int(run.attempt_number or 0) >= int(run.max_attempts or 3) and run.status in {"failed", "exhausted", "running"}:
        run.status = "exhausted"
        db.commit()
        return run, "exhausted"
    run.status = "running"
    run.attempt_number = int(run.attempt_number or 0) + 1
    run.updated_at = datetime.utcnow()
    run.error_code = ""
    db.commit()
    return run, "execute"


def _classify_buyer_kind(raw: dict[str, Any], provider_id: str) -> str:
    if provider_id in _CONTRACT_PROVIDERS:
        return "contract"
    text = " ".join(
        str(raw.get(k) or "")
        for k in ("title", "opportunity_title", "description", "job_type", "contract_type", "compensation_text")
    )
    if _EMPLOYMENT_TEXT.search(text) and not _CONTRACT_TEXT.search(text):
        return "employment"
    if provider_id in _EMPLOYMENT_PROVIDERS:
        if _CONTRACT_TEXT.search(text):
            return "contract"
        return "employment"
    if _CONTRACT_TEXT.search(text):
        return "contract"
    return "unspecified"


def _extract_deadlines(raw: dict[str, Any]) -> dict[str, Any]:
    """Never treat publication date as an application deadline."""
    publication = raw.get("publication_date") or raw.get("published_at")
    closing = (
        raw.get("application_deadline")
        or raw.get("closes_at")
        or raw.get("closing_date")
        or raw.get("deadline_at")
        or raw.get("response_deadline")
    )
    # Only use generic "deadline" when it is not clearly a publication field.
    generic = raw.get("deadline")
    if generic and not closing and generic != publication:
        closing = generic
    return {
        "publication_date": publication,
        "application_deadline": closing,
        "deadline": closing,  # evaluated as closing only
        "deadline_is_publication_date": False,
        "deadline_available": closing is not None,
        "publication_date_available": publication is not None,
    }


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
            "simulated_presented_as_live": False,
            "simulated_fallback_used": False,
        }

    from app.core.nova.v3.multi_source_discovery import (
        JobicyLiveProvider,
        MinnesotaOspLiveProvider,
        RemotiveLiveProvider,
        RemoteOkLiveProvider,
        SamGovLiveProvider,
        sam_gov_key_configured,
    )

    default_queries = queries or [
        "software development services contract",
        "website development vendor",
        "business automation contractor",
        "administrative support contract",
        "crm implementation services",
        "market research contract",
        "database analysis services",
        "digital services contractor",
    ]
    # Contract / procurement sources first; employment feeds are secondary.
    providers = [
        MinnesotaOspLiveProvider(),
    ]
    if sam_gov_key_configured():
        providers.append(SamGovLiveProvider())
    providers.extend(
        [
            RemotiveLiveProvider(),
            RemoteOkLiveProvider(),
            JobicyLiveProvider(),
        ]
    )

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
                    if bool(raw.get("simulated")):
                        continue
                    deadlines = _extract_deadlines(raw)
                    buyer_kind = _classify_buyer_kind(raw, pid)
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
                        "skills_required": raw.get("skills_required") or [],
                        "physical_presence_required": "false"
                        if str(raw.get("remote_status") or "").lower() == "remote"
                        else "unknown",
                        "is_synthetic": False,
                        "buyer_kind": buyer_kind,
                        "provider_query": query,
                        **deadlines,
                    }
                    candidates.append(item)
                per_source[pid] = per_source.get(pid, 0) + len(rows)
            except Exception as exc:
                errors.append({"provider": pid, "query": query, "error": type(exc).__name__[:80]})
        if source_ok:
            if pid not in sources_contacted:
                sources_contacted.append(pid)
        else:
            sources_unavailable.append(pid)

    # Prefer contracts / service buyers over ordinary employment listings.
    rank = {"contract": 0, "unspecified": 1, "employment": 2}
    candidates.sort(key=lambda row: (rank.get(str(row.get("buyer_kind") or "unspecified"), 1), str(row.get("opportunity_title") or "")))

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
        "simulated_fallback_used": False,
        "prioritized_contracts_over_employment": True,
    }


def _persist_evaluated_opportunities(
    db: Session,
    organization_id: str,
    *,
    cycle_id: str,
    items: list[dict[str, Any]],
    actor_user_id: str | None,
) -> int:
    stored = 0
    for item in items:
        try:
            key = str(item.get("opportunity_key") or item.get("fingerprint") or uuid4().hex)[:36]
            db.add(
                GaAuditEvent(
                    id=str(uuid4()),
                    organization_id=organization_id,
                    actor_user_id=actor_user_id or "ci-background",
                    action="ci.work_revenue.evaluated_opportunity",
                    entity_type="evaluated_opportunity",
                    entity_id=key,
                    summary=(
                        f"{item.get('decision')}: {item.get('company_or_organization')} — "
                        f"{item.get('opportunity_title')}"
                    )[:500],
                    payload_redacted_json={
                        "opportunity_key": key,
                        "cycle_id": cycle_id,
                        "company_or_organization": item.get("company_or_organization"),
                        "opportunity_title": item.get("opportunity_title"),
                        "source": item.get("source"),
                        "source_url": item.get("source_url"),
                        "service_requirements": item.get("service_requirements"),
                        "compensation": item.get("compensation"),
                        "compensation_available": item.get("compensation") is not None,
                        "application_deadline": item.get("application_deadline") or item.get("deadline"),
                        "publication_date": item.get("publication_date"),
                        "deadline_available": bool(item.get("application_deadline") or item.get("deadline")),
                        "eligibility": item.get("eligibility") or item.get("capability_match"),
                        "qualification_score": item.get("qualification_score"),
                        "qualification_or_rejection_reason": item.get("reason"),
                        "filter_status": item.get("decision"),
                        "buyer_kind": item.get("buyer_kind"),
                        "recommended_next_action": item.get("recommended_next_action"),
                        "record_kind": "actual",
                        "is_synthetic": False,
                        "auto_submit": False,
                    },
                )
            )
            stored += 1
        except Exception:
            continue
    try:
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return 0
    return stored


def run_independent_discovery_cycle(
    db: Session,
    organization_id: str,
    *,
    actor_user_id: str | None = "ci-background",
    force: bool = False,
) -> dict[str, Any]:
    """Execute at most one durable WR discovery window per local day."""
    moment = datetime.now(timezone.utc)
    window_key = wr_discovery_window_key(moment)
    if not force:
        run, action = _claim_wr_window(db, organization_id, window_key, moment)
        if action == "paused":
            return {
                "cycle_id": None,
                "window_key": window_key,
                "status": "paused",
                "live_fetch_executed": False,
                "executive_summary": "Emergency pause is active — WR discovery window was not claimed.",
                "duplicate": False,
                "auto_submit": False,
                "evaluation": {"evaluated": 0, "qualified": 0, "rejected": 0, "pending_review": 0, "items": []},
                "searched": {"sources_contacted": [], "records_considered": 0},
            }
        if action == "replay":
            stored = dict((run.result_json if run else {}) or {})
            stored["duplicate"] = True
            stored["status"] = "replay"
            stored["window_key"] = window_key
            stored["retrieved_from_durable_window"] = True
            return stored
        if action == "busy":
            return {
                "cycle_id": None,
                "window_key": window_key,
                "status": "busy",
                "duplicate": True,
                "live_fetch_executed": False,
                "executive_summary": "WR discovery window is already running.",
                "auto_submit": False,
                "evaluation": {"evaluated": 0, "qualified": 0, "rejected": 0, "pending_review": 0, "items": []},
                "searched": {"sources_contacted": [], "records_considered": 0},
            }
        if action == "exhausted":
            return {
                "cycle_id": None,
                "window_key": window_key,
                "status": "exhausted",
                "live_fetch_executed": False,
                "executive_summary": "WR discovery window attempts exhausted for this day.",
                "auto_submit": False,
                "evaluation": {"evaluated": 0, "qualified": 0, "rejected": 0, "pending_review": 0, "items": []},
                "searched": {"sources_contacted": [], "records_considered": 0},
            }
    else:
        run = None
        action = "execute"

    fetch = fetch_live_public_candidates()
    if not fetch["live_fetch_executed"]:
        result = {
            "cycle_id": f"wr-bg-{uuid4().hex[:12]}",
            "organization_id": organization_id,
            "window_key": window_key,
            "generated_at_utc": _iso(moment),
            "source_mode": "live_discovery_off",
            "live_fetch_executed": False,
            "live_discovery_enabled": False,
            "simulated_fallback_used": False,
            "auto_submit": False,
            "executive_summary": (
                "Live discovery is off. No public sources were contacted and no simulated "
                "fixtures were substituted. Enable NOVA_V3_LIVE_DISCOVERY_ENABLED for genuine research."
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
            "status": "completed",
            "charge": False,
            "live_email": False,
        }
        _finalize_window(db, run, result)
        _persist_discovery_audit(db, organization_id, result, actor_user_id=actor_user_id)
        return result

    cycle = run_work_revenue_discovery_cycle(
        db,
        organization_id,
        candidates=fetch["candidates"],
        actor_user_id=actor_user_id,
        persist_audit=False,
        allow_simulated_fallback=False,
    )
    cycle_id = str(cycle.get("cycle_id") or f"wr-bg-{uuid4().hex[:12]}")
    cycle["cycle_id"] = cycle_id
    cycle["window_key"] = window_key
    cycle["live_fetch_executed"] = True
    cycle["source_mode"] = "live_public_providers"
    cycle["sources_contacted"] = fetch["sources_contacted"]
    cycle["sources_unavailable"] = fetch["sources_unavailable"]
    cycle["per_source_counts"] = fetch.get("per_source_counts") or {}
    cycle["fetch_errors"] = fetch.get("errors") or []
    cycle["simulated_fallback_used"] = False
    cycle["simulated_presented_as_live"] = False
    cycle["searched"] = {
        "minnesota": "mn_osp" in fetch["sources_contacted"],
        "nationwide": any(s in fetch["sources_contacted"] for s in ("remotive", "remoteok", "jobicy", "sam_gov")),
        "international": any(s in fetch["sources_contacted"] for s in ("remotive", "remoteok", "jobicy")),
        "records_considered": len(fetch["candidates"]),
        "sources_contacted": fetch["sources_contacted"],
        "sources_unavailable": fetch["sources_unavailable"],
        "queries": fetch.get("queries") or [],
        "prioritized_contracts_over_employment": True,
    }
    if not fetch["candidates"]:
        cycle["executive_summary"] = (
            "Live sources were contacted and returned zero genuine candidates. "
            "No simulated fixtures were substituted."
        )
    items = list((cycle.get("evaluation") or {}).get("items") or [])
    for item in items:
        item["cycle_id"] = cycle_id
        item["publication_date"] = item.get("publication_date")
        item["application_deadline"] = item.get("application_deadline") or item.get("deadline")
    stored = _persist_evaluated_opportunities(
        db,
        organization_id,
        cycle_id=cycle_id,
        items=items,
        actor_user_id=actor_user_id,
    )
    cycle["evaluated_opportunities_persisted"] = stored
    cycle["status"] = "completed"
    cycle["duplicate"] = False

    _persist_discovery_audit(db, organization_id, cycle, actor_user_id=actor_user_id)
    try:
        db.add(
            GaAuditEvent(
                id=str(uuid4()),
                organization_id=organization_id,
                actor_user_id=actor_user_id or "ci-background",
                action="ci.work_revenue.live_discovery_evidence",
                entity_type="discovery_cycle",
                entity_id=cycle_id[:36],
                summary=(
                    f"Cycle {cycle_id}: sources {', '.join(fetch['sources_contacted']) or 'none'}; "
                    f"evaluated {cycle.get('evaluation', {}).get('evaluated', 0)}; "
                    f"persisted {stored}."
                )[:500],
                payload_redacted_json={
                    "cycle_id": cycle_id,
                    "window_key": window_key,
                    "sources_contacted": fetch["sources_contacted"],
                    "sources_unavailable": fetch["sources_unavailable"],
                    "per_source_counts": fetch.get("per_source_counts"),
                    "queried_at_utc": fetch.get("queried_at_utc"),
                    "records_considered": len(fetch["candidates"]),
                    "live_fetch_executed": True,
                    "simulated_fallback_used": False,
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

    _finalize_window(db, run, cycle)
    return cycle


def _finalize_window(db: Session, run: GaEngineRun | None, result: dict[str, Any]) -> None:
    if run is None:
        return
    try:
        # Keep result compact enough for JSON column while retaining evidence.
        compact = {
            "cycle_id": result.get("cycle_id"),
            "window_key": result.get("window_key"),
            "status": result.get("status") or "completed",
            "live_fetch_executed": result.get("live_fetch_executed"),
            "source_mode": result.get("source_mode"),
            "executive_summary": result.get("executive_summary"),
            "searched": result.get("searched"),
            "evaluation": {
                "evaluated": (result.get("evaluation") or {}).get("evaluated", 0),
                "qualified": (result.get("evaluation") or {}).get("qualified", 0),
                "rejected": (result.get("evaluation") or {}).get("rejected", 0),
                "pending_review": (result.get("evaluation") or {}).get("pending_review", 0),
            },
            "simulated_fallback_used": False,
            "auto_submit": False,
            "generated_at_utc": result.get("generated_at_utc") or _iso(),
        }
        run.status = "completed"
        run.result_json = compact
        run.error_code = ""
        run.updated_at = datetime.utcnow()
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass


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
                    "cycle_id": result.get("cycle_id"),
                    "window_key": result.get("window_key"),
                    "live_fetch_executed": result.get("live_fetch_executed"),
                    "source_mode": result.get("source_mode"),
                    "evaluated": (result.get("evaluation") or {}).get("evaluated", 0),
                    "qualified": (result.get("evaluation") or {}).get("qualified", 0),
                    "rejected": (result.get("evaluation") or {}).get("rejected", 0),
                    "pending_review": (result.get("evaluation") or {}).get("pending_review", 0),
                    "sources_contacted": (result.get("searched") or {}).get("sources_contacted") or [],
                    "simulated_fallback_used": False,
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
            "retrieved_only": True,
        }
    payload = dict(row.payload_redacted_json or {})
    evidence_payload = dict(evidence.payload_redacted_json or {}) if evidence else {}
    return {
        "available": True,
        "cycle_id": payload.get("cycle_id") or row.entity_id,
        "window_key": payload.get("window_key"),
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
            "sources_contacted": evidence_payload.get("sources_contacted")
            or payload.get("sources_contacted")
            or [],
            "sources_unavailable": evidence_payload.get("sources_unavailable") or [],
            "records_considered": evidence_payload.get("records_considered") or payload.get("evaluated", 0),
        },
        "retrieved_only": True,
        "simulated_fallback_used": False,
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
                "cycle_id": payload.get("cycle_id"),
                "period_key": payload.get("period_key"),
            }
        )
        if kind and kind not in reports:
            reports[kind] = {
                "kind": kind,
                "title": kind.replace("_", " ").title(),
                "summary": row.summary,
                "generated_at_local": payload.get("generated_at_local") or _local_label(row.created_at),
                "counts": payload.get("counts"),
                "cycle_id": payload.get("cycle_id"),
                "period_key": payload.get("period_key"),
                "sources_contacted": payload.get("sources_contacted") or [],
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


def run_product_health_tick(
    db: Session,
    organization_id: str,
    *,
    actor_user_id: str | None = "ci-background",
) -> dict[str, Any]:
    """Once-per-day safe product health probes on the existing background schedule.

    Never mutates product data, publishes, sends mail, or charges.
    """
    moment = datetime.now(timezone.utc)
    window_key = product_health_window_key(moment)
    run, action = _claim_wr_window(db, organization_id, window_key, moment)
    if action == "paused":
        return {"status": "paused", "window_key": window_key, "mutating_actions": False, "charge": False}
    if action == "busy":
        return {
            "status": "busy",
            "window_key": window_key,
            "duplicate_prevention": True,
            "mutating_actions": False,
            "charge": False,
        }
    if action == "exhausted":
        return {"status": "exhausted", "window_key": window_key, "mutating_actions": False, "charge": False}
    if action == "replay" and run is not None:
        payload = dict(run.result_json or {})
        payload["status"] = "replay"
        payload["duplicate"] = True
        payload["window_key"] = window_key
        return payload

    try:
        from app.core.nova.central_intelligence.product_probes import run_product_health_probes

        summary = run_product_health_probes(db=db, organization_id=organization_id)
    except Exception as exc:
        if run is not None:
            run.status = "failed"
            run.error_code = type(exc).__name__
            db.commit()
        return {
            "status": "failed",
            "window_key": window_key,
            "error": type(exc).__name__,
            "mutating_actions": False,
            "charge": False,
            "live_email": False,
            "publish": False,
        }

    result = {
        "status": "completed",
        "window_key": window_key,
        "organization_id": organization_id,
        "actor_user_id": actor_user_id,
        "generated_at_utc": summary.get("generated_at_utc") or _iso(),
        "probed_count": summary.get("probed_count"),
        "verified_operational": summary.get("verified_operational"),
        "partially_verified": summary.get("partially_verified"),
        "unverified": summary.get("unverified"),
        "protected": summary.get("protected"),
        "not_built": summary.get("not_built"),
        "service_version": summary.get("service_version"),
        "mutating_actions": False,
        "charge": False,
        "live_email": False,
        "publish": False,
        "registry_alone_insufficient": True,
    }
    if run is not None:
        run.status = "completed"
        run.result_json = result
        run.error_code = ""
        db.commit()
    return result


def run_organization_background_tick(
    db: Session,
    organization_id: str,
    *,
    actor_user_id: str | None = "ci-background",
) -> dict[str, Any]:
    """Durable discovery (once per day window) + period-bound automatic reports."""
    discovery = run_independent_discovery_cycle(
        db,
        organization_id,
        actor_user_id=actor_user_id,
    )
    reports = build_automatic_reports(
        db,
        organization_id,
        persist=True,
        cycle_id=discovery.get("cycle_id"),
        sources_contacted=(discovery.get("searched") or {}).get("sources_contacted") or [],
        discovery_summary=discovery.get("executive_summary"),
        evaluation=discovery.get("evaluation") or {},
    )
    marketing = run_marketing_sync_tick(
        db,
        organization_id,
        actor_user_id=actor_user_id,
    )
    product_health = run_product_health_tick(
        db,
        organization_id,
        actor_user_id=actor_user_id,
    )
    return {
        "organization_id": organization_id,
        "discovery": {
            "cycle_id": discovery.get("cycle_id"),
            "window_key": discovery.get("window_key"),
            "status": discovery.get("status"),
            "duplicate": discovery.get("duplicate"),
            "live_fetch_executed": discovery.get("live_fetch_executed"),
            "evaluated": (discovery.get("evaluation") or {}).get("evaluated"),
            "qualified": (discovery.get("evaluation") or {}).get("qualified"),
            "sources_contacted": (discovery.get("searched") or {}).get("sources_contacted"),
        },
        "marketing_sync": {
            "window_key": marketing.get("window_key"),
            "status": marketing.get("status"),
            "duplicate": marketing.get("duplicate"),
            "publish": False,
            "next_scheduled_operation": marketing.get("next_scheduled_operation"),
        },
        "product_health": {
            "window_key": product_health.get("window_key"),
            "status": product_health.get("status"),
            "duplicate": product_health.get("duplicate"),
            "verified_operational": product_health.get("verified_operational"),
            "partially_verified": product_health.get("partially_verified"),
            "unverified": product_health.get("unverified"),
            "mutating_actions": False,
            "charge": False,
        },
        "reports_persisted": list((reports.get("persisted_report_ids") or {}).keys()),
        "generated_at_utc": _iso(),
        "browser_required": False,
        "auto_submit": False,
        "charge": False,
        "live_email": False,
        "publish": False,
    }


def run_background_ops_once(session_factory) -> dict[str, Any]:
    """Process all Growth/CI organizations once. Used by the schedule loop."""
    db = session_factory()
    processed = 0
    results = []
    try:
        orgs = [row.organization_id for row in db.query(GaEngineSettings).all()]
        if not orgs:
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
