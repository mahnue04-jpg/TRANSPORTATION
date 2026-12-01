"""Reusable professional analysis helpers for contract execution packages."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any


US_SPELLINGS = {
    "organized": "organised",
    "organization": "organisation",
    "honor": "honour",
    "color": "colour",
    "center": "centre",
    "defense": "defence",
    " favor": " favour",
    "analyze": "analyse",
    "analyzing": "analysing",
    "traveled": "travelled",
}


def analyze_software_inventory(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Automated inventory analysis over structured technology records."""
    by_category: dict[str, int] = Counter()
    unsupported = []
    eol = []
    cloud = 0
    onprem = 0
    for row in records:
        cat = str(row.get("category") or "unspecified")
        by_category[cat] += 1
        if row.get("support_status") in {"unsupported", "unknown"}:
            unsupported.append(row.get("name"))
        if row.get("end_of_life"):
            eol.append(row.get("name"))
        if str(row.get("hosting") or "").lower() in {"cloud", "saas"}:
            cloud += 1
        elif str(row.get("hosting") or "").lower() in {"on-prem", "onprem", "local"}:
            onprem += 1
    risk_score = min(100, 15 * len(unsupported) + 20 * len(eol))
    return {
        "record_count": len(records),
        "by_category": dict(by_category),
        "unsupported_or_unknown": unsupported,
        "end_of_life": eol,
        "hosting_mix": {"cloud_saas": cloud, "on_prem": onprem},
        "automation_risk_index": risk_score,
        "recommendations": [
            "Prioritize replacement or hardening for unsupported and end-of-life systems",
            "Consolidate duplicate categories before CRM migration",
            "Document data flows for every system that stores client personal data",
        ],
    }


def systems_architecture_assessment(records: list[dict[str, Any]]) -> dict[str, Any]:
    integrations = sum(1 for r in records if r.get("integrations"))
    single_points = [r.get("name") for r in records if r.get("single_point_of_failure")]
    return {
        "systems_count": len(records),
        "systems_with_integrations": integrations,
        "single_points_of_failure": single_points,
        "architecture_pattern": "spreadsheet_centric_with_ad_hoc_shares"
        if any("spreadsheet" in str(r.get("category") or "").lower() for r in records)
        else "mixed",
        "findings": [
            "Authoritative case state is fragmented across tools",
            "Backup and recovery ownership is unclear for shared folders",
            "Reporting is batch/manual rather than event-driven",
        ],
    }


def cybersecurity_risk_assessment(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    risks = []
    for row in records:
        if row.get("stores_pii") and str(row.get("access_control") or "").lower() in {"open", "weak", "shared-password"}:
            risks.append(
                {
                    "id": f"CYBER-{row.get('name')}",
                    "system": row.get("name"),
                    "likelihood": "High",
                    "impact": "High",
                    "issue": "PII with weak access control",
                    "mitigation": "Enforce SSO/MFA and least-privilege roles",
                }
            )
        if row.get("end_of_life"):
            risks.append(
                {
                    "id": f"EOL-{row.get('name')}",
                    "system": row.get("name"),
                    "likelihood": "Medium",
                    "impact": "High",
                    "issue": "End-of-life platform",
                    "mitigation": "Upgrade or decommission with data migration plan",
                }
            )
    if not risks:
        risks.append(
            {
                "id": "CYBER-BASELINE",
                "system": "estate",
                "likelihood": "Medium",
                "impact": "Medium",
                "issue": "Incomplete hardening evidence",
                "mitigation": "Complete access reviews and backup tests",
            }
        )
    return risks


def data_governance_assessment(records: list[dict[str, Any]]) -> dict[str, Any]:
    pii_systems = [r.get("name") for r in records if r.get("stores_pii")]
    retention = [r.get("name") for r in records if not r.get("retention_policy")]
    return {
        "pii_systems": pii_systems,
        "missing_retention_policy": retention,
        "confidentiality_classification": "demonstration_redacted",
        "controls_required": [
            "Data inventory linked to lawful basis",
            "Retention and disposal schedule",
            "Access logging for case records",
            "Redaction workflow before external sharing",
        ],
    }


def cost_benefit_model(*, users: int, crm_per_user_month: float, advisory_hours: int, hourly_rate: float) -> dict[str, Any]:
    annual_saas = users * crm_per_user_month * 12
    advisory = advisory_hours * hourly_rate
    staff_hours_saved = max(0, users * 2 * 12)  # illustrative reporting hours
    benefit = staff_hours_saved * (hourly_rate * 0.5)
    return {
        "assumptions": {
            "users": users,
            "crm_per_user_month": crm_per_user_month,
            "advisory_hours": advisory_hours,
            "hourly_rate": hourly_rate,
            "illustrative_only": True,
            "not_a_commercial_offer": True,
        },
        "year_1_cost_usd": round(annual_saas + advisory, 2),
        "illustrative_benefit_usd": round(benefit, 2),
        "net_illustrative_usd": round(benefit - (annual_saas + advisory), 2),
        "payback_note": "Illustrative only — replace with organization-specific productivity baselines before any live quote",
    }


def british_english_issues(text: str) -> list[dict[str, str]]:
    issues = []
    lower = f" {text.lower()} "
    for us, uk in US_SPELLINGS.items():
        if us in lower:
            issues.append({"type": "spelling_variant", "found": us.strip(), "prefer": uk, "variety": "British English"})
    if re.search(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", text):
        issues.append({"type": "date_format", "found": "numeric date", "prefer": "day month year (e.g. 5 August 1914)"})
    if re.search(r"\b(conquered|smashed|destroyed)\b", text, re.I):
        issues.append({"type": "sensational_language", "found": "absolute combat verb", "prefer": "cautious interpretive wording"})
    return issues


def readability_report(text: str, *, max_words: int | None = None, max_avg_sentence: float = 24.0) -> dict[str, Any]:
    words = re.findall(r"[A-Za-z0-9']+", text)
    sentences = max(1, len(re.findall(r"[.!?]+", text)))
    avg = len(words) / sentences
    flags = []
    if max_words is not None and len(words) > max_words:
        flags.append(f"Exceeds word-count limit ({len(words)} > {max_words})")
    if avg > max_avg_sentence:
        flags.append(f"Average sentence length {avg:.1f} exceeds {max_avg_sentence}")
    return {
        "word_count": len(words),
        "sentence_count": sentences,
        "avg_words_per_sentence": round(avg, 2),
        "within_limits": not flags,
        "flags": flags,
    }


def cross_document_consistency(documents: dict[str, str], required_terms: list[str]) -> dict[str, Any]:
    missing = {}
    for term in required_terms:
        absent = [name for name, body in documents.items() if term.lower() not in body.lower()]
        if absent:
            missing[term] = absent
    return {
        "required_terms": required_terms,
        "missing_term_locations": missing,
        "consistent": not missing,
    }


def historical_terminology_checks(text: str, glossary: dict[str, str]) -> list[dict[str, str]]:
    findings = []
    for wrong, right in glossary.items():
        if re.search(rf"\b{re.escape(wrong)}\b", text, re.I) and wrong.lower() != right.lower():
            findings.append({"found": wrong, "prefer": right})
    return findings


def forecast_resources(
    *,
    workstreams: list[dict[str, Any]],
    hours_per_assignment: float = 4.0,
    reviewers: int = 1,
    calendar_days_available: int = 15,
) -> dict[str, Any]:
    assignments = 0
    for ws in workstreams:
        assignments += len(ws.get("assignments") or [])
    effort = assignments * hours_per_assignment
    review = max(2.0, assignments * 0.5)
    total = effort + review
    feasible = total <= calendar_days_available * 6  # assume 6 productive hours/day
    return {
        "assignments": assignments,
        "estimated_production_hours": effort,
        "estimated_review_hours": review,
        "total_hours": total,
        "reviewers": reviewers,
        "calendar_days_available": calendar_days_available,
        "feasible_within_window": feasible,
        "note": "Forecast is planning evidence only — not a live staffing commitment",
    }
