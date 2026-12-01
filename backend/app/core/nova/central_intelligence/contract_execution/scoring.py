"""Transparent Work & Revenue capability scoring (10 points max).

Deliverable capability: 4
Professional readiness evidence: 2
Procurement eligibility: 2
Capacity and scheduling: 2

Live tender blockers are tracked separately and never silently ignored.
A high score never overrides an unmet mandatory *capability/package* requirement.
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
PREFERRED_TARGET = 9.5


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def score_contract_capability(
    *,
    deliverable_points: float,
    readiness_points: float,
    eligibility_points: float,
    capacity_points: float,
    unmet_mandatory: list[str] | None = None,
    live_submission_blockers: list[str] | None = None,
    evidence: dict[str, Any] | None = None,
    category_evidence: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    unmet = [str(item) for item in (unmet_mandatory or []) if str(item).strip()]
    live_blockers = [str(item) for item in (live_submission_blockers or []) if str(item).strip()]
    components = {
        "deliverable_capability": {
            "max": SCORE_WEIGHTS["deliverable_capability"],
            "earned": _clamp(float(deliverable_points), 0, SCORE_WEIGHTS["deliverable_capability"]),
            "evidence": list((category_evidence or {}).get("deliverable_capability") or []),
        },
        "professional_readiness_evidence": {
            "max": SCORE_WEIGHTS["professional_readiness_evidence"],
            "earned": _clamp(float(readiness_points), 0, SCORE_WEIGHTS["professional_readiness_evidence"]),
            "evidence": list((category_evidence or {}).get("professional_readiness_evidence") or []),
        },
        "procurement_eligibility": {
            "max": SCORE_WEIGHTS["procurement_eligibility"],
            "earned": _clamp(float(eligibility_points), 0, SCORE_WEIGHTS["procurement_eligibility"]),
            "evidence": list((category_evidence or {}).get("procurement_eligibility") or []),
        },
        "capacity_and_scheduling": {
            "max": SCORE_WEIGHTS["capacity_and_scheduling"],
            "earned": _clamp(float(capacity_points), 0, SCORE_WEIGHTS["capacity_and_scheduling"]),
            "evidence": list((category_evidence or {}).get("capacity_and_scheduling") or []),
        },
    }
    raw_total = sum(item["earned"] for item in components.values())
    package_qualified = raw_total >= QUALIFICATION_THRESHOLD and not unmet
    return {
        "scale": "10_point_transparent",
        "threshold": QUALIFICATION_THRESHOLD,
        "preferred_target": PREFERRED_TARGET,
        "components": components,
        "raw_total": round(raw_total, 2),
        "effective_total": 0.0 if unmet else round(raw_total, 2),
        "unmet_mandatory_requirements": unmet,
        "mandatory_override_applied": bool(unmet),
        "qualified": package_qualified,
        "live_submission_blockers": live_blockers,
        "live_tender_ready": bool(package_qualified and not live_blockers),
        "qualification_rule": (
            "Package qualification requires verified component evidence and zero unmet mandatory "
            "package requirements. Live tender readiness additionally requires clearing live "
            "submission blockers. Scores are never inflated and mandatory package gaps are never overridden."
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
    legitimate_routes: dict[str, str] | None = None,
) -> dict[str, Any]:
    total = float(score.get("effective_total") or 0)
    below = total < QUALIFICATION_THRESHOLD or bool(score.get("unmet_mandatory_requirements"))
    return {
        "below_threshold": below,
        "current_score": total,
        "target_score": QUALIFICATION_THRESHOLD,
        "preferred_target": PREFERRED_TARGET,
        "technical_capability_gaps": list(technical_gaps or []),
        "legal_and_eligibility_gaps": list(legal_eligibility_gaps or []),
        "experience_and_reference_gaps": list(experience_reference_gaps or []),
        "capacity_limitations": list(capacity_gaps or []),
        "required_professional_partners": list(partner_requirements or []),
        "preparation_effort": preparation_effort or "unavailable",
        "tender_deadline_feasibility": tender_deadline_feasibility or "unavailable",
        "legitimate_routes_to_non_software_requirements": dict(legitimate_routes or {}),
        "live_submission_blockers": list(score.get("live_submission_blockers") or []),
        "reassessment_allowed_after_verified_capability_development": True,
        "actions": [
            *(f"Close technical gap: {g}" for g in (technical_gaps or [])),
            *(f"Resolve eligibility: {g}" for g in (legal_eligibility_gaps or [])),
            *(f"Obtain readiness evidence: {g}" for g in (experience_reference_gaps or [])),
            *(f"Address capacity: {g}" for g in (capacity_gaps or [])),
            *(f"Engage partner: {g}" for g in (partner_requirements or [])),
        ],
    }


def score_from_evidence_checklist(
    *,
    deliverable_checks: dict[str, bool],
    readiness_checks: dict[str, bool],
    eligibility_checks: dict[str, bool],
    capacity_checks: dict[str, bool],
    unmet_mandatory: list[str] | None = None,
    live_submission_blockers: list[str] | None = None,
) -> dict[str, Any]:
    """Convert boolean evidence checklists into transparent category points."""

    def _ratio(checks: dict[str, bool], maximum: float) -> tuple[float, list[str]]:
        if not checks:
            return 0.0, []
        passed = [k for k, ok in checks.items() if ok]
        earned = round(maximum * (len(passed) / len(checks)), 2)
        return earned, passed

    d_pts, d_ev = _ratio(deliverable_checks, 4)
    r_pts, r_ev = _ratio(readiness_checks, 2)
    e_pts, e_ev = _ratio(eligibility_checks, 2)
    c_pts, c_ev = _ratio(capacity_checks, 2)
    return score_contract_capability(
        deliverable_points=d_pts,
        readiness_points=r_pts,
        eligibility_points=e_pts,
        capacity_points=c_pts,
        unmet_mandatory=unmet_mandatory,
        live_submission_blockers=live_submission_blockers,
        category_evidence={
            "deliverable_capability": d_ev,
            "professional_readiness_evidence": r_ev,
            "procurement_eligibility": e_ev,
            "capacity_and_scheduling": c_ev,
        },
        evidence={
            "deliverable_checks": deliverable_checks,
            "readiness_checks": readiness_checks,
            "eligibility_checks": eligibility_checks,
            "capacity_checks": capacity_checks,
        },
    )
