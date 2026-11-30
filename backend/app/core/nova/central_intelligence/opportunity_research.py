"""Unified opportunity research history across Growth and Work & Revenue.

Authoritative totals are computed on the full unique opportunity set before pagination.
Duplicate keys keep the strongest qualification decision (qualified wins over rejected).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.growth_agent.engine_central_intelligence import shared_opportunity_id
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineProspect

DAILY_QUALIFIED_CAP = 20
_STATUS_RANK = {
    "qualified": 0,
    "pending_review": 1,
    "rejected": 2,
    "expired": 3,
}
_DEFAULT_PAGE_SIZE = 20
_MAX_PAGE_SIZE = 100
_AUDIT_FETCH = 5000


def _zone() -> ZoneInfo:
    try:
        return ZoneInfo("America/Chicago")
    except Exception:
        return ZoneInfo("UTC")


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _chicago(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(_zone()).strftime("%Y-%m-%d %I:%M %p %Z")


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
    if any(token in s for token in ("reject", "disqual", "declined", "unsuitable", "ordinary_employment")):
        return "rejected"
    if any(token in s for token in ("qualif", "ready", "approved", "shortlist")):
        return "qualified"
    if any(token in s for token in ("expir", "closed", "awarded", "archiv")):
        return "expired"
    return "pending_review"


def _prefer(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Keep the authoritative qualification decision; never let a weaker duplicate replace it."""
    er = _STATUS_RANK.get(str(existing.get("filter_status") or ""), 9)
    ir = _STATUS_RANK.get(str(incoming.get("filter_status") or ""), 9)
    if ir < er:
        return incoming
    if ir > er:
        return existing
    # Same rank — keep newer evaluation.
    return incoming if str(incoming.get("evaluated_at") or "") >= str(existing.get("evaluated_at") or "") else existing


_EMPLOYMENT_HINT = (
    "full-time",
    "full time",
    "part-time",
    "w-2",
    "w2",
    "now hiring",
    "job opening",
    "staff position",
    "permanent hire",
    "benefits package",
    "registered nurse",
    "delivery driver",
)


def _looks_like_employment(row: dict[str, Any]) -> bool:
    buyer = str(row.get("buyer_kind") or "").lower()
    if buyer == "employment":
        return True
    if buyer == "contract":
        return False
    text = " ".join(
        str(row.get(k) or "")
        for k in ("opportunity_title", "service_requirements", "qualification_or_rejection_reason")
    ).lower()
    return any(token in text for token in _EMPLOYMENT_HINT)


def _is_verified_eligible(row: dict[str, Any]) -> bool:
    if row.get("filter_status") != "qualified":
        return False
    if row.get("is_synthetic"):
        return False
    if _looks_like_employment(row):
        return False
    reason = str(row.get("qualification_or_rejection_reason") or "").lower()
    if "ordinary_employment" in reason or "application_fee" in reason:
        return False
    source = str(row.get("source") or "").lower()
    # Prefer official procurement / genuine business contract sources.
    if source in {"remotive", "remoteok", "jobicy"} and str(row.get("buyer_kind") or "").lower() != "contract":
        return False
    return True


def _sort_rows(rows: list[dict[str, Any]], sort: str) -> list[dict[str, Any]]:
    sort = (sort or "qualified_first").lower()
    if sort == "score":
        return sorted(
            rows,
            key=lambda r: (
                _STATUS_RANK.get(str(r.get("filter_status") or ""), 9),
                -(float(r.get("qualification_score") or 0) if r.get("qualification_score") is not None else -1),
                str(r.get("company_or_organization") or ""),
            ),
        )
    if sort == "newest":
        return sorted(rows, key=lambda r: str(r.get("evaluated_at") or ""), reverse=True)
    if sort == "compensation":
        def comp_key(r: dict[str, Any]) -> float:
            try:
                return float(r.get("compensation"))
            except (TypeError, ValueError):
                return 10**18
        return sorted(
            rows,
            key=lambda r: (
                _STATUS_RANK.get(str(r.get("filter_status") or ""), 9),
                comp_key(r),
            ),
        )
    # Default: qualified first, then pending, rejected, expired; then score desc.
    return sorted(
        rows,
        key=lambda r: (
            _STATUS_RANK.get(str(r.get("filter_status") or ""), 9),
            -(float(r.get("qualification_score") or 0) if r.get("qualification_score") is not None else 0),
            str(r.get("company_or_organization") or ""),
        ),
    )


def _row_from_audit(audit: GaAuditEvent) -> dict[str, Any] | None:
    payload = dict(audit.payload_redacted_json or {})
    key = str(payload.get("opportunity_key") or audit.entity_id or "")
    if not key:
        return None
    decision = str(payload.get("filter_status") or payload.get("decision") or "pending_review")
    bucket = _filter_bucket(decision)
    return {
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
        "pipeline_stage": "owner_review" if bucket == "qualified" else (
            "research_rejected" if bucket in {"rejected", "expired"} else "research_pending"
        ),
        "record_kind": payload.get("record_kind") or "actual",
        "is_synthetic": bool(payload.get("is_synthetic")),
        "evaluated_at": _iso(audit.created_at),
        "evaluated_at_chicago": _chicago(audit.created_at),
        "verified_eligible_contract": False,
    }


def opportunity_research_history(
    db: Session,
    organization_id: str,
    *,
    status_filter: str | None = None,
    search: str | None = None,
    sort: str = "qualified_first",
    page: int = 1,
    page_size: int = _DEFAULT_PAGE_SIZE,
    limit: int | None = None,
) -> dict[str, Any]:
    """Record and display evaluated opportunities from persisted evidence."""
    by_key: dict[str, dict[str, Any]] = {}
    raw_audit_rows = 0

    # Durable evaluated opportunities from independent WR discovery cycles.
    if _has(db, "nova_ga_audit_events"):
        audits = (
            db.query(GaAuditEvent)
            .filter(
                GaAuditEvent.organization_id == organization_id,
                GaAuditEvent.action == "ci.work_revenue.evaluated_opportunity",
            )
            .order_by(GaAuditEvent.created_at.desc())
            .limit(_AUDIT_FETCH)
            .all()
        )
        raw_audit_rows = len(audits)
        for audit in audits:
            row = _row_from_audit(audit)
            if row is None:
                continue
            key = row["opportunity_key"]
            if key in by_key:
                by_key[key] = _prefer(by_key[key], row)
            else:
                by_key[key] = row

    fetch_limit = max(limit or 500, 200)
    if _has(db, "nova_ga_engine_prospects"):
        for prospect in (
            db.query(GaEngineProspect)
            .filter_by(organization_id=organization_id)
            .order_by(GaEngineProspect.created_at.desc())
            .limit(fetch_limit)
            .all()
        ):
            key = prospect.fingerprint or _dedupe_key(
                organization_id=organization_id,
                company=prospect.company_name,
                title=prospect.title,
                source_url=prospect.source_url or "",
            )
            bucket = _filter_bucket(prospect.status)
            incoming = {
                "opportunity_key": key,
                "source_system": "growth_engine",
                "company_or_organization": prospect.company_name,
                "opportunity_title": prospect.title,
                "source": prospect.source_name or "Growth discovery",
                "source_url": prospect.source_url,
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
                "buyer_kind": "unspecified",
                "pipeline_stage": "qualification" if bucket == "qualified" else "discovery",
                "record_kind": "simulated" if prospect.is_synthetic else "actual",
                "is_synthetic": bool(prospect.is_synthetic),
                "evaluated_at": _iso(prospect.created_at),
                "evaluated_at_chicago": _chicago(prospect.created_at),
                "verified_eligible_contract": False,
            }
            if key in by_key:
                by_key[key] = _prefer(by_key[key], incoming)
            else:
                by_key[key] = incoming

    if _has(db, "nova_work_opportunities"):
        try:
            from app.core.nova.work_revenue.models import NovaWorkOpportunity

            for opp in (
                db.query(NovaWorkOpportunity)
                .filter_by(organization_id=organization_id)
                .order_by(NovaWorkOpportunity.discovered_at.desc())
                .limit(fetch_limit)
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
                status = str(getattr(opp, "status", "") or "")
                bucket = _filter_bucket(status)
                amount = getattr(opp, "compensation_amount", None)
                deadline = getattr(opp, "deadline_at", None) or getattr(opp, "closes_at", None)
                incoming = {
                    "opportunity_key": key,
                    "source_system": "work_revenue",
                    "company_or_organization": company,
                    "opportunity_title": title,
                    "source": getattr(opp, "source", None) or getattr(opp, "source_type", None) or "Work & Revenue",
                    "source_url": source_url or None,
                    "source_url_available": bool(source_url),
                    "service_requirements": (
                        getattr(opp, "description", None) or getattr(opp, "requirements", None) or title
                    )[:400],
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
                    "buyer_kind": getattr(opp, "buyer_kind", None) or "unspecified",
                    "pipeline_stage": "owner_review" if bucket == "qualified" else "discovery",
                    "record_kind": "simulated" if getattr(opp, "is_synthetic", False) else "actual",
                    "is_synthetic": bool(getattr(opp, "is_synthetic", False)),
                    "evaluated_at": _iso(getattr(opp, "discovered_at", None) or getattr(opp, "created_at", None)),
                    "evaluated_at_chicago": _chicago(
                        getattr(opp, "discovered_at", None) or getattr(opp, "created_at", None)
                    ),
                    "verified_eligible_contract": False,
                }
                if key in by_key:
                    by_key[key] = _prefer(by_key[key], incoming)
                else:
                    by_key[key] = incoming
        except Exception:
            pass

    rows = list(by_key.values())
    for row in rows:
        # Reconcile ordinary employment that previously slipped into "qualified".
        if row.get("filter_status") == "qualified" and _looks_like_employment(row):
            row["filter_status"] = "rejected"
            row["buyer_kind"] = row.get("buyer_kind") or "employment"
            row["qualification_or_rejection_reason"] = (
                str(row.get("qualification_or_rejection_reason") or "")
                + "; ordinary_employment_not_paid_contract"
            ).strip("; ")
            row["recommended_next_action"] = "Reject — ordinary employment, not a paid contract"
            row["pipeline_stage"] = "research_rejected"
        row["verified_eligible_contract"] = _is_verified_eligible(row)

    filters = {
        "qualified": 0,
        "rejected": 0,
        "pending_review": 0,
        "expired": 0,
    }
    for row in rows:
        filters[row["filter_status"]] = filters.get(row["filter_status"], 0) + 1

    verified_eligible = [row for row in rows if row.get("verified_eligible_contract")]
    verified_eligible = _sort_rows(verified_eligible, "score")[:DAILY_QUALIFIED_CAP]

    # Last-cycle raw evaluation evidence (may exceed unique history if duplicates collapsed).
    last_cycle_raw: dict[str, Any] = {
        "evaluated": None,
        "qualified": None,
        "rejected": None,
        "pending_review": None,
        "available": False,
    }
    try:
        from app.core.nova.central_intelligence.background_ops import load_last_discovery_cycle

        cycle = load_last_discovery_cycle(db, organization_id)
        evaluation = cycle.get("evaluation") or {}
        last_cycle_raw = {
            "available": bool(cycle.get("available")),
            "cycle_id": cycle.get("cycle_id"),
            "window_key": cycle.get("window_key"),
            "evaluated": evaluation.get("evaluated"),
            "qualified": evaluation.get("qualified"),
            "rejected": evaluation.get("rejected"),
            "pending_review": evaluation.get("pending_review"),
            "sources_contacted": (cycle.get("searched") or {}).get("sources_contacted") or [],
            "live_fetch_executed": cycle.get("live_fetch_executed"),
            "simulated_fallback_used": cycle.get("simulated_fallback_used"),
        }
    except Exception:
        pass

    filtered = rows
    if status_filter and status_filter in filters:
        filtered = [row for row in rows if row["filter_status"] == status_filter]
    query = (search or "").strip().lower()
    if query:
        filtered = [
            row
            for row in filtered
            if query in " ".join(
                str(row.get(k) or "")
                for k in (
                    "company_or_organization",
                    "opportunity_title",
                    "source",
                    "service_requirements",
                    "qualification_or_rejection_reason",
                    "eligibility",
                )
            ).lower()
        ]

    sorted_rows = _sort_rows(filtered, sort)
    page = max(1, int(page or 1))
    if limit is not None and page_size == _DEFAULT_PAGE_SIZE:
        # Backward-compatible callers that only pass limit.
        page_size = max(1, min(int(limit), _MAX_PAGE_SIZE))
    else:
        page_size = max(1, min(int(page_size or _DEFAULT_PAGE_SIZE), _MAX_PAGE_SIZE))
    total_matching = len(sorted_rows)
    start = (page - 1) * page_size
    page_items = sorted_rows[start : start + page_size]

    return {
        "available": True,
        "authoritative_totals": {
            "raw_evaluations_last_cycle": last_cycle_raw.get("evaluated"),
            "raw_qualified_last_cycle": last_cycle_raw.get("qualified"),
            "raw_rejected_last_cycle": last_cycle_raw.get("rejected"),
            "unique_opportunities": len(rows),
            "unique_qualified": filters["qualified"],
            "unique_rejected": filters["rejected"],
            "unique_pending_review": filters["pending_review"],
            "unique_expired": filters["expired"],
            "verified_eligible_contracts": len(verified_eligible),
            "actual_customers": 0,
            "daily_qualified_cap": DAILY_QUALIFIED_CAP,
            "note": (
                "Raw cycle counts include every listing evaluated in the latest discovery window. "
                "Unique totals collapse duplicate fingerprints and keep the strongest qualification decision. "
                "Verified eligible contracts are qualified non-employment opportunities within the daily cap. "
                "Actual customers remain zero until a paid relationship is recorded."
            ),
        },
        "last_cycle_raw": last_cycle_raw,
        "total_evaluated": len(rows),
        "total_matching": total_matching,
        "returned": len(page_items),
        "filters": filters,
        "active_filter": status_filter or "all",
        "search": search or "",
        "sort": sort or "qualified_first",
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total_pages": max(1, (total_matching + page_size - 1) // page_size) if total_matching else 1,
            "total_matching": total_matching,
        },
        "duplicate_prevention": "strongest_decision_wins_per_opportunity_key",
        "items": page_items,
        "verified_eligible_items": verified_eligible,
        "raw_audit_rows_loaded": raw_audit_rows,
        "empty_explanation": (
            None
            if rows
            else "No opportunities have been evaluated yet. This is an empty research history, not a fabricated pipeline."
        ),
        "auto_submit": False,
        "charge": False,
        "live_email": False,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "generated_at_chicago": datetime.now(_zone()).strftime("%Y-%m-%d %I:%M %p %Z"),
        "timezone": "America/Chicago",
    }


def commercial_review_pipeline(research: dict[str, Any]) -> dict[str, Any]:
    """Map research outcomes into pipeline review stages without implying customers or awards."""
    totals = research.get("authoritative_totals") or {}
    filters = research.get("filters") or {}
    funnel = [
        {
            "stage": "discovery",
            "label": "Discovered / evaluated",
            "count": int(totals.get("unique_opportunities") or research.get("total_evaluated") or 0),
        },
        {
            "stage": "qualification",
            "label": "Qualified candidates",
            "count": int(filters.get("qualified") or 0),
        },
        {
            "stage": "owner_review",
            "label": "Owner review (eligible contracts)",
            "count": int(totals.get("verified_eligible_contracts") or 0),
        },
        {
            "stage": "pending_review",
            "label": "Pending research review",
            "count": int(filters.get("pending_review") or 0),
        },
        {
            "stage": "research_rejected",
            "label": "Rejected listings",
            "count": int(filters.get("rejected") or 0),
        },
        {
            "stage": "expired",
            "label": "Expired / closed",
            "count": int(filters.get("expired") or 0),
        },
        {
            "stage": "customer_relationship",
            "label": "Actual customers",
            "count": int(totals.get("actual_customers") or 0),
        },
        {
            "stage": "proposal",
            "label": "Proposals",
            "count": 0,
            "note": "Proposal counts come from Growth proposal records when present",
        },
    ]
    return {
        "available": True,
        "implies_customer_acquisition": False,
        "implies_contract_award": False,
        "auto_submit": False,
        "funnel": funnel,
        "active_review_opportunities": int(totals.get("verified_eligible_contracts") or 0),
        "note": (
            "Pipeline review stages reflect research outcomes only. "
            "Qualified and eligible rows are for owner inspection — not customers or awarded contracts."
        ),
    }


def research_fingerprint(organization_id: str, company: str, title: str, source_url: str = "") -> str:
    raw = f"{organization_id}|{company}|{title}|{source_url}".lower()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]
