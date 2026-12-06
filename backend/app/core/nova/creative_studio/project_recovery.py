"""Project recovery helpers for interrupted commercial production.

Idempotent restart planning only. Never resumes paid provider posts.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence


def plan_project_recovery(
    *,
    jobs: Sequence[Mapping[str, Any]] | None,
    assets: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    rows = list(jobs or [])
    recoverable = []
    blockers: list[str] = []
    for job in rows:
        status = str(job.get("status") or "").upper()
        kind = str(job.get("kind") or "")
        if status in {"QUEUED", "RUNNING", "FAILED", "INTERRUPTED"}:
            recoverable.append({
                "job_id": job.get("id"),
                "kind": kind,
                "status": status,
                "restart_strategy": "idempotent_replay_if_key_matches",
                "provider_repost_authorized": False,
            })
    if not recoverable and not rows:
        blockers.append("NO_JOBS_TO_RECOVER")

    asset_rows = list(assets or [])
    private_ok = any(
        str(a.get("url") or "").startswith("private-studio-s3://")
        for a in asset_rows
    )
    return {
        "mode": "PROJECT_RECOVERY_PLAN",
        "status": "READY" if recoverable or rows else "BLOCKED",
        "recoverable_jobs": recoverable,
        "private_assets_present": private_ok,
        "provider_repost_authorized": False,
        "paid_execution_authorized": False,
        "blockers": blockers,
        "note": (
            "Recovery replays durable job claims only. It does not authorize new "
            "paid provider submissions."
        ),
    }
