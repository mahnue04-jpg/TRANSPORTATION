"""Contract Execution Intelligence orchestration and CI snapshot."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.nova.central_intelligence.contract_execution.demos import (
    kentucky_legal_aid,
    worcestershire_museum,
)

DEMO_RUNNERS = {
    "kentucky_legal_aid": kentucky_legal_aid.run,
    "worcestershire_museum": worcestershire_museum.run,
}

DEMO_META = {
    "kentucky_legal_aid": {
        "title": "Kentucky Legal Aid — Technology Assessment (demonstration)",
        "opportunity_key": kentucky_legal_aid.OPPORTUNITY_KEY,
        "baseline_before": kentucky_legal_aid.baseline_score_before_demo,
    },
    "worcestershire_museum": {
        "title": "Worcestershire Soldier Museum — Exhibition copy-editing (demonstration)",
        "opportunity_key": worcestershire_museum.OPPORTUNITY_KEY,
        "baseline_before": worcestershire_museum.baseline_score_before_demo,
    },
}


def artifact_root() -> Path:
    # backend/var/contract_execution_demos
    return Path(__file__).resolve().parents[5] / "var" / "contract_execution_demos"


def demo_dir(demo_id: str) -> Path:
    return artifact_root() / demo_id


def run_demonstration(demo_id: str) -> dict[str, Any]:
    if demo_id not in DEMO_RUNNERS:
        raise KeyError(f"Unknown demonstration id: {demo_id}")
    out = demo_dir(demo_id)
    if out.exists():
        # Refresh demonstration package in place (deterministic overwrite).
        for child in out.rglob("*"):
            if child.is_file():
                child.unlink()
    out.mkdir(parents=True, exist_ok=True)
    return DEMO_RUNNERS[demo_id](out)


def ensure_demonstration_packages(*, force: bool = False) -> dict[str, Any]:
    results = {}
    for demo_id in DEMO_RUNNERS:
        manifest = demo_dir(demo_id) / "PACKAGE_MANIFEST.json"
        if force or not manifest.is_file():
            results[demo_id] = run_demonstration(demo_id)
        else:
            import json

            results[demo_id] = {
                "demo_id": demo_id,
                "cached": True,
                "package": json.loads(manifest.read_text(encoding="utf-8")),
                "scores": {
                    "before": DEMO_META[demo_id]["baseline_before"](),
                },
            }
            result_path = demo_dir(demo_id) / "DEMO_RESULT.json"
            if result_path.is_file():
                results[demo_id] = json.loads(result_path.read_text(encoding="utf-8"))
                results[demo_id]["cached"] = True
    return results


def list_artifacts(demo_id: str) -> list[dict[str, Any]]:
    root = demo_dir(demo_id)
    if not root.is_dir():
        return []
    rows = []
    for path in sorted(root.iterdir()):
        if path.is_file():
            rows.append(
                {
                    "name": path.name,
                    "bytes": path.stat().st_size,
                    "download_path": f"/api/nova/central-intelligence/contract-execution/artifacts/{demo_id}/{path.name}",
                }
            )
    return rows


def get_artifact_path(demo_id: str, filename: str) -> Path:
    if demo_id not in DEMO_RUNNERS:
        raise KeyError("unknown demo")
    if "/" in filename or "\\" in filename or ".." in filename:
        raise ValueError("invalid filename")
    path = demo_dir(demo_id) / filename
    if not path.is_file():
        raise FileNotFoundError(filename)
    return path


def contract_execution_snapshot(*, ensure: bool = True) -> dict[str, Any]:
    packages = ensure_demonstration_packages(force=False) if ensure else {}
    candidates = []
    for demo_id, meta in DEMO_META.items():
        result = packages.get(demo_id) or {}
        scores = result.get("scores") or {}
        before = (scores.get("before") or {}).get("score") or meta["baseline_before"]()["score"]
        after = (scores.get("after") or {}).get("score")
        package = result.get("package") or {}
        qa = package.get("quality_assurance") or {}

        def _score_view(score: dict | None) -> dict:
            if not isinstance(score, dict):
                return {"raw_total": None, "effective_total": None, "qualified": False}
            return {
                "raw_total": score.get("raw_total"),
                "effective_total": score.get("effective_total"),
                "qualified": bool(score.get("qualified")),
                "unmet_mandatory_requirements": score.get("unmet_mandatory_requirements") or [],
                "mandatory_override_applied": bool(score.get("mandatory_override_applied")),
            }

        before_view = _score_view(before if isinstance(before, dict) else None)
        after_view = _score_view(after if isinstance(after, dict) else None)
        candidates.append(
            {
                "demo_id": demo_id,
                "opportunity_key": meta["opportunity_key"],
                "title": meta["title"],
                "is_demonstration": True,
                "not_a_client_project": True,
                # Display raw component totals; effective_total stays 0 while mandatory gates remain unmet.
                "capability_score_before": before_view.get("raw_total"),
                "capability_score_after": after_view.get("raw_total"),
                "capability_score_before_effective": before_view.get("effective_total"),
                "capability_score_after_effective": after_view.get("effective_total"),
                "score_detail_before": before_view,
                "score_detail_after": after_view,
                "qualified": after_view.get("qualified") if after else before_view.get("qualified"),
                "unmet_mandatory": (after_view.get("unmet_mandatory_requirements") if after else before_view.get("unmet_mandatory_requirements")),
                "improvement_assignments": ((scores.get("after") or scores.get("before") or {}).get("gap_plan") or {}).get("actions")
                or ((meta["baseline_before"]().get("gap_plan") or {}).get("actions")),
                "completed_professional_demonstrations": bool(package.get("artifacts")),
                "quality_control": {
                    "final_delivery_allowed": qa.get("final_delivery_allowed"),
                    "blocking_issues": qa.get("blocking_issues") or [],
                },
                "tender_preparation_status": "demonstration_only_not_authorized_for_submission",
                "required_owner_decisions": result.get("owner_actions") or [],
                "professional_partner_requirements": result.get("professional_partner_actions") or [],
                "delivery_readiness": "blocked_until_owner_and_qa_gates_clear",
                "artifacts": list_artifacts(demo_id),
                "downloadable": True,
            }
        )
    return {
        "available": True,
        "mode": "demonstration_and_preparation_only",
        "auto_submit": False,
        "live_tender_submission": False,
        "contract_acceptance": False,
        "charge": False,
        "live_email": False,
        "fabricated_references_forbidden": True,
        "scoring_model": {
            "deliverable_capability": 4,
            "professional_readiness_evidence": 2,
            "procurement_eligibility": 2,
            "capacity_and_scheduling": 2,
            "threshold": 8.5,
            "mandatory_override": True,
        },
        "candidates": candidates,
        "demonstrations": {
            demo_id: {
                "title": meta["title"],
                "artifact_count": len(list_artifacts(demo_id)),
                "run_path": f"/api/nova/central-intelligence/contract-execution/demonstrations/{demo_id}/run",
            }
            for demo_id, meta in DEMO_META.items()
        },
        "executive_summary": (
            "Contract Execution Intelligence prepares requirement intake, transparent scoring, "
            "Operations decomposition, genuine demonstration artifacts, and QA gates. "
            "Live tender submission and contract acceptance remain disabled."
        ),
    }
