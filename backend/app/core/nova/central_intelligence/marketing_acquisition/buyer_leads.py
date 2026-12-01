"""Bridge verified research matches into Growth engine prospects (buyer leads).

Missing qualification evidence stays unverified — never default to the 8.5 threshold.
Synthetic records are never converted into genuine prospects.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.contract_execution.scoring import QUALIFICATION_THRESHOLD
from app.core.nova.growth_agent.models import GaEngineProspect
from app.core.nova.work_revenue.providers import opportunity_fingerprint

# Hostname suffixes / exact hosts for official procurement provenance.
_OFFICIAL_HOST_SUFFIXES = (
    ".gov",
    ".gov.uk",
    ".mil",
    ".europa.eu",
)
_OFFICIAL_HOSTS = {
    "sam.gov",
    "www.sam.gov",
    "osp.admin.mn.gov",
    "ted.europa.eu",
    "find-tender.service.gov.uk",
    "www.find-tender.service.gov.uk",
}
_TRUSTED_SOURCE_PROVENANCE = {
    "mn_osp": {"hosts": {"osp.admin.mn.gov"}, "requires_https": True},
    "sam_gov": {"hosts": {"sam.gov", "www.sam.gov"}, "requires_https": True},
    "ted": {"hosts": {"ted.europa.eu"}, "requires_https": True},
    "uk_find_a_tender": {
        "hosts": {"find-tender.service.gov.uk", "www.find-tender.service.gov.uk"},
        "requires_https": True,
    },
    "official_procurement": {"hosts": set(), "requires_https": True},
}
_FEE_HINT = re.compile(
    r"\b(application fee|submission fee|bid bond required|pay to apply|processing fee)\b",
    re.I,
)
_NO_FEE_HINT = re.compile(
    r"\b(no application fee|application fee:?\s*(none|\$0|0)|free to (apply|submit)|no fee to (apply|submit))\b",
    re.I,
)
_EMPLOYMENT_HINT = re.compile(
    r"\b(full[- ]time|w-?2|employee|staff position|permanent hire|benefits package)\b",
    re.I,
)


def _parse_contract_score(row: dict[str, Any]) -> float | None:
    """Return finite 0–10 contract score only. No threshold fallback; no silent rescaling."""
    raw = row.get("qualification_score")
    if raw is None or raw == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    # Reject out-of-range scores — do not map 0–100 onto 0–10 automatically.
    if value < 0 or value > 10:
        return None
    return value


def _parsed_hostname(url: str) -> str | None:
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return None
    if parsed.scheme not in {"http", "https"}:
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    return host or None


def _host_is_official(host: str) -> bool:
    if host in _OFFICIAL_HOSTS:
        return True
    return any(host.endswith(suffix) for suffix in _OFFICIAL_HOST_SUFFIXES)


def _has_official_source(row: dict[str, Any]) -> tuple[bool, str]:
    url = str(row.get("official_url") or row.get("source_url") or "").strip()
    host = _parsed_hostname(url)
    if not host:
        return False, "official_url_unparseable"
    source = str(row.get("source") or row.get("provider") or "").lower().strip()
    provenance = _TRUSTED_SOURCE_PROVENANCE.get(source)
    if provenance is not None:
        allowed = provenance.get("hosts") or set()
        if allowed and host not in allowed and not any(host.endswith("." + h) for h in allowed):
            # Trusted provider label must match hostname provenance.
            if not _host_is_official(host):
                return False, "source_host_provenance_mismatch"
        if provenance.get("requires_https") and not url.lower().startswith("https://"):
            return False, "official_source_requires_https"
        if _host_is_official(host) or (allowed and (host in allowed or any(host.endswith("." + h) for h in allowed))):
            return True, "trusted_source_provenance"
        if source == "official_procurement" and _host_is_official(host):
            return True, "official_procurement_host"
        return False, "source_provenance_incomplete"
    if not _host_is_official(host):
        return False, "hostname_not_official"
    if not url.lower().startswith("https://"):
        return False, "official_source_requires_https"
    return True, "official_hostname"


def _deadline_ok(row: dict[str, Any]) -> tuple[bool, str]:
    deadline = (
        row.get("application_deadline")
        or row.get("response_deadline")
        or row.get("deadline")
        or row.get("closing_date")
    )
    if deadline is None or deadline == "":
        return False, "deadline_missing"
    text = str(deadline).strip()
    if text.lower() in {"none", "null", "n/a", "unknown"}:
        return False, "deadline_unusable"
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False, "deadline_unparseable"
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    if parsed < datetime.now(timezone.utc):
        return False, "deadline_expired"
    return True, "deadline_parseable_future"


def _no_fee_evidence(row: dict[str, Any]) -> tuple[bool, str, bool]:
    """Require explicit verified no-fee evidence. Unknown ⇒ unverified."""
    if row.get("has_application_fee") is True:
        return False, "has_application_fee_true", False
    fee_val = row.get("application_fee")
    if fee_val not in (None, "", False, 0, 0.0):
        try:
            if float(fee_val) > 0:
                return False, "application_fee_positive", False
        except (TypeError, ValueError):
            return False, "application_fee_unverified", True

    blob = " ".join(
        str(row.get(k) or "")
        for k in (
            "qualification_or_rejection_reason",
            "summary",
            "rationale",
            "service_requirements",
            "opportunity_title",
            "fee_status",
            "application_fee_status",
        )
    )
    if _FEE_HINT.search(blob):
        return False, "fee_language_detected", False

    # Affirmative no-fee evidence required.
    if row.get("no_application_fee") is True:
        return True, "no_application_fee_flag", False
    if row.get("has_application_fee") is False:
        return True, "has_application_fee_false", False
    if fee_val in (0, 0.0, False) and row.get("application_fee_verified") is True:
        return True, "zero_fee_verified", False
    if str(row.get("fee_status") or "").lower() in {"none", "no_fee", "waived", "not_required"}:
        return True, "fee_status_none", False
    if _NO_FEE_HINT.search(blob):
        return True, "no_fee_language", False
    if fee_val in (0, 0.0) and row.get("application_fee_verified") is not True:
        return False, "zero_fee_unverified", True
    return False, "no_fee_evidence_missing", True


def _buyer_requirements_present(row: dict[str, Any]) -> bool:
    for key in ("service_requirements", "buyer_requirements", "mandatory_requirements", "requirements"):
        value = row.get(key)
        if isinstance(value, list) and value:
            return True
        if isinstance(value, str) and value.strip():
            return True
    return False


def _mandatory_eligibility_ok(row: dict[str, Any]) -> tuple[bool, str]:
    """Require affirmative eligibility evidence — absence of disqualification is insufficient."""
    if row.get("is_synthetic") is True:
        return False, "synthetic_record"
    if row.get("verified_eligible_contract") is not True:
        return False, "verified_eligible_contract_not_affirmative"
    if str(row.get("filter_status") or "").lower() != "qualified":
        return False, "filter_status_not_qualified"
    buyer = str(row.get("buyer_kind") or "").lower()
    if buyer != "contract":
        return False, "buyer_kind_not_contract"
    # Optional explicit mandatory flag when present must be true.
    if "mandatory_eligibility_met" in row and row.get("mandatory_eligibility_met") is not True:
        return False, "mandatory_eligibility_met_not_true"
    if "eligibility_verified" in row and row.get("eligibility_verified") is not True:
        return False, "eligibility_verified_not_true"
    text = " ".join(
        str(row.get(k) or "")
        for k in ("opportunity_title", "service_requirements", "qualification_or_rejection_reason", "summary")
    )
    if _EMPLOYMENT_HINT.search(text):
        return False, "employment_signal"
    reason = str(row.get("qualification_or_rejection_reason") or "").lower()
    if "ordinary_employment" in reason or "application_fee" in reason:
        return False, "disqualifying_reason"
    return True, "affirmative_eligible"


def evaluate_buyer_lead_qualification(row: dict[str, Any]) -> dict[str, Any]:
    """Return structured qualification decision. Missing evidence ⇒ unverified/not qualified."""
    score = _parse_contract_score(row)
    official_ok, official_code = _has_official_source(row)
    deadline_ok, deadline_code = _deadline_ok(row)
    no_fee_ok, no_fee_code, fee_unverified = _no_fee_evidence(row)
    elig_ok, elig_code = _mandatory_eligibility_ok(row)
    requirements_ok = _buyer_requirements_present(row)

    checks: dict[str, Any] = {
        "qualification_score": score,
        "score_evidence": "present" if score is not None else "missing_invalid_or_out_of_range",
        "official_source": {"ok": official_ok, "code": official_code},
        "deadline": {"ok": deadline_ok, "code": deadline_code},
        "no_application_fee": {"ok": no_fee_ok, "code": no_fee_code, "unverified": fee_unverified},
        "buyer_requirements": requirements_ok,
        "mandatory_eligibility": {"ok": elig_ok, "code": elig_code},
        "not_synthetic": row.get("is_synthetic") is not True,
        "meets_threshold": False,
    }

    blockers: list[str] = []
    unverified_reasons: list[str] = []
    if score is None:
        blockers.append("missing_invalid_or_out_of_range_qualification_score")
        unverified_reasons.append("qualification_score")
    elif score < float(QUALIFICATION_THRESHOLD):
        blockers.append(f"below_threshold_{QUALIFICATION_THRESHOLD}")
    else:
        checks["meets_threshold"] = True
    if not official_ok:
        blockers.append(f"official_source:{official_code}")
    if not deadline_ok:
        blockers.append(f"deadline:{deadline_code}")
    if not no_fee_ok:
        blockers.append(f"fee:{no_fee_code}")
        if fee_unverified:
            unverified_reasons.append("application_fee")
    if not requirements_ok:
        blockers.append("buyer_requirements_missing")
    if not elig_ok:
        blockers.append(f"eligibility:{elig_code}")
    if not checks["not_synthetic"]:
        blockers.append("synthetic_forbidden")

    qualified = not blockers
    return {
        "qualified": qualified,
        "unverified": bool(unverified_reasons),
        "unverified_reasons": unverified_reasons,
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
    synthetic_isolated = 0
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
            rejected.append(
                {
                    "fingerprint": fingerprint,
                    "company": company,
                    "blockers": decision["blockers"],
                    "unverified_reasons": decision.get("unverified_reasons"),
                }
            )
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
        summary = str(row.get("rationale") or row.get("summary") or row.get("qualification_or_rejection_reason") or "")[:500]
        source_name = str(row.get("source") or row.get("provider") or "research_history")[:120]

        # Preserve synthetic isolation — never convert synthetic → genuine.
        if existing is not None and existing.is_synthetic is True:
            synthetic_isolated += 1
            skipped += 1
            rejected.append(
                {
                    "fingerprint": fingerprint,
                    "company": company,
                    "blockers": ["existing_synthetic_isolated"],
                }
            )
            continue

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
            changed = False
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
            # Guard: never flip synthetic flag on update path.
            if existing.is_synthetic:
                synthetic_isolated += 1
                skipped += 1
                continue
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
        "synthetic_records_isolated": synthetic_isolated,
        "rejected_sample": rejected[:15],
        "growth_engine_prospects_genuine": genuine,
        "growth_engine_prospects_synthetic": synthetic,
        "minimum_contract_qualification_threshold": QUALIFICATION_THRESHOLD,
        "score_fallback_forbidden": True,
        "synthetic_conversion_forbidden": True,
        "leads": leads[:20],
        "lane_labels": {
            "research_matches": "Work & Revenue / opportunity research history (not Growth prospects until bridged)",
            "growth_engine_prospects": "GaEngineProspect rows",
            "buyer_leads": "Non-synthetic qualified GaEngineProspect rows after full evidence validation",
        },
    }
