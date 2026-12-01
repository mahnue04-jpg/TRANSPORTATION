"""Professional Operations execution decomposition for supported contracts."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from app.core.nova.central_intelligence.contract_execution.advanced_analysis import forecast_resources
from app.core.nova.central_intelligence.contract_execution.quality_assurance import (
    verify_deliverable_package,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_execution_plan(
    *,
    opportunity_key: str,
    title: str,
    workstreams: list[dict[str, Any]],
    acceptance_criteria: list[dict[str, Any]] | None = None,
    calendar_days_available: int = 15,
) -> dict[str, Any]:
    assignments = []
    milestones = []
    for stream in workstreams:
        stream_id = str(stream.get("id") or uuid4())
        for task in stream.get("assignments") or []:
            assignments.append(
                {
                    "assignment_id": str(task.get("id") or uuid4()),
                    "workstream_id": stream_id,
                    "workstream": stream.get("name"),
                    "title": task.get("title"),
                    "required_inputs": list(task.get("required_inputs") or []),
                    "dependencies": list(task.get("dependencies") or []),
                    "deliverable_spec": task.get("deliverable_spec"),
                    "requirement_ids": list(task.get("requirement_ids") or []),
                    "quality_controls": list(task.get("quality_controls") or []),
                    "owner_approval_required": bool(task.get("owner_approval_required")),
                    "status": task.get("status") or "planned",
                }
            )
        for mile in stream.get("milestones") or []:
            milestones.append(
                {
                    "milestone_id": str(mile.get("id") or uuid4()),
                    "workstream_id": stream_id,
                    "title": mile.get("title"),
                    "due_label": mile.get("due_label"),
                    "status": mile.get("status") or "planned",
                }
            )
    forecast = forecast_resources(
        workstreams=workstreams,
        calendar_days_available=calendar_days_available,
    )
    return {
        "plan_id": str(uuid4()),
        "opportunity_key": opportunity_key,
        "title": title,
        "generated_at_utc": _now(),
        "workstreams": workstreams,
        "assignments": assignments,
        "milestones": milestones,
        "resource_forecast": forecast,
        "acceptance_criteria": list(acceptance_criteria or []),
        "secure_final_delivery": {
            "enabled": False,
            "reason": "Owner approval and QA gate required; live customer delivery remains disabled",
        },
        "autonomous_external_actions": False,
        "charge": False,
        "live_email": False,
    }


def build_traceability_matrix(
    *,
    requirements: list[dict[str, Any]],
    artifacts: list[str],
    mapping: dict[str, list[str]],
) -> dict[str, Any]:
    """Map each requirement id/text to covering deliverable artifact names."""
    rows = []
    uncovered = []
    for req in requirements:
        rid = str(req.get("id") or req.get("text") or "")
        text = str(req.get("text") or "")
        key = rid if rid in mapping else text
        covers = list(mapping.get(key) or mapping.get(text) or [])
        present = [name for name in covers if name in artifacts]
        missing = [name for name in covers if name not in artifacts]
        status = "covered" if present and not missing else ("partial" if present else "uncovered")
        if status != "covered" and req.get("status") not in {"unmet", "required", "demo_only"}:
            # Technical demo requirements should be covered; live eligibility may remain uncovered.
            if req.get("category_split") == "technical" or req.get("kind") == "deliverable":
                uncovered.append(text)
        rows.append(
            {
                "requirement_id": rid,
                "requirement": text,
                "kind": req.get("kind"),
                "status": req.get("status"),
                "mapped_artifacts": covers,
                "present_artifacts": present,
                "missing_artifacts": missing,
                "coverage": status,
            }
        )
    return {
        "generated_at_utc": _now(),
        "rows": rows,
        "uncovered_technical": uncovered,
        "complete_for_technical_demo": len(uncovered) == 0,
    }


def build_revision_log(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    log = []
    for idx, entry in enumerate(entries, start=1):
        log.append(
            {
                "revision": int(entry.get("revision") or idx),
                "stage": entry.get("stage") or f"stage_{idx}",
                "note": entry.get("note") or "",
                "author": entry.get("author") or "Nova Contract Execution",
                "at_utc": entry.get("at_utc") or _now(),
                "corrections": list(entry.get("corrections") or []),
            }
        )
    return log


def secure_artifact_index(artifact_paths: dict[str, Path]) -> dict[str, Any]:
    """Hash demonstration artifacts for tamper-evident local packaging (not live vault)."""
    items = []
    for name, path in sorted(artifact_paths.items()):
        if not path.is_file():
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        items.append(
            {
                "name": name,
                "bytes": path.stat().st_size,
                "sha256": digest,
                "classification": "demonstration_redacted",
            }
        )
    return {
        "generated_at_utc": _now(),
        "channel": "local_demonstration_package_only",
        "live_client_vault": False,
        "items": items,
    }


def evaluate_acceptance_criteria(
    criteria: list[dict[str, Any]],
    *,
    evidence: dict[str, bool],
) -> dict[str, Any]:
    results = []
    unmet = []
    for item in criteria:
        key = str(item.get("id") or item.get("text") or "")
        met = bool(evidence.get(key, evidence.get(str(item.get("text") or ""), False)))
        results.append({"criterion": item.get("text"), "id": key, "met": met, "live_only": bool(item.get("live_only"))})
        if not met and not item.get("live_only"):
            unmet.append(item.get("text"))
    return {
        "results": results,
        "demo_acceptance_met": len(unmet) == 0,
        "unmet_demo_criteria": unmet,
        "note": "Live customer acceptance remains separate from demonstration package acceptance",
    }


def run_artifact_pipeline(
    *,
    opportunity_key: str,
    title: str,
    output_dir: Path,
    required_artifacts: list[str],
    producers: dict[str, Callable[[Path], Path]],
    qa_checks: dict[str, Any],
    revisions: list[dict[str, Any]] | None = None,
    traceability: dict[str, Any] | None = None,
    acceptance: dict[str, Any] | None = None,
    independent_qc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create genuine files, validate, and package — never claim live delivery."""
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact_paths: dict[str, Path] = {}
    created: list[dict[str, Any]] = []
    for name, producer in producers.items():
        path = producer(output_dir)
        artifact_paths[name] = path
        created.append(
            {
                "name": name,
                "path": str(path),
                "bytes": path.stat().st_size if path.is_file() else 0,
                "created_at_utc": _now(),
            }
        )
    qa = verify_deliverable_package(
        required_artifacts=required_artifacts,
        artifact_paths=artifact_paths,
        checks=qa_checks,
        independent_qc=independent_qc,
    )
    revision_log = build_revision_log(list(revisions or []))
    secure_index = secure_artifact_index(artifact_paths)
    package_manifest = {
        "opportunity_key": opportunity_key,
        "title": title,
        "generated_at_utc": _now(),
        "artifacts": created,
        "revisions": revision_log,
        "traceability": traceability or {},
        "acceptance_criteria_evaluation": acceptance or {},
        "secure_artifact_index": secure_index,
        "quality_assurance": qa,
        "delivery_readiness_verification": {
            "package_complete": qa.get("completeness_pass", not qa.get("blocking_issues")),
            "independent_qc_pass": bool((independent_qc or {}).get("pass", False)),
            "owner_signoff": False,
            "live_customer_delivery": False,
            "status": "packaged_for_owner_review",
        },
        "handover": {
            "status": "packaged_for_owner_review" if not qa.get("blocking_issues") else "blocked_pending_qa",
            "final_customer_delivery": False,
            "secure_delivery_channel": "local_demonstration_package_only",
        },
        "disclaimer": (
            "Demonstration package only. Not a completed client engagement, historical reference, "
            "or authorized tender submission."
        ),
    }
    # Persist secure index and refresh hashes including manifest later
    index_path = output_dir / "SECURE_ARTIFACT_INDEX.json"
    index_path.write_text(json.dumps(secure_index, indent=2), encoding="utf-8")
    artifact_paths["SECURE_ARTIFACT_INDEX.json"] = index_path
    package_manifest["artifacts"].append(
        {
            "name": "SECURE_ARTIFACT_INDEX.json",
            "path": str(index_path),
            "bytes": index_path.stat().st_size,
            "created_at_utc": _now(),
        }
    )

    manifest_path = output_dir / "PACKAGE_MANIFEST.json"
    manifest_path.write_text(json.dumps(package_manifest, indent=2), encoding="utf-8")
    artifact_paths["PACKAGE_MANIFEST.json"] = manifest_path
    package_manifest["artifacts"].append(
        {
            "name": "PACKAGE_MANIFEST.json",
            "path": str(manifest_path),
            "bytes": manifest_path.stat().st_size,
            "created_at_utc": _now(),
        }
    )
    # Re-hash including indexes
    package_manifest["secure_artifact_index"] = secure_artifact_index(artifact_paths)
    index_path.write_text(json.dumps(package_manifest["secure_artifact_index"], indent=2), encoding="utf-8")
    manifest_path.write_text(json.dumps(package_manifest, indent=2), encoding="utf-8")
    return package_manifest
