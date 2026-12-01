"""Reusable contract requirement intake and assessment."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


REQUIREMENT_KINDS = (
    "mandatory",
    "preferred",
    "professional_experience",
    "procurement_eligibility",
    "deliverable",
    "acceptance_criteria",
    "compensation",
    "deadline",
    "security_confidentiality",
    "owner_or_partner_involvement",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_requirement(raw: dict[str, Any]) -> dict[str, Any]:
    kind = str(raw.get("kind") or "mandatory").strip().lower()
    if kind not in REQUIREMENT_KINDS:
        kind = "mandatory"
    return {
        "id": str(raw.get("id") or uuid4()),
        "kind": kind,
        "text": str(raw.get("text") or "").strip(),
        "mandatory": bool(raw.get("mandatory", kind in {"mandatory", "procurement_eligibility", "security_confidentiality"})),
        "category_split": str(raw.get("category_split") or "technical"),
        "status": str(raw.get("status") or "unassessed"),
        "evidence": raw.get("evidence"),
        "owner_or_partner_required": bool(raw.get("owner_or_partner_required")),
    }


def build_intake_package(
    *,
    opportunity_key: str,
    title: str,
    buyer: str,
    document_type: str,
    source_note: str,
    requirements: list[dict[str, Any]],
    compensation: dict[str, Any] | None = None,
    deadlines: dict[str, Any] | None = None,
    security: dict[str, Any] | None = None,
    partner_involvement: list[str] | None = None,
) -> dict[str, Any]:
    normalized = [normalize_requirement(item) for item in requirements]
    technical = [r for r in normalized if r["category_split"] == "technical"]
    legal = [r for r in normalized if r["category_split"] in {"legal", "eligibility", "procurement"}]
    experience = [r for r in normalized if r["category_split"] in {"experience", "reference"}]
    other = [
        r
        for r in normalized
        if r not in technical and r not in legal and r not in experience
    ]
    return {
        "intake_id": str(uuid4()),
        "opportunity_key": opportunity_key,
        "title": title,
        "buyer": buyer,
        "document_type": document_type,
        "source_note": source_note,
        "generated_at_utc": _now(),
        "is_demonstration": True,
        "not_a_client_project": True,
        "not_a_historical_reference": True,
        "requirements": normalized,
        "requirement_splits": {
            "technical_capability": technical,
            "legal_eligibility": legal,
            "experience_and_references": experience,
            "other": other,
        },
        "compensation": compensation or {"available": False},
        "deadlines": deadlines or {"available": False},
        "security_and_confidentiality": security or {"classification": "demonstration_redacted"},
        "required_owner_or_professional_partner_involvement": list(partner_involvement or []),
        "missing_capabilities": [
            r["text"] for r in normalized if r["status"] in {"missing", "unmet", "gap"}
        ],
        "auto_submit": False,
        "live_tender_submission": False,
        "contract_acceptance": False,
    }
