"""Bridge verified research matches into Growth engine prospects (buyer leads).

Missing qualification evidence stays unverified — never default to the 8.5 threshold.
Synthetic and unsupported records are never promoted to genuine qualified leads.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.contract_execution.scoring import QUALIFICATION_THRESHOLD
from app.core.nova.growth_agent.models import GaEngineProspect
from app.core.nova.work_revenue.providers import opportunity_fingerprint

_OFFICIAL_HOST_HINTS = (
    ".gov",
    ".gov.uk",
    ".mil",
    "sam.gov",
    "osp.admin.mn.gov",
    "ted.europa.eu",
    "find-tender.service.gov.uk",
)
_FEE_HINT = re.compile(
    r"\b(application fee|submission fee|bid bond required|pay to apply|processing fee)\b",
    re.I,
)
_EMPLOYMENT_HINT = re.compile(
    r"\b(full[- ]time|w-?2|employee|staff position|permanent hire|benefits package)\b",
    re.I,
)


def _parse_contract_score(row: dict[str, Any]) -> float | None:
    """Return 0–10 contract score only when evidence exists. No threshold fallback."""
    raw = row.get("qualification_score")
    if raw is None or raw == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value != value:  # NaN
        return None
    if value > 10:
        value = value / 10.0
    if value < 0:
        return None
    return value


def _has_official_source(row: dict[str, Any]) -> bool:
    url = str(row.get("official_url") or row.get("source_url") or "").strip().lower()
    if not url.startswith("http://") and not url.startswith("https://"):
        return False
    if any(hint in url for hint in _OFFICIAL_HOST_HINTS):
        return True
    source = str(row.get("source") or row.get("provider") or "").lower()
    return source in {"mn_osp", "sam_gov", "ted", "uk_find_a_tender", "official_procurement"}


def _deadline_ok(row: dict[str, Any]) -> tuple[bool, str]:
    deadline = (
        row.get("application_deadline")
        or row.get("response_deadline")
        or row.get("deadline")
        or row.get("closing_date")
    )
    available = row.get("deadline_available")
    if deadline:
        text = str(deadline).strip()
        if text.lower() in {"none", "null", "n/a", "unknown"}:
            return False, "deadline_unusable"
        # Reject clearly past deadlines when ISO-like.
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            if parsed < datetime.now(timezone.utc):
                return False, "deadline_expired"
        except ValueError:
            pass
        return True, "deadline_present"
    if available is False:
        # Explicitly recorded as unavailable — still acceptable for bridge if other gates pass,
        # but not treated as verified closing evidence.
        return False, "deadline_unavailable"
    return False, "deadline_missing"


def _fee_blocked(row: dict[str, Any]) -> bool:
    if row.get("application_fee") not in (None, "", 0, 0.0, False):
        return True
    if row.get("has_application_fee") is True:
        return True
    blob = " ".join(
        str(row.get(k) or "")
        for k in (
            "qualification_or_rejection_reason",
            "summary",
            "rationale",
            "service_requirements",
            "opportunity_title",
        )
    )
    return bool(_FEE_HINT.search(blob))


def _buyer_requirements_present(row: dict[str, Any]) -> bool:
    for key in ("service_requirements", "buyer_requirements", "mandatory_requirements", "requirements"):
        value = row.get(key)
        if isinstance(value, list) and value:
            return True
        if isinstance(value, str) and value.strip():
            return True
    # Procurement notices often carry requirements in rationale / summary when structured field absent.
    rationale = str(row.get("rationale") or row.get("summary") or "").strip()
    return len(rationale) >= 40


def _mandatory_eligibility_ok(row: dict[str, Any]) -> tuple[bool, str]:
    if row.get("is_synthetic") is True:
        return False, "synthetic_record"
    if str(row.get("filter_status") or "").lower() not in {"", "qualified"}:
        # verified_eligible_items should already be qualified; reject other statuses.
        if str(row.get("filter_status") or "").lower() != "qualified":
            return False, "not_filter_qualified"
    buyer = str(row.get("buyer_kind") or "").lower()
    if buyer == "employment":
        return False, "employment_buyer"
    text = " ".join(
        str(row.get(k) or "")
        for k in ("opportunity_title", "service_requirements", "qualification_or_rejection_reason", "summary")
    )
    if _EMPLOYMENT_HINT.search(text) and buyer != "contract":
        return False, "employment_signal"
    reason = str(row.get("qualification_or_rejection_reason") or "").lower()
    if "ordinary_employment" in reason or "application_fee" in reason:
        return False, "disqualifying_reason"
    if row.get("verified_eligible_contract") is False:
        return False, "not_verified_eligible"
    return True, "eligible"


def evaluate_buyer_lead_qualification(row: dict[str, Any]) -> dict[str, Any]:
    """Return structured qualification decision. Missing score ⇒ unverified (not defaulted)."""
    score = _parse_contract_score(row)
    checks: dict[str, Any] = {
        "qualification_score": score,
        "score_evidence": "present" if score is not None else "missing_or_invalid",
        "official_source": _has_official_source(row),
        "deadline": None,
        "no_application_fee": not _fee_blocked(row),
        "buyer_requirements": _buyer_requirements_present(row),
        "mandatory_eligibility": None,
        "not_synthetic": row.get("is_synthetic") is not True,
        "meets_threshold": False,
    }
    deadline_ok, deadline_code = _deadline_ok(row)
    checks["deadline"] = {"ok": deadline_ok, "code": deadline_code}
    elig_ok, elig_code = _mandatory_eligibility_ok(row)
    checks["mandatory_eligibility"] = {"ok": elig_ok, "code": elig_code}

    blockers: list[str] = []
    if score is None:
        blockers.append("missing_qualification_score")
    elif score < float(QUALIFICATION_THRESHOLD):
        blockers.append(f"below_threshold_{QUALIFICATION_THRESHOLD}")
    else:
        checks["meets_threshold"] = True
    if not checks["official_source"]:
        blockers.append("official_source_unverified")
    if not deadline_ok:
        blockers.append(f"deadline:{deadline_code}")
    if not checks["no_application_fee"]:
        blockers.append("application_fee_or_pay_to_apply")
    if not checks["buyer_requirements"]:
        blockers.append("buyer_requirements_missing")
    if not elig_ok:
        blockers.append(f"eligibility:{elig_code}")
    if not checks["not_synthetic"]:
        blockers.append("synthetic_forbidden")

    qualified = not blockers
    return {
        "qualified": qualified,
        "unverified": score is None,
        "contract_score": score,
        "growth_score": None if score is None else max(0, min(100, int(round(score * 10)))),
        "checks": checks,
        "blockers": blockers,
        "minimum_contract_qualification_threshold": QUALIFICATION_THRESHOLD,
    }


def persist_buyer_leads_from_research(
    db: Session,
    organization_id: str,
    opportunity_research: dict[str, Any] | None,
    *,
    limit: int = 40,
) -> dict[str, Any]:
    research = opportunity_research or {}
    eligible = list(research.get("verified_eligible_items") or [])[: max(1, min(limit, 100))]
    filters = research.get("filters") or {}
    created = 0
    updated = 0
    skipped = 0
    unverified = 0
    rejected: list[dict[str, Any]] = []
    leads: list[dict[str, Any]] = []

    for row in eligible:
        decision = evaluate_buyer_lead_qualification(row)
        company = str(row.get("company_or_organization") or row.get("company_name") or "Unknown").strip()[:200]
        title = str(row.get("opportunity_title") or row.get("title") or "Opportunity").strip()[:200]
        source_url = str(row.get("official_url") or row.get("source_url") or "").strip()[:500]
        fingerprint = str(row.get("fingerprint") or row.get("shared_opportunity_id") or "").strip()
        if not fingerprint:
            fingerprint = opportunity_fingerprint(
                organization_id=organization_id,
                company_name=company,
                opportunity_title=title,
                source_url=source_url or None,
            )

        if decision.get("unverified"):
            unverified += 1
            skipped += 1
            rejected.append({"fingerprint": fingerprint, "company": company, "blockers": decision["blockers"]})
            continue
        if not decision.get("qualified"):
            skipped += 1
            rejected.append({"fingerprint": fingerprint, "company": company, "blockers": decision["blockers"]})
            continue

        score = int(decision["growth_score"] or 0)
        existing = (
            db.query(GaEngineProspect)
            .filter_by(organization_id=organization_id, fingerprint=fingerprint)
            .one_or_none()
        )
        # Never upgrade a synthetic row into a genuine lead without full qualification
        # (already passed) — clear synthetic only when checks succeed.
        summary = str(row.get("rationale") or row.get("summary") or row.get("qualification_or_rejection_reason") or "")[:500]
        source_name = str(row.get("source") or row.get("provider") or "research_history")[:120]
        if existing is None:
            prospect = GaEngineProspect(
                id=str(uuid4()),
                organization_id=organization_id,
                fingerprint=fingerprint,
                company_name=company or "Unknown",
                title=title or "Opportunity",
                source_url=source_url,
                source_name=source_name,
                location=str(row.get("location") or "")[:120],
                country=str(row.get("country") or "")[:8],
                summary=summary,
                email=str(row.get("email") or "")[:254],
                score=score,
                fit_reason="verified_research_buyer_lead",
                priority="high" if score >= 90 else "medium",
                status="qualified",
                inbound=False,
                work_result="research_bridge",
                is_synthetic=False,
            )
            db.add(prospect)
            created += 1
            leads.append(
                {
                    "fingerprint": fingerprint,
                    "company": company,
                    "title": title,
                    "status": "qualified",
                    "is_synthetic": False,
                    "action": "created",
                    "contract_score": decision["contract_score"],
                }
            )
        else:
            if existing.is_synthetic and not decision["qualified"]:
                skipped += 1
                continue
            changed = False
            if existing.is_synthetic:
                existing.is_synthetic = False
                changed = True
            if existing.status in {"discovered", "disqualified", "capped"}:
                existing.status = "qualified"
                changed = True
            if score > int(existing.score or 0):
                existing.score = score
                changed = True
            if summary and not existing.summary:
                existing.summary = summary
                changed = True
            if source_url and (not existing.source_url or existing.source_url.startswith("research://")):
                existing.source_url = source_url
                changed = True
            if changed:
                existing.updated_at = datetime.now(timezone.utc)
                updated += 1
                leads.append(
                    {
                        "fingerprint": fingerprint,
                        "company": existing.company_name,
                        "title": existing.title,
                        "status": existing.status,
                        "is_synthetic": existing.is_synthetic,
                        "action": "updated",
                        "contract_score": decision["contract_score"],
                    }
                )
            else:
                skipped += 1

    if created or updated:
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise

    genuine = (
        db.query(GaEngineProspect)
        .filter_by(organization_id=organization_id, is_synthetic=False)
        .count()
    )
    synthetic = (
        db.query(GaEngineProspect)
        .filter_by(organization_id=organization_id, is_synthetic=True)
        .count()
    )
    return {
        "research_matches": len(eligible),
        "research_qualified_filter": filters.get("qualified"),
        "buyer_leads_created": created,
        "buyer_leads_updated": updated,
        "skipped": skipped,
        "unverified_missing_score": unverified,
        "rejected_sample": rejected[:15],
        "growth_engine_prospects_genuine": genuine,
        "growth_engine_prospects_synthetic": synthetic,
        "minimum_contract_qualification_threshold": QUALIFICATION_THRESHOLD,
        "score_fallback_forbidden": True,
        "leads": leads[:20],
        "lane_labels": {
            "research_matches": "Work & Revenue / opportunity research history (not Growth prospects until bridged)",
            "growth_engine_prospects": "GaEngineProspect rows",
            "buyer_leads": "Non-synthetic qualified GaEngineProspect rows after full evidence validation",
        },
    }
