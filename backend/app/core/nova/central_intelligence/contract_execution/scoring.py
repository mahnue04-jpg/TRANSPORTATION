"""Transparent Work & Revenue capability scoring (10 points max).

Deliverable capability: 4
Professional readiness evidence: 2
Procurement eligibility: 2
Capacity and scheduling: 2

A high score never overrides an unmet mandatory requirement.
"""

from __future__ import annotations

from typing import Any


SCORE_WEIGHTS = {
    "deliverable_capability": 4,
    "professional_readiness_evidence": 2,
    "procurement_eligibility": 2,
    "capacity_and_scheduling": 2,
}

QUALIFICATION_THRESHOLD = 8.5


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def score_contract_capability(
    *,
    deliverable_points: float,
    readiness_points: float,
    eligibility_points: float,
    capacity_points: float,
    unmet_mandatory: list[str] | None = None,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    unmet = [str(item) for item in (unmet_mandatory or []) if str(item).strip()]
    components = {
        "deliverable_capability": {
            "max": SCORE_WEIGHTS["deliverable_capability"],
            "earned": _clamp(float(deliverable_points), 0, SCORE_WEIGHTS["deliverable_capability"]),
        },
        "professional_readiness_evidence": {
            "max": SCORE_WEIGHTS["professional_readiness_evidence"],
            "earned": _clamp(float(readiness_points), 0, SCORE_WEIGHTS["professional_readiness_evidence"]),
        },
        "procurement_eligibility": {
            "max": SCORE_WEIGHTS["procurement_eligibility"],
            "earned": _clamp(float(eligibility_points), 0, SCORE_WEIGHTS["procurement_eligibility"]),
        },
        "capacity_and_scheduling": {
            "max": SCORE_WEIGHTS["capacity_and_scheduling"],
            "earned": _clamp(float(capacity_points), 0, SCORE_WEIGHTS["capacity_and_scheduling"]),
        },
    }
    raw_total = sum(item["earned"] for item in components.values())
    qualified = raw_total >= QUALIFICATION_THRESHOLD and not unmet
    return {
        "scale": "10_point_transparent",
        "threshold": QUALIFICATION_THRESHOLD,
        "components": components,
        "raw_total": round(raw_total, 2),
        "effective_total": 0.0 if unmet else round(raw_total, 2),
        "unmet_mandatory_requirements": unmet,
        "mandatory_override_applied": bool(unmet),
        "qualified": qualified,
        "qualification_rule": (
            "Qualification requires verified component evidence and zero unmet mandatory requirements. "
            "A high score never overrides an unmet mandatory requirement."
        ),
        "evidence": evidence or {},
        "invented_experience": False,
        "fabricated_references": False,
    }


def gap_plan_from_score(
    score: dict[str, Any],
    *,
    technical_gaps: list[str] | None = None,
    legal_eligibility_gaps: list[str] | None = None,
    experience_reference_gaps: list[str] | None = None,
    capacity_gaps: list[str] | None = None,
    partner_requirements: list[str] | None = None,
    preparation_effort: str | None = None,
    tender_deadline_feasibility: str | None = None,
) -> dict[str, Any]:
    total = float(score.get("effective_total") or 0)
    below = total < QUALIFICATION_THRESHOLD or bool(score.get("unmet_mandatory_requirements"))
    return {
        "below_threshold": below,
        "current_score": total,
        "target_score": QUALIFICATION_THRESHOLD,
        "technical_capability_gaps": list(technical_gaps or []),
        "legal_and_eligibility_gaps": list(legal_eligibility_gaps or []),
        "experience_and_reference_gaps": list(experience_reference_gaps or []),
        "capacity_limitations": list(capacity_gaps or []),
        "required_professional_partners": list(partner_requirements or []),
        "preparation_effort": preparation_effort or "unavailable",
        "tender_deadline_feasibility": tender_deadline_feasibility or "unavailable",
        "reassessment_allowed_after_verified_capability_development": True,
        "actions": [
            *(f"Close technical gap: {g}" for g in (technical_gaps or [])),
            *(f"Resolve eligibility: {g}" for g in (legal_eligibility_gaps or [])),
            *(f"Obtain readiness evidence: {g}" for g in (experience_reference_gaps or [])),
            *(f"Address capacity: {g}" for g in (capacity_gaps or [])),
            *(f"Engage partner: {g}" for g in (partner_requirements or [])),
        ],
    }
