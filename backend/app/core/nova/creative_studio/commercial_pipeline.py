"""Authenticated commercial production pipeline orchestration (prepare-only).

Stages: brief → script → storyboard → scene jobs → narration/captions →
master export → private playback/download readiness. Never submits paid
provider jobs, never starts LIVE checkout, never publishes.
"""
from __future__ import annotations

from typing import Any, Mapping

from app.core.nova.creative_studio.commercial_acceptance import prepare_generation_acceptance
from app.core.nova.creative_studio.commercial_production_prepare import (
    DEFAULT_MAX_ONE_SHOT_COST_USD,
    prepare_commercial_production,
)
from app.core.nova.creative_studio.delivery_access import (
    DeliveryAccessStore,
    claim_or_replay_job,
    get_delivery_access_store,
)


PIPELINE_STAGES = (
    "brief",
    "script",
    "storyboard",
    "scene_jobs",
    "narration",
    "captions",
    "master_export",
    "private_playback",
    "secure_download",
)


def _present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return len(value) > 0
    return True


def evaluate_pipeline_stages(project_state: Mapping[str, Any] | None) -> dict[str, Any]:
    state = dict(project_state or {})
    stages: dict[str, Any] = {}
    stages["brief"] = {
        "complete": _present(state.get("brief")),
        "blocker": None if _present(state.get("brief")) else "BRIEF_REQUIRED",
    }
    stages["script"] = {
        "complete": _present(state.get("script")),
        "blocker": None if _present(state.get("script")) else "SCRIPT_REQUIRED",
    }
    stages["storyboard"] = {
        "complete": _present(state.get("storyboard")) or _present(state.get("scenes")),
        "blocker": None if (_present(state.get("storyboard")) or _present(state.get("scenes"))) else "STORYBOARD_REQUIRED",
    }
    scene_jobs = state.get("scene_jobs") if isinstance(state.get("scene_jobs"), list) else []
    stages["scene_jobs"] = {
        "complete": bool(scene_jobs) and all(str(j.get("status") or "") in {"SUCCEEDED", "GENERATED", "READY"} for j in scene_jobs),
        "blocker": None if stages["storyboard"]["complete"] and scene_jobs else "SCENE_JOBS_REQUIRED",
        "count": len(scene_jobs),
    }
    stages["narration"] = {
        "complete": _present(state.get("narration")) or _present(state.get("voiceover")),
        "blocker": None if (_present(state.get("narration")) or _present(state.get("voiceover"))) else "NARRATION_REQUIRED",
        "engine": (state.get("narration") or {}).get("engine") if isinstance(state.get("narration"), dict) else state.get("narration_engine"),
    }
    captions_ok = (
        state.get("captions_burned_in") is True
        or _present(state.get("subtitle_url"))
        or state.get("captions_sidecar_ready") is True
        or _present(state.get("captions"))
    )
    stages["captions"] = {
        "complete": bool(captions_ok),
        "blocker": None if captions_ok else "CAPTIONS_REQUIRED",
    }
    stages["master_export"] = {
        "complete": _present(state.get("master_export_path")) or state.get("master_export_ready") is True,
        "blocker": None if (_present(state.get("master_export_path")) or state.get("master_export_ready") is True) else "MASTER_EXPORT_REQUIRED",
        "paid_provider": False,
    }
    stages["private_playback"] = {
        "complete": state.get("private_playback_authorized") is True,
        "blocker": None if state.get("private_playback_authorized") is True else "PRIVATE_PLAYBACK_GRANT_REQUIRED",
    }
    stages["secure_download"] = {
        "complete": state.get("secure_download_authorized") is True,
        "blocker": None if state.get("secure_download_authorized") is True else "SECURE_DOWNLOAD_GRANT_REQUIRED",
    }
    blockers = [s["blocker"] for s in stages.values() if s.get("blocker")]
    return {
        "stages": stages,
        "ordered": list(PIPELINE_STAGES),
        "blockers": blockers,
        "complete": not blockers,
        "provider_submission_authorized": False,
        "stripe_live": False,
        "auto_publish": False,
    }


def prepare_commercial_pipeline(
    *,
    owner_id: str,
    project_id: str,
    project_state: Mapping[str, Any] | None,
    scenes: list[Any],
    assets: list[Any],
    provider_status: Any,
    budget_confirmed: bool,
    media_resolver: Any,
    quote_adapter: Any = None,
    max_cost_usd: Any = DEFAULT_MAX_ONE_SHOT_COST_USD,
    idempotency_key: str = "commercial-pipeline-prepare-v1",
    job_ledger: dict[str, Any] | None = None,
    access_store: DeliveryAccessStore | None = None,
    asset_id: str | None = None,
    sha256: str | None = None,
) -> dict[str, Any]:
    """Build a full commercial pipeline package without activating paid work."""
    ledger = job_ledger if job_ledger is not None else {}
    claim = claim_or_replay_job(
        ledger,
        owner_id=owner_id,
        project_id=project_id,
        job_kind="commercial_pipeline_prepare",
        idempotency_key=idempotency_key,
        payload={"project_id": project_id, "max_cost_usd": str(max_cost_usd)},
    )
    if claim["status"] == "CONFLICT":
        return {
            "mode": "COMMERCIAL_PIPELINE_PREPARE",
            "status": "BLOCKED",
            "blockers": claim["blockers"],
            "idempotency": claim,
            "generation_submitted": False,
            "paid_execution_authorized": False,
        }

    stage_report = evaluate_pipeline_stages(project_state)
    prepare = prepare_commercial_production(
        scenes=scenes,
        assets=assets,
        provider_status=provider_status,
        budget_confirmed=budget_confirmed,
        media_resolver=media_resolver,
        max_cost_usd=max_cost_usd,
        quote_adapter=quote_adapter,
        include_nci_summary=True,
    )
    acceptance = prepare_generation_acceptance(
        scenes=scenes,
        assets=assets,
        provider_status=provider_status,
        budget_confirmed=budget_confirmed,
        media_resolver=media_resolver,
        max_cost_usd=max_cost_usd,
        quote_adapter=quote_adapter,
        asset_metadata=(project_state or {}).get("asset_metadata"),
        private_ref=(project_state or {}).get("private_ref"),
        owner_id=owner_id,
        project_id=project_id,
        sha256=sha256 or (project_state or {}).get("sha256"),
        require_private_storage=True,
    )

    store = access_store or get_delivery_access_store()
    grants: dict[str, Any] = {}
    if asset_id:
        try:
            grants["playback"] = store.issue_grant(
                owner_id=owner_id,
                project_id=project_id,
                asset_id=asset_id,
                purpose="protected_playback",
                sha256=sha256,
            )
            grants["download"] = store.issue_grant(
                owner_id=owner_id,
                project_id=project_id,
                asset_id=asset_id,
                purpose="secure_download",
                sha256=sha256,
            )
        except Exception as exc:  # noqa: BLE001 - surface as blocker, never raise into provider
            grants["error"] = str(getattr(exc, "code", None) or exc)

    # Stage completeness is advisory for owner UX; spend gates stay on prepare/acceptance.
    blockers = list(dict.fromkeys([
        *list(prepare.get("blockers") or []),
        *list(acceptance.get("blockers") or []),
    ]))
    package_ready = prepare.get("status") == "READY_FOR_OWNER_REVIEW" and not list(prepare.get("blockers") or [])

    nci = {
        "lane": "creative_studio_commercial_pipeline",
        "mode": "PREPARE_ONLY",
        "prepare_status": prepare.get("status"),
        "acceptance_status": acceptance.get("status"),
        "stage_blockers": list(stage_report.get("blockers") or []),
        "paid_execution_authorized": False,
        "generation_submitted": False,
        "verification": "unverified",
        "production_ready": False,
        "note": (
            "Read-only pipeline readiness for Central Intelligence. "
            "Paid provider requests remain blocked."
        ),
    }

    return {
        "mode": "COMMERCIAL_PIPELINE_PREPARE",
        "status": "READY_FOR_OWNER_REVIEW" if package_ready else "BLOCKED",
        "owner_id": owner_id,
        "project_id": project_id,
        "pipeline": stage_report,
        "prepare": prepare,
        "acceptance": acceptance,
        "delivery_grants": grants,
        "idempotency": claim,
        "blockers": blockers,
        "generation_submitted": False,
        "provider_charge_incurred": False,
        "paid_execution_authorized": False,
        "fal_submission_authorized": False,
        "stripe_live": False,
        "auto_publish": False,
        "customer_delivery_authorized": False,
        "nci_summary": nci,
        "note": (
            "End-to-end commercial pipeline prepare package. Completing stages "
            "does not authorize paid rendering, LIVE payments, or publish."
        ),
    }
