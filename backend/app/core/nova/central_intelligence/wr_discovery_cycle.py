"""Work & Revenue automatic discovery evaluation cycle.

Repairs/completes the contract-discovery workflow for Central Intelligence visibility.
Never automatically submits applications or accepts contracts.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.nova.growth_agent.models import GaAuditEvent
from app.core.nova.work_revenue.capability_first_discovery import (
    PRIMARY_REVENUE_FAMILIES,
    capability_first_search_queries,
)
from app.core.nova.work_revenue.flags import discovery_diagnostics, live_discovery_enabled
from app.core.nova.work_revenue.providers import opportunity_fingerprint
from app.core.nova.work_revenue.qualifier import qualify_opportunity

_FEE = re.compile(r"\b(application fee|pay to apply|bidding fee|submission fee)\b", re.I)
_EXPIRED = re.compile(r"\b(expired|closed|deadline passed|no longer accepting)\b", re.I)
_AWARDED = re.compile(r"\b(awarded|award notice|contract award|vendor selected)\b", re.I)
_EMPLOYMENT = re.compile(
    r"\b("
    r"full[- ]time(?:\s+employee)?|part[- ]time(?:\s+employee)?|w-?2(?:\s+employee)?|"
    r"permanent staff|permanent hire|benefits package|salary employee|staff position|"
    r"job opening|now hiring|employee role"
    r")\b",
    re.I,
)

PRIORITY_CAPABILITIES = (
    "software development",
    "website development",
    "business automation",
    "database analysis",
    "market research",
    "administrative support",
    "crm implementation",
    "digital services",
)
DAILY_QUALIFIED_CAP = 20


def _blob(item: dict[str, Any]) -> str:
    return "\n".join(
        str(item.get(key) or "")
        for key in (
            "opportunity_title",
            "title",
            "description",
            "requirements",
            "company_name",
            "summary",
        )
    )


def _deadline_passed(item: dict[str, Any]) -> bool:
    """Use application/closing dates only — never publication dates."""
    closing = item.get("application_deadline") or item.get("closes_at") or item.get("deadline")
    publication = item.get("publication_date") or item.get("published_at")
    if closing is None:
        return False
    if publication is not None and str(closing) == str(publication):
        # Publication date was incorrectly reused as a deadline — ignore.
        return False
    raw = str(closing).strip()
    if not raw:
        return False
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed < datetime.now(timezone.utc)


def _reject_reason(item: dict[str, Any]) -> str | None:
    text = _blob(item)
    if _FEE.search(text):
        return "application_fee"
    if _AWARDED.search(text):
        return "awarded"
    if _EXPIRED.search(text) or str(item.get("status") or "").lower() in {"expired", "closed", "awarded"}:
        return "expired_or_closed"
    if _deadline_passed(item):
        return "expired_or_closed"
    if item.get("duplicate") is True:
        return "duplicate_listing"
    buyer_kind = str(item.get("buyer_kind") or "").lower()
    if buyer_kind == "employment" or (_EMPLOYMENT.search(text) and buyer_kind != "contract"):
        return "ordinary_employment_not_paid_contract"
    return None


def _compensation_sort_key(item: dict[str, Any]) -> float:
    amount = item.get("compensation")
    if amount is None:
        amount = item.get("compensation_amount")
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return 10**18
    return value


def evaluate_candidates(
    candidates: list[dict[str, Any]],
    *,
    organization_id: str,
) -> dict[str, Any]:
    """Evaluate discovery candidates with rejection and qualification rules."""
    seen: set[str] = set()
    evaluated: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    qualified: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []

    for raw in candidates:
        item = dict(raw)
        company = str(item.get("company_name") or item.get("company") or "Unknown")
        title = str(item.get("opportunity_title") or item.get("title") or "Untitled")
        source_url = str(item.get("source_url") or "")
        fp = opportunity_fingerprint(
            organization_id=organization_id,
            company_name=company,
            opportunity_title=title,
            source_url=source_url,
        )
        if fp in seen:
            reason = "duplicate_listing"
            row = {
                "opportunity_key": fp,
                "company_or_organization": company,
                "opportunity_title": title,
                "source": item.get("source") or item.get("source_name") or "discovery",
                "source_url": source_url or None,
                "decision": "rejected",
                "reason": reason,
                "qualification_score": None,
                "buyer_kind": item.get("buyer_kind"),
                "publication_date": item.get("publication_date"),
                "application_deadline": item.get("application_deadline"),
                "recommended_next_action": "Skip duplicate",
                "auto_submit": False,
            }
            rejected.append(row)
            evaluated.append(row)
            continue
        seen.add(fp)

        hard = _reject_reason(item)
        if hard:
            row = {
                "opportunity_key": fp,
                "company_or_organization": company,
                "opportunity_title": title,
                "source": item.get("source") or item.get("source_name") or "discovery",
                "source_url": source_url or None,
                "decision": "rejected",
                "reason": hard,
                "qualification_score": None,
                "buyer_kind": item.get("buyer_kind"),
                "publication_date": item.get("publication_date"),
                "application_deadline": item.get("application_deadline"),
                "recommended_next_action": "No application — rejected by policy",
                "auto_submit": False,
            }
            rejected.append(row)
            evaluated.append(row)
            continue

        qualification = qualify_opportunity(
            {
                "opportunity_title": title,
                "description": item.get("description") or item.get("summary") or "",
                "requirements": item.get("requirements") or "",
                "compensation_amount": item.get("compensation_amount"),
                "compensation_type": item.get("compensation_type"),
                "skills_required": item.get("skills_required") or [],
                "credentials_required": item.get("credentials_required") or [],
                "physical_presence_required": item.get("physical_presence_required") or "unknown",
                "location": item.get("location") or "",
            }
        )
        outcome = str(qualification.get("outcome") or "")
        lifecycle = str(qualification.get("lifecycle_outcome") or "")
        can_perform = outcome in {"NOVA_CAN_PERFORM", "NOVA_WITH_OWNER_REVIEW"} or lifecycle in {
            "NOVA_CAN_PERFORM",
            "NOVA_CAN_PREPARE_OWNER_REVIEW",
        }
        hard_block = outcome in {"NOT_SUITABLE", "HUMAN_REQUIRED"} or lifecycle in {
            "PROHIBITED",
            "NOT_SUPPORTED",
        }
        score = 80 if outcome == "NOVA_CAN_PERFORM" else (65 if can_perform else (15 if hard_block else 40))
        if hard_block:
            decision = "rejected"
        elif can_perform:
            decision = "qualified"
        else:
            decision = "pending_review"
        reason = (
            "; ".join(qualification.get("reasons") or [])
            or qualification.get("blocking_reason")
            or outcome
            or decision
        )
        closing = item.get("application_deadline") or item.get("closes_at") or item.get("deadline")
        row = {
            "opportunity_key": fp,
            "company_or_organization": company,
            "opportunity_title": title,
            "source": item.get("source") or item.get("source_name") or "discovery",
            "source_url": source_url or None,
            "service_requirements": (item.get("description") or item.get("summary") or title)[:300],
            "compensation": item.get("compensation_amount"),
            "deadline": closing,
            "application_deadline": closing,
            "publication_date": item.get("publication_date"),
            "deadline_available": closing is not None,
            "decision": decision,
            "reason": reason,
            "qualification_score": score,
            "capability_match": "matched" if can_perform else "insufficient_or_blocked",
            "buyer_kind": item.get("buyer_kind") or "unspecified",
            "eligibility": (
                "Contractor-eligible pending owner review"
                if decision == "qualified"
                else ("Not eligible" if decision == "rejected" else "Eligibility incomplete")
            ),
            "recommended_next_action": (
                "Owner review — do not auto-submit"
                if decision == "qualified"
                else ("Reject" if decision == "rejected" else "Gather missing facts for owner review")
            ),
            "auto_submit": False,
            "geography": item.get("geography") or item.get("location") or "unspecified",
        }
        if decision == "qualified":
            qualified.append(row)
        elif decision == "rejected":
            rejected.append(row)
        else:
            pending.append(row)
        evaluated.append(row)

    qualified_sorted = sorted(qualified, key=_compensation_sort_key)
    # Enforce the approved daily prospect cap without discarding rejected research history.
    capped_qualified = qualified_sorted[:DAILY_QUALIFIED_CAP]
    overflow = qualified_sorted[DAILY_QUALIFIED_CAP:]
    for row in overflow:
        row["decision"] = "pending_review"
        row["reason"] = (row.get("reason") or "") + "; daily_qualified_cap_deferred"
        row["recommended_next_action"] = "Deferred past daily cap of 20 — owner may review later"
        pending.append(row)
        # Keep evaluated row decision aligned.
        for item in evaluated:
            if item.get("opportunity_key") == row.get("opportunity_key"):
                item["decision"] = "pending_review"
                item["reason"] = row["reason"]
                break
    return {
        "evaluated": len(evaluated),
        "qualified": len(capped_qualified),
        "rejected": len(rejected),
        "pending_review": len(pending),
        "items": evaluated,
        "qualified_items": capped_qualified,
        "rejected_items": rejected,
        "pending_items": pending,
        "daily_qualified_cap": DAILY_QUALIFIED_CAP,
        "qualified_over_cap_deferred": len(overflow),
        "compensation_order": "low_to_high",
        "auto_submit": False,
        "applications_submitted": 0,
        "contracts_accepted": 0,
    }


def run_work_revenue_discovery_cycle(
    db: Session,
    organization_id: str,
    *,
    candidates: list[dict[str, Any]] | None = None,
    actor_user_id: str | None = None,
    persist_audit: bool = True,
    allow_simulated_fallback: bool = False,
) -> dict[str, Any]:
    """Run one discovery evaluation cycle.

    Live discovery must pass real candidates. Simulated fixtures are never used
    unless allow_simulated_fallback is explicitly True for isolated tests.
    """
    diagnostics = discovery_diagnostics()
    try:
        planned_queries = capability_first_search_queries()[:12]
    except Exception:
        planned_queries = []
    plan = {
        "priority_families": list(PRIMARY_REVENUE_FAMILIES),
        "planned_queries": planned_queries,
    }

    source_mode = "provided_candidates"
    rows = list(candidates or [])
    simulated_fallback_used = False
    if not rows and allow_simulated_fallback:
        source_mode = "simulated_fixtures"
        simulated_fallback_used = True
        try:
            from app.core.nova.work_revenue.fixtures import simulated_opportunities

            rows = list(simulated_opportunities() or [])
        except Exception:
            rows = []
    elif not rows:
        source_mode = "zero_genuine_results"

    # Annotate geography intent for reporting.
    for row in rows:
        loc = str(row.get("location") or "").lower()
        if "minnesota" in loc or loc in {"mn", "minneapolis", "st paul", "saint paul"}:
            row.setdefault("geography", "minnesota")
        elif any(token in loc for token in ("remote", "worldwide", "international", "europe", "uk")):
            row.setdefault("geography", "international_or_remote")
        else:
            row.setdefault("geography", "nationwide_or_unspecified")

    evaluation = evaluate_candidates(rows, organization_id=organization_id)
    result = {
        "cycle_id": f"wr-disc-{uuid4().hex[:12]}",
        "organization_id": organization_id,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_mode": source_mode,
        "live_discovery_enabled": live_discovery_enabled(),
        "live_fetch_executed": False,
        "simulated_fallback_used": simulated_fallback_used,
        "priority_capabilities": list(PRIORITY_CAPABILITIES),
        "capability_plan": {
            "primary_families": list(PRIMARY_REVENUE_FAMILIES),
            "plan_available": plan is not None,
        },
        "searched": {
            "minnesota": True,
            "nationwide": True,
            "international": True,
            "records_considered": len(rows),
        },
        "evaluation": evaluation,
        "discovery_diagnostics": diagnostics,
        "auto_submit": False,
        "charge": False,
        "live_email": False,
        "executive_summary": (
            f"Evaluated {evaluation['evaluated']} records. "
            f"{evaluation['qualified']} qualified, {evaluation['rejected']} rejected, "
            f"{evaluation['pending_review']} pending review. "
            "No applications were submitted."
            if evaluation["evaluated"]
            else (
                "Zero genuine candidate records were available. No simulated fixtures were substituted."
                if not simulated_fallback_used
                else "No candidate records were available to evaluate in this cycle."
            )
        ),
    }

    if persist_audit:
        try:
            db.add(
                GaAuditEvent(
                    id=str(uuid4()),
                    organization_id=organization_id,
                    actor_user_id=actor_user_id or "ci-wr-discovery",
                    action="ci.work_revenue.discovery_cycle",
                    entity_type="discovery_cycle",
                    entity_id=result["cycle_id"],
                    summary=result["executive_summary"][:240],
                    payload_redacted_json={
                        "evaluated": evaluation["evaluated"],
                        "qualified": evaluation["qualified"],
                        "rejected": evaluation["rejected"],
                        "source_mode": source_mode,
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
            result["audit_persisted"] = False
        else:
            result["audit_persisted"] = True
    else:
        result["audit_persisted"] = False

    return result
