"""Professional Operations execution decomposition for supported contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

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
    return {
        "plan_id": str(uuid4()),
        "opportunity_key": opportunity_key,
        "title": title,
        "generated_at_utc": _now(),
        "workstreams": workstreams,
        "assignments": assignments,
        "milestones": milestones,
        "secure_final_delivery": {
            "enabled": False,
            "reason": "Owner approval and QA gate required; live customer delivery remains disabled",
        },
        "autonomous_external_actions": False,
        "charge": False,
        "live_email": False,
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
    )
    package_manifest = {
        "opportunity_key": opportunity_key,
        "title": title,
        "generated_at_utc": _now(),
        "artifacts": created,
        "revisions": list(revisions or []),
        "quality_assurance": qa,
        "handover": {
            "status": "packaged_for_owner_review" if qa["final_delivery_allowed"] else "blocked_pending_qa",
            "final_customer_delivery": False,
            "secure_delivery_channel": "local_demonstration_package_only",
        },
        "disclaimer": (
            "Demonstration package only. Not a completed client engagement, historical reference, "
            "or authorized tender submission."
        ),
    }
    manifest_path = output_dir / "PACKAGE_MANIFEST.json"
    import json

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
    return package_manifest
