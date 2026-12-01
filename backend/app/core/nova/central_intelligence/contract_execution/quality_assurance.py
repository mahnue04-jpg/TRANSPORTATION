"""Independent verification gates for contract demonstration deliverables."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def verify_deliverable_package(
    *,
    required_artifacts: list[str],
    artifact_paths: dict[str, Path],
    checks: dict[str, Any] | None = None,
) -> dict[str, Any]:
    checks = checks or {}
    missing = [name for name in required_artifacts if name not in artifact_paths or not artifact_paths[name].is_file()]
    empty = [
        name
        for name, path in artifact_paths.items()
        if path.is_file() and path.stat().st_size <= 0
    ]
    results = {
        "completeness": {
            "pass": not missing,
            "missing_artifacts": missing,
        },
        "accuracy": {
            "pass": bool(checks.get("accuracy_pass", True)),
            "notes": checks.get("accuracy_notes") or [],
        },
        "requirement_compliance": {
            "pass": bool(checks.get("requirement_compliance_pass", True)),
            "unresolved": checks.get("unresolved_requirements") or [],
        },
        "source_reliability": {
            "pass": bool(checks.get("source_reliability_pass", True)),
            "notes": checks.get("source_notes") or ["Demonstration / fictional sources only"],
        },
        "formatting_quality": {
            "pass": not empty and bool(checks.get("formatting_pass", True)),
            "empty_artifacts": empty,
        },
        "confidentiality": {
            "pass": bool(checks.get("confidentiality_pass", True)),
            "classification": checks.get("classification") or "demonstration_redacted",
        },
        "deadline_readiness": {
            "pass": bool(checks.get("deadline_ready", True)),
            "notes": checks.get("deadline_notes") or [],
        },
        "human_review_required": bool(checks.get("human_review_required", True)),
        "human_review_complete": bool(checks.get("human_review_complete", False)),
        "customer_acceptance_criteria_met": bool(checks.get("acceptance_met", False)),
    }
    blocking = []
    if missing:
        blocking.append("missing_required_artifacts")
    if empty:
        blocking.append("empty_artifacts")
    if not results["requirement_compliance"]["pass"]:
        blocking.append("unresolved_requirements")
    if results["human_review_required"] and not results["human_review_complete"]:
        blocking.append("human_editorial_or_owner_review_required")
    if not results["customer_acceptance_criteria_met"]:
        blocking.append("customer_acceptance_criteria_unmet")
    final_delivery_allowed = len(blocking) == 0
    return {
        "independent_verification": True,
        "checks": results,
        "blocking_issues": blocking,
        "final_delivery_allowed": final_delivery_allowed,
        "simulated_completion_is_not_delivery_proof": True,
        "note": (
            "Final delivery packaging is blocked while mandatory quality requirements remain unresolved. "
            "Demonstration packages are not live customer deliveries."
        ),
    }
