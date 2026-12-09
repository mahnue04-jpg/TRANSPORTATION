"""Bounded Nova Work autopilot cycle.

A cycle performs live discovery, qualification, persistence, and application
preparation for strong fits. It never submits applications, contacts clients,
accepts contracts, or performs financial actions.
"""
from __future__ import annotations

from typing import Any
import re

from sqlalchemy.orm import Session

from app.auth import UserContext
from app.core.nova.v3.live_qualification import (
    OUTCOME_NEEDS_OWNER_REVIEW,
    OUTCOME_NOT_QUALIFIED,
    OUTCOME_QUALIFIED,
    partition_by_qualification,
    qualify_and_rank_live_jobs,
)
from app.core.nova.v3.multi_source_discovery import (
    classify_live_search,
    merge_search_funnels,
    opportunity_dedupe_key,
    search_multi_source_jobs,
)
from app.core.nova.v3.work_revenue_bridge import persist_ranked_jobs
from app.core.nova.work_revenue.capability_first_discovery import generate_capability_first_queries

MAX_QUERIES = 5
MAX_RESULTS_PER_QUERY = 10
MAX_SAVED = 10
MAX_PREPARED = 5


def _mandatory_rejection(job: dict[str, Any]) -> str | None:
    """Explain hard blockers without treating scores as eligibility evidence."""
    qual = job.get("live_qualification") or {}
    title = str(job.get("title") or "").lower()
    if re.search(r"\b(?:veterinarians?|veterinary surgeon|physician|surgeon|registered nurse|licensed practical nurse|dentist|pharmacist)\b", title):
        return "regulated_role_title"
    if qual.get("qualification_status") not in {OUTCOME_QUALIFIED, OUTCOME_NEEDS_OWNER_REVIEW}:
        return "not_qualified"
    if qual.get("blockers") or qual.get("discovery_band") == "REJECT":
        return "qualification_blockers"
    if qual.get("capability_classification") not in {"CAN_PERFORM", "NEEDS_OWNER_REVIEW"}:
        return "capability_not_established"
    if qual.get("required_license_or_credential") or str(qual.get("required_physical_presence") or "").upper() != "NO":
        return "credential_or_physical_requirement"
    if qual.get("fee_required") != "no" or qual.get("eligibility_decision") != "clear":
        return "fee_or_eligibility_unverified"
    # Missing or negative source evidence is never overridden by a score.
    for field in ("real_opportunity", "active_opportunity", "buyer_verified", "source_actionable"):
        if qual.get(field) is not True:
            return field
    # A known individual-only work type cannot be a business-vendor lead.
    if qual.get("work_type") == "employee":
        return "employee_only"
    if qual.get("qualification_status") == OUTCOME_QUALIFIED:
        if qual.get("auto_prepare_allowed") is not True or qual.get("revenue_ready") is not True:
            return "revenue_readiness_unverified"
    return None


def _mandatory_screen(job: dict[str, Any]) -> bool:
    return _mandatory_rejection(job) is None


def _dedupe_key(job: dict[str, Any]) -> str:
    return opportunity_dedupe_key(job)


def _fallback_query(query: str) -> str:
    """Broaden an over-specific provider query without changing work family intent."""
    text = " ".join(str(query or "").split())
    lowered = text.lower()
    phrases = (
        "independent contractor",
        "freelance project",
        "vendor allowed",
        "no cpa",
        "contractor",
        "freelance",
        "project",
        "remote",
    )
    for phrase in phrases:
        lowered = lowered.replace(phrase, " ")
    fallback = " ".join(lowered.split()).strip()
    return fallback or text


def _default_queries(limit: int, *, offset: int = 0) -> list[str]:
    rows = generate_capability_first_queries()
    # Spread the default run across different capability families instead of
    # spending the entire budget on one family.
    selected: list[str] = []
    seen_families: set[str] = set()
    for row in rows:
        family = str(row.get("search_family") or "")
        if family in seen_families:
            continue
        query = str(row.get("query") or "").strip()
        if not query:
            continue
        selected.append(query)
        seen_families.add(family)
    if not selected:
        return []
    start = offset % len(selected)
    return (selected[start:] + selected[:start])[:limit]


def run_autopilot_cycle(
    db: Session,
    *,
    organization_id: str,
    user: UserContext,
    queries: list[str] | None = None,
    query_limit: int = 3,
    per_query_limit: int = 5,
    save_limit: int = 8,
    prepare_limit: int = 3,
    min_relevance_score: int = 60,
    query_offset: int = 0,
) -> dict[str, Any]:
    """Run one bounded owner-safe work-search cycle.

    Strong fits may have application workspaces prepared and moved to owner
    review. External execution remains impossible here.
    """
    q_limit = max(1, min(int(query_limit or 3), MAX_QUERIES))
    result_limit = max(1, min(int(per_query_limit or 5), MAX_RESULTS_PER_QUERY))
    save_cap = max(1, min(int(save_limit or 8), MAX_SAVED))
    prep_cap = max(0, min(int(prepare_limit if prepare_limit is not None else 3), MAX_PREPARED))
    threshold = max(0, min(int(min_relevance_score or 0), 100))

    supplied = [str(item).strip() for item in (queries or []) if str(item).strip()]
    selected_queries = supplied[:q_limit] if supplied else _default_queries(q_limit, offset=query_offset)

    combined: list[dict[str, Any]] = []
    providers_queried: set[str] = set()
    provider_counts: dict[str, int] = {}
    provider_errors: list[dict[str, Any]] = []
    per_query: list[dict[str, Any]] = []
    funnel_parts: list[dict[str, Any]] = []

    def _merge_provider_counts(result: dict[str, Any]) -> None:
        providers_queried.update(str(item) for item in (result.get("providers_queried") or []))
        provider_errors.extend(list(result.get("provider_errors") or []))
        for provider_id, count in (result.get("provider_result_counts") or {}).items():
            key = str(provider_id or "").strip()
            if not key:
                continue
            provider_counts[key] = provider_counts.get(key, 0) + int(count or 0)

    for query in selected_queries:
        multi = search_multi_source_jobs(query, limit=result_limit)
        funnel_parts.append(multi)
        _merge_provider_counts(multi)
        used_query = query
        fallback_query = None
        if not (multi.get("jobs") or []):
            fallback_query = _fallback_query(query)
            if fallback_query and fallback_query.lower() != query.lower():
                retry = search_multi_source_jobs(fallback_query, limit=result_limit)
                funnel_parts.append(retry)
                _merge_provider_counts(retry)
                if retry.get("jobs"):
                    multi = retry
                    used_query = fallback_query
        ranked = qualify_and_rank_live_jobs(used_query, multi.get("jobs") or [])
        per_query.append(
            {
                "query": query,
                "used_query": used_query,
                "fallback_query": fallback_query,
                "ranked_count": len(ranked),
                "provider_result_counts": multi.get("provider_result_counts") or {},
            }
        )
        combined.extend(ranked)

    # Highest-scoring representation wins when the same opportunity appears
    # through repeated search queries.
    combined.sort(key=lambda row: int(row.get("relevance_score") or 0), reverse=True)
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    rejected: dict[str, int] = {}
    for job in combined:
        reason = _mandatory_rejection(job)
        if reason:
            rejected[reason] = rejected.get(reason, 0) + 1
            continue
        key = _dedupe_key(job)
        if key in seen:
            rejected["duplicate"] = rejected.get("duplicate", 0) + 1
            continue
        seen.add(key)
        if int(job.get("relevance_score") or 0) < threshold:
            rejected["below_relevance_threshold"] = rejected.get("below_relevance_threshold", 0) + 1
            continue
        if len(unique) >= save_cap:
            rejected["save_cap"] = rejected.get("save_cap", 0) + 1
            continue
        unique.append(job)

    persistent = persist_ranked_jobs(
        db,
        unique,
        organization_id=organization_id,
        user=user,
        prepare_applications=True,
        prepare_limit=prep_cap,
    )
    buckets = partition_by_qualification(unique)

    ready_for_owner_review = [
        row for row in persistent if row.get("ready_for_owner_review")
    ]
    blocked_packages = [
        row for row in persistent if row.get("package_review_status") == "BLOCKED"
    ]
    held_for_owner_review = [
        row for row in persistent if row.get("package_review_status") == "HELD_FOR_OWNER_REVIEW"
    ]
    application_workspaces = [
        row for row in persistent if row.get("work_application_id")
    ]

    return {
        "mode": "bounded_autopilot_cycle",
        "queries": selected_queries,
        "query_count": len(selected_queries),
        "per_query": per_query,
        "providers_queried": sorted(providers_queried),
        "provider_errors": provider_errors,
        "funnel": merge_search_funnels(funnel_parts),
        "ranked_count": len(combined),
        "selected_count": len(unique),
        "rejection_counts": rejected,
        "provider_result_counts": provider_counts,
        "qualification_counts": {
            OUTCOME_QUALIFIED: len(buckets[OUTCOME_QUALIFIED]),
            OUTCOME_NEEDS_OWNER_REVIEW: len(buckets[OUTCOME_NEEDS_OWNER_REVIEW]),
            OUTCOME_NOT_QUALIFIED: len(buckets[OUTCOME_NOT_QUALIFIED]),
        },
        # Keep lifecycle counts semantically distinct. An application workspace
        # can exist without the package having passed preparation/review checks.
        "application_workspace_count": len(application_workspaces),
        "prepared_application_count": len(ready_for_owner_review),
        "ready_for_owner_review_count": len(ready_for_owner_review),
        "held_for_owner_review_count": len(held_for_owner_review),
        "blocked_package_count": len(blocked_packages),
        "ready_for_owner_review": ready_for_owner_review,
        "held_for_owner_review": held_for_owner_review,
        "blocked_packages": blocked_packages,
        "persistent_results": persistent,
        **classify_live_search({
            "providers_queried": sorted(providers_queried),
            # Keep a provider that finished any query, including a zero-row
            # search. One later timeout must not drop that source.
            "provider_result_counts": provider_counts,
            "provider_errors": provider_errors,
            "jobs": unique,
        }),
        "external_action_taken": False,
        "external_submission": False,
        "agency_contact": False,
        "contract_acceptance": False,
        "financial_execution": False,
        "approval_required_before_submission": True,
        "continuous_worker": False,
    }
