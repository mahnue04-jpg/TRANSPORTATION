"""Map qualification evidence to commercial opportunity classes."""
from __future__ import annotations

import re
from typing import Any

COMMERCIAL_CLASSES = (
    "Qualified",
    "Conditionally qualified",
    "Subcontract opportunity",
    "Owner action required",
    "Insufficient evidence",
    "Disqualified",
    "Expired",
    "Duplicate",
    "Suspicious or unverifiable",
)

_FEE = re.compile(r"\b(application fee|pay to apply|registration fee)\b", re.I)
_SUSPICIOUS = re.compile(
    r"\b(wire transfer fee|crypto payment only|guaranteed award|send bank details|"
    r"western union|gift card payment)\b",
    re.I,
)


def classify_commercial(
    opportunity: dict[str, Any],
    qualification: dict[str, Any],
) -> dict[str, Any]:
    text = "\n".join(
        str(opportunity.get(key) or "")
        for key in ("opportunity_title", "description", "requirements", "source_url")
    )
    explanations: list[str] = []

    if opportunity.get("is_duplicate") or qualification.get("duplicate"):
        return {
            "commercial_class": "Duplicate",
            "explanation": "Duplicate of an existing opportunity record.",
            "explanations": ["Duplicate of an existing opportunity record."],
        }
    if opportunity.get("expired") or str(opportunity.get("status") or "").upper() in {"EXPIRED", "CLOSED", "ARCHIVED"}:
        return {
            "commercial_class": "Expired",
            "explanation": "Opportunity is expired, closed, or archived.",
            "explanations": ["Opportunity is expired, closed, or archived."],
        }
    if opportunity.get("application_fee_required") or _FEE.search(text):
        explanations.append("Application or registration fee detected; disqualified by policy.")
        return {
            "commercial_class": "Disqualified",
            "explanation": explanations[0],
            "explanations": explanations,
        }
    if _SUSPICIOUS.search(text) or opportunity.get("evidence_quality") == "unverifiable":
        explanations.append("Listing appears suspicious or unverifiable.")
        return {
            "commercial_class": "Suspicious or unverifiable",
            "explanation": explanations[0],
            "explanations": explanations,
        }

    outcome = str(qualification.get("outcome") or "")
    reasons = [str(item) for item in (qualification.get("reasons") or [])]

    if opportunity.get("engagement_type") == "employment":
        explanations.append("Employment requires personal participation; Nova cannot apply as a human.")
        return {
            "commercial_class": "Disqualified",
            "explanation": explanations[0],
            "explanations": explanations + reasons,
        }

    if outcome in {"NOT_SUITABLE"} or qualification.get("driving_required") or qualification.get(
        "regulated_professional_judgment_required"
    ):
        explanations.append("Mandatory disqualification: unsupported or prohibited work requirements.")
        return {
            "commercial_class": "Disqualified",
            "explanation": explanations[0],
            "explanations": explanations + reasons,
        }

    if (
        opportunity.get("local_registration_required")
        or opportunity.get("citizenship_required")
        or opportunity.get("audited_financials_required")
        or opportunity.get("prior_contracts_required")
        or opportunity.get("certification_restricted")
    ):
        explanations.append("Prime qualification barriers present; subcontract route may be realistic.")
        return {
            "commercial_class": "Subcontract opportunity",
            "explanation": explanations[0],
            "explanations": explanations + reasons,
        }

    if outcome == "INSUFFICIENT_INFORMATION" or qualification.get("missing_information"):
        explanations.append("Insufficient evidence to confirm eligibility.")
        return {
            "commercial_class": "Insufficient evidence",
            "explanation": explanations[0],
            "explanations": explanations + reasons,
        }

    owner_actions = qualification.get("owner_actions") or []
    if outcome in {"HUMAN_REQUIRED", "NOVA_WITH_OWNER_REVIEW"} or owner_actions:
        if outcome == "NOVA_WITH_OWNER_REVIEW" and not owner_actions:
            explanations.append("Conditionally matched capabilities; owner review still required.")
            return {
                "commercial_class": "Conditionally qualified",
                "explanation": explanations[0],
                "explanations": explanations + reasons,
            }
        explanations.append("Owner action is required before preparation or submission.")
        return {
            "commercial_class": "Owner action required",
            "explanation": explanations[0],
            "explanations": explanations + reasons,
        }

    if outcome == "NOVA_CAN_PERFORM":
        explanations.append("Mandatory screens passed against verified AMICOR capabilities.")
        return {
            "commercial_class": "Qualified",
            "explanation": explanations[0],
            "explanations": explanations + reasons,
        }

    explanations.append("Default fail-closed: insufficient evidence for a stronger class.")
    return {
        "commercial_class": "Insufficient evidence",
        "explanation": explanations[0],
        "explanations": explanations + reasons,
    }
