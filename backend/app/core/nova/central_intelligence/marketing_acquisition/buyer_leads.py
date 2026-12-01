"""Bridge verified research matches into Growth engine prospects (buyer leads).

Research history rows are not Growth prospects until persisted here.
Keeps the 8.5/10 contract qualification threshold and marks real leads as non-synthetic.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.contract_execution.scoring import QUALIFICATION_THRESHOLD
from app.core.nova.growth_agent.models import GaEngineProspect
from app.core.nova.work_revenue.providers import opportunity_fingerprint


def _score_from_row(row: dict[str, Any]) -> int:
    raw = row.get("qualification_score")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = float(QUALIFICATION_THRESHOLD)
    # Map 0–10 contract scale onto Growth 0–100 integer score.
    if value <= 10:
        return max(0, min(100, int(round(value * 10))))
    return max(0, min(100, int(round(value))))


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
    leads: list[dict[str, Any]] = []

    for row in eligible:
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
        score = _score_from_row(row)
        # Preserve 8.5/10 minimum — skip below threshold.
        contract_score = score / 10.0
        if contract_score < float(QUALIFICATION_THRESHOLD):
            skipped += 1
            continue
        existing = (
            db.query(GaEngineProspect)
            .filter_by(organization_id=organization_id, fingerprint=fingerprint)
            .one_or_none()
        )
        summary = str(row.get("rationale") or row.get("summary") or row.get("qualification_or_rejection_reason") or "")[:500]
        source_name = str(row.get("source") or row.get("provider") or "research_history")[:120]
        if existing is None:
            prospect = GaEngineProspect(
                id=str(uuid4()),
                organization_id=organization_id,
                fingerprint=fingerprint,
                company_name=company or "Unknown",
                title=title or "Opportunity",
                source_url=source_url or f"research://{fingerprint}",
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
                }
            )
        else:
            changed = False
            if existing.is_synthetic:
                existing.is_synthetic = False
                changed = True
            if existing.status in {"discovered", "disqualified", "capped"} and score >= int(QUALIFICATION_THRESHOLD * 10):
                existing.status = "qualified"
                changed = True
            if score > int(existing.score or 0):
                existing.score = score
                changed = True
            if summary and not existing.summary:
                existing.summary = summary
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
        "growth_engine_prospects_genuine": genuine,
        "growth_engine_prospects_synthetic": synthetic,
        "minimum_contract_qualification_threshold": QUALIFICATION_THRESHOLD,
        "leads": leads[:20],
        "lane_labels": {
            "research_matches": "Work & Revenue / opportunity research history (not Growth prospects until bridged)",
            "growth_engine_prospects": "GaEngineProspect rows",
            "buyer_leads": "Non-synthetic qualified GaEngineProspect rows from verified research",
        },
    }
