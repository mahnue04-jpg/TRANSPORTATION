"""Professional 0–10 opportunity ranking. Never fabricates budgets or win probabilities."""
from __future__ import annotations

from typing import Any

PRIORITY_THRESHOLD = 8.5

# Human-readable classification labels used by the qualifier.
CLASS_QUALIFIED = "Qualified"
CLASS_CONDITIONAL = "Conditionally qualified"
CLASS_SUBCONTRACT = "Subcontract opportunity"
CLASS_OWNER_ACTION = "Owner action required"
CLASS_INSUFFICIENT = "Insufficient evidence"
CLASS_DISQUALIFIED = "Disqualified"
CLASS_EXPIRED = "Expired"
CLASS_DUPLICATE = "Duplicate"
CLASS_SUSPICIOUS = "Suspicious or unverifiable"

_MANDATORY_PASS_CLASSES = frozenset({CLASS_QUALIFIED, CLASS_CONDITIONAL})


def _clamp(value: float, low: float = 0.0, high: float = 10.0) -> float:
    return max(low, min(high, value))


def _avg(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def compensation_basis(opportunity: dict[str, Any]) -> str:
    """Distinguish official listing pay from estimated or unknown pay."""
    official = opportunity.get("compensation_official")
    if official is True:
        return "official"
    if official is False:
        return "estimated" if opportunity.get("compensation_amount") is not None else "unknown"
    source = str(opportunity.get("compensation_source") or "").strip().lower()
    if source in {"official", "listing", "posted", "stated"}:
        return "official"
    if source in {"estimated", "estimate", "inferred"}:
        return "estimated"
    amount = opportunity.get("compensation_amount")
    ctype = str(opportunity.get("compensation_type") or "").strip().lower()
    if amount is not None and ctype and ctype not in {"unknown", "tbd", "n/a"}:
        # Stated amount on the opportunity record without an estimate flag.
        return "official"
    if amount is not None:
        return "estimated"
    text = " ".join(
        str(opportunity.get(key) or "")
        for key in ("compensation_text", "description", "requirements")
    ).lower()
    if any(token in text for token in ("approx", "around $", "estimated", "roughly")):
        return "estimated"
    return "unknown"


def _component_verified_demand(opportunity: dict[str, Any], qualification: dict[str, Any]) -> tuple[float, str]:
    buyer = bool(opportunity.get("company_name") or opportunity.get("buyer_name"))
    source = bool(str(opportunity.get("source_url") or "").strip().startswith("https://"))
    title = bool(str(opportunity.get("opportunity_title") or opportunity.get("title") or "").strip())
    description = bool(str(opportunity.get("description") or "").strip())
    score = 2.0
    notes: list[str] = []
    if buyer:
        score += 2.0
        notes.append("buyer/company identified")
    else:
        notes.append("buyer/company not identified")
    if source:
        score += 2.5
        notes.append("HTTPS source present")
    else:
        notes.append("no verified HTTPS source")
    if title and description:
        score += 2.5
        notes.append("title and duties present")
    elif title or description:
        score += 1.0
        notes.append("partial demand evidence")
    else:
        notes.append("demand evidence missing")
    if qualification.get("eligibility_decision") == "fail_closed":
        score = min(score, 3.0)
        notes.append("mandatory eligibility failed closed")
    return _clamp(score), "; ".join(notes)


def _component_capability_fit(qualification: dict[str, Any]) -> tuple[float, str]:
    matched = list(qualification.get("matched_capabilities") or [])
    capability_class = str(qualification.get("capability_classification") or "")
    if capability_class == "CAN_PERFORM" and matched:
        return 9.0, f"authorized digital capabilities matched ({len(matched)})"
    if matched:
        return 7.0, f"partial capability match ({len(matched)})"
    if capability_class == "NEEDS_OWNER_REVIEW":
        return 5.0, "capability needs owner review"
    if capability_class == "CANNOT_PERFORM":
        return 1.0, "duties outside Nova capability"
    return 3.0, "capability fit not evidenced"


def _component_mandatory_eligibility(qualification: dict[str, Any]) -> tuple[float, str]:
    classification = str(qualification.get("qualification_classification") or "")
    if classification in {CLASS_DISQUALIFIED, CLASS_EXPIRED, CLASS_DUPLICATE, CLASS_SUSPICIOUS}:
        return 0.0, f"mandatory gate failed: {classification}"
    if qualification.get("eligibility_decision") == "fail_closed":
        return 0.0, "owner eligibility failed closed"
    if qualification.get("fee_required") is True or qualification.get("upfront_fee_required") is True:
        return 0.0, "upfront fee / pay-to-apply is a mandatory money disqualification"
    if classification == CLASS_INSUFFICIENT:
        return 3.0, "mandatory eligibility cannot be confirmed from available evidence"
    if classification == CLASS_OWNER_ACTION:
        return 5.0, "owner action gates remain open"
    if classification == CLASS_SUBCONTRACT:
        return 4.5, "subcontract path; direct eligibility incomplete"
    if classification == CLASS_CONDITIONAL:
        return 7.0, "conditionally eligible pending stated conditions"
    if classification == CLASS_QUALIFIED:
        return 9.5, "mandatory qualifications passed"
    return 4.0, "mandatory eligibility not fully established"


def _component_compensation(opportunity: dict[str, Any], basis: str) -> tuple[float, str]:
    amount = opportunity.get("compensation_amount")
    if basis == "official" and amount is not None:
        return 9.0, "official compensation stated on the listing"
    if basis == "estimated" and amount is not None:
        return 6.0, "compensation is marked estimated; not treated as official"
    if basis == "official":
        return 7.0, "compensation type stated without a numeric amount"
    return 2.0, "compensation unknown; no fabricated budget used"


def _component_profit_potential(qualification: dict[str, Any]) -> tuple[float, str]:
    profit = dict(qualification.get("profit_protection") or {})
    decision = str(profit.get("decision") or "")
    margin = profit.get("estimated_margin_pct")
    if decision == "reject":
        return 1.0, "profit protection rejects this work as unprofitable or unsafe"
    if decision == "escalate":
        return 4.0, "profit protection escalates; margin or exposure is uncertain"
    if isinstance(margin, (int, float)) and profit.get("is_estimate"):
        if margin >= 40:
            return 8.5, "estimated margin is strong (estimate only)"
        if margin >= 20:
            return 7.0, "estimated margin is acceptable (estimate only)"
        if margin >= 0:
            return 5.0, "estimated margin is thin (estimate only)"
        return 2.0, "estimated margin is negative (estimate only)"
    return 4.0, "profit potential unknown; no fabricated margin used"


def _component_competition(opportunity: dict[str, Any]) -> tuple[float, str]:
    explicit = opportunity.get("competition_level")
    if isinstance(explicit, (int, float)):
        # Lower competition is better; callers may pass 0–10 difficulty.
        return _clamp(10.0 - float(explicit)), "competition_level provided by caller"
    text = " ".join(
        str(opportunity.get(key) or "")
        for key in ("description", "requirements", "competition_notes")
    ).lower()
    if "highly competitive" in text or "hundreds of applicants" in text:
        return 3.0, "listing signals high competition"
    if "invite only" in text or "invite-only" in text:
        return 6.0, "invite-only signal; competition unknown"
    return 5.0, "competition unknown; no fabricated applicant probability used"


def _component_delivery_complexity(qualification: dict[str, Any]) -> tuple[float, str]:
    human = list(qualification.get("human_tasks") or [])
    owner = list(qualification.get("owner_actions") or [])
    matched = list(qualification.get("matched_capabilities") or [])
    if qualification.get("driving_required") or qualification.get("regulated_professional_judgment_required"):
        return 1.0, "prohibited or regulated delivery complexity"
    if human and not matched:
        return 2.5, "human-only delivery complexity"
    if owner and matched:
        return 5.5, "digital delivery with owner gates"
    if matched and not owner and not human:
        return 9.0, "straightforward digital delivery"
    if matched:
        return 7.0, "digital delivery with limited complexity"
    return 4.0, "delivery complexity not evidenced"


def _component_time_requirements(opportunity: dict[str, Any]) -> tuple[float, str]:
    hours = opportunity.get("estimated_hours")
    deadline = opportunity.get("application_deadline") or opportunity.get("deadline")
    if isinstance(hours, (int, float)) and hours > 0:
        if hours <= 10:
            return 8.5, "short estimated delivery window"
        if hours <= 40:
            return 7.0, "moderate estimated delivery window"
        return 4.5, "long estimated delivery window"
    if deadline:
        return 6.0, "deadline present; delivery effort not quantified"
    return 5.0, "time requirements unknown"


def _component_execution_probability(qualification: dict[str, Any]) -> tuple[float, str]:
    """Execution readiness evidence only — never a fabricated win probability."""
    classification = str(qualification.get("qualification_classification") or "")
    if classification in {CLASS_DISQUALIFIED, CLASS_EXPIRED, CLASS_DUPLICATE, CLASS_SUSPICIOUS}:
        return 0.5, "execution blocked by classification"
    if classification == CLASS_INSUFFICIENT:
        return 2.0, "execution probability unknown because evidence is insufficient"
    if classification == CLASS_OWNER_ACTION:
        return 4.0, "execution depends on unfinished owner actions"
    if classification == CLASS_SUBCONTRACT:
        return 4.5, "execution depends on an approved subcontract path"
    if classification == CLASS_CONDITIONAL:
        return 6.5, "conditionally executable after stated conditions"
    if classification == CLASS_QUALIFIED and qualification.get("auto_prepare_allowed"):
        return 8.5, "qualified and prepare-allowed; not a win forecast"
    if classification == CLASS_QUALIFIED:
        return 7.5, "qualified; external execution still needs owner approval"
    return 3.0, "execution readiness not established"


def _component_evidence_quality(opportunity: dict[str, Any], qualification: dict[str, Any]) -> tuple[float, str]:
    missing = list(qualification.get("missing_information") or [])
    description = bool(str(opportunity.get("description") or "").strip())
    requirements = bool(
        str(opportunity.get("requirements") or "").strip()
        or (opportunity.get("skills_required") or [])
    )
    score = 2.0
    notes: list[str] = []
    if description:
        score += 3.0
        notes.append("duties text present")
    if requirements:
        score += 2.5
        notes.append("requirements/skills present")
    if opportunity.get("source_url"):
        score += 1.5
        notes.append("source URL stored")
    if missing:
        score -= min(4.0, 0.8 * len(missing))
        notes.append(f"missing fields: {', '.join(missing[:4])}")
    if not notes:
        notes.append("evidence quality low")
    return _clamp(score), "; ".join(notes)


def score_opportunity(opportunity: dict[str, Any], qualification: dict[str, Any] | None = None) -> dict[str, Any]:
    """Rank an opportunity 0–10 from verified evidence only.

    Scores at or above 8.5 are reserved for opportunities whose mandatory
    qualifications already passed. Compensation basis is labeled official,
    estimated, or unknown. No budgets or win probabilities are invented.
    """
    qual = dict(qualification or {})
    basis = compensation_basis(opportunity)
    components: dict[str, dict[str, Any]] = {}
    explanations: list[str] = []

    builders = (
        ("verified_demand", lambda: _component_verified_demand(opportunity, qual)),
        ("capability_fit", lambda: _component_capability_fit(qual)),
        ("mandatory_eligibility", lambda: _component_mandatory_eligibility(qual)),
        ("compensation", lambda: _component_compensation(opportunity, basis)),
        ("profit_potential", lambda: _component_profit_potential(qual)),
        ("competition", lambda: _component_competition(opportunity)),
        ("delivery_complexity", lambda: _component_delivery_complexity(qual)),
        ("time_requirements", lambda: _component_time_requirements(opportunity)),
        ("execution_probability", lambda: _component_execution_probability(qual)),
        ("evidence_quality", lambda: _component_evidence_quality(opportunity, qual)),
    )
    values: list[float] = []
    for name, builder in builders:
        value, note = builder()
        components[name] = {"score": round(value, 2), "explanation": note}
        values.append(value)
        explanations.append(f"{name}: {note}")

    raw = _avg(values)
    classification = str(qual.get("qualification_classification") or "")
    mandatory_passed = classification in _MANDATORY_PASS_CLASSES and qual.get("eligibility_decision") != "fail_closed"
    if not mandatory_passed:
        raw = min(raw, PRIORITY_THRESHOLD - 0.1)
        explanations.append(
            f"Priority band capped below {PRIORITY_THRESHOLD} because mandatory qualifications did not pass."
        )
    score = round(_clamp(raw), 2)
    if score >= PRIORITY_THRESHOLD and mandatory_passed:
        priority_band = "priority"
        explanations.append(f"Priority ≥{PRIORITY_THRESHOLD} only after mandatory qualifications passed.")
    elif score >= 6.0:
        priority_band = "review"
    elif score >= 3.0:
        priority_band = "low"
    else:
        priority_band = "reject"

    return {
        "score": score,
        "score_scale": "0-10",
        "priority_band": priority_band,
        "priority_threshold": PRIORITY_THRESHOLD,
        "mandatory_qualifications_passed": mandatory_passed,
        "compensation_basis": basis,
        "components": components,
        "explanations": explanations,
        "fabricated_budget": False,
        "fabricated_probability": False,
        "deceptive_score_used": False,
    }
