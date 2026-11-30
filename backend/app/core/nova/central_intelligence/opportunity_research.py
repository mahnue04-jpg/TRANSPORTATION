"""Unified opportunity research history across Growth and Work & Revenue."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.growth_agent.engine_central_intelligence import shared_opportunity_id
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineProspect


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc).isoformat()
    return value.astimezone(timezone.utc).isoformat()


def _has(db: Session, table: str) -> bool:
    try:
        return inspect(db.get_bind()).has_table(table)
    except Exception:
        return False


def _dedupe_key(*, organization_id: str, company: str, title: str, source_url: str) -> str:
    return shared_opportunity_id(
        organization_id=organization_id,
        company_name=company or "",
        opportunity_title=title or "",
        source_url=source_url or "",
    )


def _filter_bucket(status: str, *, expired: bool = False) -> str:
    if expired:
        return "expired"
    s = (status or "").lower()
    if any(token in s for token in ("reject", "disqual", "declined", "unsuitable")):
        return "rejected"
    if any(token in s for token in ("qualif", "ready", "approved", "shortlist")):
        return "qualified"
    if any(token in s for token in ("expir", "closed", "awarded", "archiv")):
        return "expired"
    return "pending_review"


def opportunity_research_history(
    db: Session,
    organization_id: str,
    *,
    status_filter: str | None = None,
    limit: int = 80,
) -> dict[str, Any]:
    """Record and display evaluated opportunities from persisted evidence."""
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    # Durable evaluated opportunities from independent WR discovery cycles.
    if _has(db, "nova_ga_audit_events"):
        for audit in (
            db.query(GaAuditEvent)
            .filter(
                GaAuditEvent.organization_id == organization_id,
                GaAuditEvent.action == "ci.work_revenue.evaluated_opportunity",
            )
            .order_by(GaAuditEvent.created_at.desc())
            .limit(limit)
            .all()
        ):
            payload = dict(audit.payload_redacted_json or {})
            key = str(payload.get("opportunity_key") or audit.entity_id or "")
            if not key or key in seen:
                continue
            seen.add(key)
            decision = str(payload.get("filter_status") or payload.get("decision") or "pending_review")
            bucket = _filter_bucket(decision)
            rows.append(
                {
                    "opportunity_key": key,
                    "source_system": "work_revenue_discovery",
                    "cycle_id": payload.get("cycle_id"),
                    "company_or_organization": payload.get("company_or_organization") or "Unknown",
                    "opportunity_title": payload.get("opportunity_title") or "Untitled",
                    "source": payload.get("source") or "Live discovery",
                    "source_url": payload.get("source_url"),
                    "source_url_available": bool(payload.get("source_url")),
                    "service_requirements": payload.get("service_requirements") or payload.get("opportunity_title"),
                    "compensation": payload.get("compensation"),
                    "compensation_available": bool(payload.get("compensation_available")),
                    "deadline": payload.get("application_deadline") or payload.get("deadline"),
                    "publication_date": payload.get("publication_date"),
                    "deadline_available": bool(payload.get("deadline_available")),
                    "eligibility": payload.get("eligibility") or "Evaluated",
                    "capability_match": payload.get("eligibility") or decision,
                    "qualification_score": payload.get("qualification_score"),
                    "qualification_or_rejection_reason": payload.get("qualification_or_rejection_reason") or decision,
                    "recommended_next_action": payload.get("recommended_next_action") or "Monitor",
                    "filter_status": bucket,
                    "buyer_kind": payload.get("buyer_kind"),
                    "record_kind": payload.get("record_kind") or "actual",
                    "is_synthetic": bool(payload.get("is_synthetic")),
                    "evaluated_at": _iso(audit.created_at),
                }
            )

    if _has(db, "nova_ga_engine_prospects"):
        for prospect in (
            db.query(GaEngineProspect)
            .filter_by(organization_id=organization_id)
            .order_by(GaEngineProspect.created_at.desc())
            .limit(limit)
            .all()
        ):
            key = prospect.fingerprint or _dedupe_key(
                organization_id=organization_id,
                company=prospect.company_name,
                title=prospect.title,
                source_url=prospect.source_url or "",
            )
            if key in seen:
                continue
            seen.add(key)
            bucket = _filter_bucket(prospect.status)
            rows.append(
                {
                    "opportunity_key": key,
                    "source_system": "growth_engine",
                    "company_or_organization": prospect.company_name,
                    "opportunity_title": prospect.title,
                    "source": prospect.source_name or "Growth discovery",
                    "source_url_available": bool(prospect.source_url),
                    "service_requirements": prospect.summary or prospect.title,
                    "compensation": None,
                    "compensation_available": False,
                    "deadline": None,
                    "deadline_available": False,
                    "eligibility": "Evaluated against AMICOR service catalog and rejection policy",
                    "capability_match": prospect.fit_reason or "recorded",
                    "qualification_score": prospect.score,
                    "qualification_or_rejection_reason": prospect.fit_reason or prospect.status,
                    "recommended_next_action": (
                        "Owner review — do not auto-submit"
                        if bucket == "qualified"
                        else ("Archive / skip" if bucket in {"rejected", "expired"} else "Continue qualification")
                    ),
                    "filter_status": bucket,
                    "record_kind": "simulated" if prospect.is_synthetic else "actual",
                    "is_synthetic": bool(prospect.is_synthetic),
                    "evaluated_at": _iso(prospect.created_at),
                }
            )

    if _has(db, "nova_work_opportunities"):
        try:
            from app.core.nova.work_revenue.models import NovaWorkOpportunity

            for opp in (
                db.query(NovaWorkOpportunity)
                .filter_by(organization_id=organization_id)
                .order_by(NovaWorkOpportunity.discovered_at.desc())
                .limit(limit)
                .all()
            ):
                company = getattr(opp, "company_name", None) or getattr(opp, "client_name", None) or "Unknown organization"
                title = getattr(opp, "opportunity_title", None) or getattr(opp, "title", None) or "Untitled"
                source_url = getattr(opp, "source_url", None) or ""
                key = getattr(opp, "fingerprint", None) or _dedupe_key(
                    organization_id=organization_id,
                    company=str(company),
                    title=str(title),
                    source_url=str(source_url),
                )
                if key in seen:
                    # Prevent duplicates across Growth and Work & Revenue.
                    continue
                seen.add(key)
                status = str(getattr(opp, "status", "") or "")
                bucket = _filter_bucket(status)
                amount = getattr(opp, "compensation_amount", None)
                deadline = getattr(opp, "deadline_at", None) or getattr(opp, "closes_at", None)
                rows.append(
                    {
                        "opportunity_key": key,
                        "source_system": "work_revenue",
                        "company_or_organization": company,
                        "opportunity_title": title,
                        "source": getattr(opp, "source", None) or getattr(opp, "source_type", None) or "Work & Revenue",
                        "source_url_available": bool(source_url),
                        "service_requirements": (getattr(opp, "description", None) or getattr(opp, "requirements", None) or title)[:400],
                        "compensation": amount,
                        "compensation_available": amount is not None,
                        "deadline": _iso(deadline) if isinstance(deadline, datetime) else (str(deadline) if deadline else None),
                        "deadline_available": deadline is not None,
                        "eligibility": "Capability and qualification guards applied",
                        "capability_match": getattr(opp, "capability_match", None) or status or "recorded",
                        "qualification_score": getattr(opp, "fit_score", None) or getattr(opp, "score", None),
                        "qualification_or_rejection_reason": getattr(opp, "qualification_notes", None)
                        or getattr(opp, "rejection_reason", None)
                        or status
                        or "Evaluated",
                        "recommended_next_action": (
                            "Owner review — automatic application is disabled"
                            if bucket == "qualified"
                            else ("No further action" if bucket in {"rejected", "expired"} else "Pending owner review")
                        ),
                        "filter_status": bucket,
                        "record_kind": "simulated" if getattr(opp, "is_synthetic", False) else "actual",
                        "is_synthetic": bool(getattr(opp, "is_synthetic", False)),
                        "evaluated_at": _iso(getattr(opp, "discovered_at", None) or getattr(opp, "created_at", None)),
                    }
                )
        except Exception:
            pass

    filters = {
        "qualified": 0,
        "rejected": 0,
        "pending_review": 0,
        "expired": 0,
    }
    for row in rows:
        filters[row["filter_status"]] = filters.get(row["filter_status"], 0) + 1

    filtered = rows
    if status_filter and status_filter in filters:
        filtered = [row for row in rows if row["filter_status"] == status_filter]

    return {
        "available": True,
        "total_evaluated": len(rows),
        "returned": len(filtered),
        "filters": filters,
        "active_filter": status_filter or "all",
        "duplicate_prevention": "shared_opportunity_fingerprint_across_growth_and_work_revenue",
        "items": filtered[:limit],
        "empty_explanation": (
            None
            if rows
            else "No opportunities have been evaluated yet. This is an empty research history, not a fabricated pipeline."
        ),
        "auto_submit": False,
        "charge": False,
        "live_email": False,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def research_fingerprint(organization_id: str, company: str, title: str, source_url: str = "") -> str:
    raw = f"{organization_id}|{company}|{title}|{source_url}".lower()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]
