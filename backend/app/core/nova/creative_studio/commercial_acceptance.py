"""Controlled commercial acceptance packaging for Creative Studio.

Assembles owner-review evidence for private storage, protected playback,
secure downloads, motion/lip-sync/captions/mobile checks, and a capped
generation cost estimate. Never submits paid provider jobs, never starts
LIVE checkout, and never publishes.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Mapping

from app.core.nova.creative_studio import private_object_storage as storage
from app.core.nova.creative_studio.av_quality import apply_av_gate_to_metadata, run_av_quality_gate
from app.core.nova.creative_studio.commercial_production_prepare import (
    DEFAULT_MAX_ONE_SHOT_COST_USD,
    prepare_commercial_production,
    quote_one_shot_cost,
)
from app.core.nova.creative_studio.export import commercial_complete_allowed
from app.core.nova.creative_studio.walking_presenter import validate_presenter_mp4


MediaResolver = Callable[[str], Any]


def _bool(value: Any) -> bool:
    return value is True


def evaluate_private_storage(*, require_enabled: bool = True) -> dict[str, Any]:
    enabled = storage.enabled()
    blockers: list[str] = []
    reachable = False
    if require_enabled and not enabled:
        blockers.append("PRIVATE_STORAGE_DISABLED")
    elif enabled:
        try:
            storage.verify_bucket_ready()
            reachable = True
        except storage.PrivateStorageError:
            blockers.append("PRIVATE_STORAGE_UNREACHABLE")
    return {
        "enabled": enabled,
        "reachable": reachable,
        "ready": enabled and reachable and not blockers,
        "blockers": blockers,
        "note": (
            "Private object storage must be enabled and reachable before paid "
            "provider submission. This check is read-only."
        ),
    }


def evaluate_protected_delivery(
    *,
    asset_metadata: Mapping[str, Any] | None,
    private_ref: str | None,
    owner_id: str | None,
    project_id: str | None,
    sha256: str | None,
) -> dict[str, Any]:
    meta = dict(asset_metadata or {})
    blockers: list[str] = []
    playback = {
        "authenticated_owner_required": True,
        "bearer_token_from_url_forbidden": True,
        "cache_control": "private, no-store",
        "owner_project_isolation": True,
        "ready": False,
    }
    download = {
        "authenticated_owner_required": True,
        "attachment_disposition": True,
        "checksum_required": True,
        "query_token_forbidden": True,
        "ready": False,
    }

    if not private_ref:
        blockers.append("PRIVATE_ASSET_REF_REQUIRED")
    if not owner_id or not project_id:
        blockers.append("OWNER_PROJECT_SCOPE_REQUIRED")
    if not isinstance(sha256, str) or len(sha256) != 64:
        blockers.append("CHECKSUM_REQUIRED")

    object_ok = False
    if private_ref and owner_id and project_id and isinstance(sha256, str) and len(sha256) == 64:
        try:
            object_ok = storage.object_exists(private_ref, owner_id, project_id, sha256)
        except Exception:
            blockers.append("PRIVATE_OBJECT_LOOKUP_FAILED")
            object_ok = False
        if not object_ok and "PRIVATE_OBJECT_LOOKUP_FAILED" not in blockers:
            blockers.append("PRIVATE_OBJECT_MISSING_OR_MISMATCH")

    if meta.get("publish_ready") is True:
        blockers.append("PUBLISH_READY_FORBIDDEN_UNTIL_OWNER_ACCEPTANCE")

    ready = object_ok and not blockers
    playback["ready"] = ready
    download["ready"] = ready
    return {
        "protected_playback": playback,
        "secure_downloads": download,
        "private_object_verified": object_ok,
        "blockers": blockers,
        "ready": ready,
    }


def evaluate_media_quality(
    *,
    local_mp4: Path | None,
    asset_metadata: Mapping[str, Any] | None,
    min_seconds: float = 4.5,
    max_seconds: float = 6.5,
) -> dict[str, Any]:
    meta = dict(asset_metadata or {})
    probe: dict[str, Any] | None = None
    blockers: list[str] = []
    if local_mp4 is not None:
        if not Path(local_mp4).is_file():
            blockers.append("LOCAL_MP4_MISSING")
        else:
            probe = validate_presenter_mp4(
                Path(local_mp4),
                min_seconds=min_seconds,
                max_seconds=max_seconds,
            )
            if not probe.get("ok"):
                blockers.append("MP4_PROBE_FAILED")

    actor_movement = _bool(meta.get("actor_movement_verified")) or _bool(meta.get("real_motion"))
    lip_sync = _bool(meta.get("lip_sync")) or _bool(meta.get("body_lipsync"))
    captions = (
        _bool(meta.get("captions_burned_in"))
        or bool(meta.get("subtitle_url"))
        or _bool(meta.get("captions_sidecar_ready"))
    )
    mobile = (
        _bool(meta.get("mobile_download_ready"))
        or _bool(meta.get("iphone_playback_verified"))
        or (probe is not None and probe.get("ok") is True and str(probe.get("video_codec") or "").lower() in {"h264", "avc1"})
    )

    if not actor_movement:
        blockers.append("ACTOR_MOVEMENT_UNVERIFIED")
    if not lip_sync:
        blockers.append("LIP_SYNC_UNVERIFIED")
    if not captions:
        blockers.append("CAPTIONS_UNVERIFIED")
    if not mobile:
        blockers.append("MOBILE_PLAYBACK_UNVERIFIED")

    script = str(
        meta.get("approved_genova_narration")
        or meta.get("narration_script")
        or (meta.get("narration") or {}).get("script")
        or ""
    )
    # Commercial media quality requires measurable envelopes from media when present;
    # boolean timing stamps alone are never treated as lip-sync proof.
    require_envelopes = (
        local_mp4 is not None
        or isinstance(meta.get("mouth_envelope"), list)
        or isinstance(meta.get("rms_envelope"), list)
        or meta.get("require_av_envelopes") is True
    )
    av_gate = run_av_quality_gate(
        script=script,
        metadata=meta,
        scene_count=int(meta.get("scene_count") or 0),
        require_envelopes=require_envelopes,
    )
    stamped = apply_av_gate_to_metadata(meta, av_gate)
    if av_gate.get("ok") is not True:
        blockers.extend(list(av_gate.get("blockers") or []))
        blockers = list(dict.fromkeys(blockers))
    if av_gate.get("lip_sync_evidence_source") == "SYNTHETIC_TIMING_METADATA":
        blockers = list(dict.fromkeys([*blockers, "LIP_SYNC_SYNTHETIC_METADATA_NOT_PROOF"]))

    commercial_complete = commercial_complete_allowed(stamped)
    return {
        "probe": probe,
        "actor_movement_verified": actor_movement,
        "lip_sync_verified": _bool(stamped.get("lip_sync_verified")),
        "lip_sync_evidence_source": av_gate.get("lip_sync_evidence_source"),
        "captions_verified": captions,
        "mobile_playback_verified": mobile,
        "av_quality_gate": av_gate,
        "av_quality_ok": av_gate.get("ok") is True,
        "commercial_approval_allowed": av_gate.get("commercial_approval_allowed") is True,
        "commercial_complete_allowed": commercial_complete,
        "blockers": blockers,
        "ready": (
            not blockers
            and actor_movement
            and _bool(stamped.get("lip_sync_verified"))
            and captions
            and mobile
            and av_gate.get("ok") is True
            and av_gate.get("commercial_approval_allowed") is True
        ),
        "note": (
            "Quality flags require owner visual confirmation. Synthetic timing "
            "metadata is not proof of real lip sync. Automated probes do not "
            "certify actor identity or iPhone playback. AV gate failures block "
            "commercial approval."
        ),
    }


def prepare_generation_acceptance(
    *,
    scenes: list[Any],
    assets: list[Any],
    provider_status: Any,
    budget_confirmed: bool,
    media_resolver: MediaResolver,
    max_cost_usd: Any = DEFAULT_MAX_ONE_SHOT_COST_USD,
    quote_adapter: Callable[[Decimal], Mapping[str, Any]] | None = None,
    approved_presenter_image_asset_id: str | None = None,
    local_mp4: Path | None = None,
    asset_metadata: Mapping[str, Any] | None = None,
    private_ref: str | None = None,
    owner_id: str | None = None,
    project_id: str | None = None,
    sha256: str | None = None,
    require_private_storage: bool = True,
) -> dict[str, Any]:
    """Build a controlled real-generation acceptance package without executing paid generation."""
    prepare = prepare_commercial_production(
        scenes=scenes,
        assets=assets,
        provider_status=provider_status,
        budget_confirmed=budget_confirmed,
        media_resolver=media_resolver,
        max_cost_usd=max_cost_usd,
        quote_adapter=quote_adapter,
        approved_presenter_image_asset_id=approved_presenter_image_asset_id,
        include_nci_summary=True,
    )
    storage_status = evaluate_private_storage(require_enabled=require_private_storage)
    delivery = evaluate_protected_delivery(
        asset_metadata=asset_metadata,
        private_ref=private_ref,
        owner_id=owner_id,
        project_id=project_id,
        sha256=sha256,
    )
    quality = evaluate_media_quality(local_mp4=local_mp4, asset_metadata=asset_metadata)

    # Cost estimate for owner approval — never authorizes spend.
    estimate = quote_one_shot_cost(max_cost_usd=max_cost_usd, quote_adapter=quote_adapter)
    try:
        cap = Decimal(str(estimate.get("max_cost_usd") or DEFAULT_MAX_ONE_SHOT_COST_USD))
    except (InvalidOperation, TypeError, ValueError):
        cap = DEFAULT_MAX_ONE_SHOT_COST_USD

    # Cost-approval readiness ignores AV/media quality blockers; those gate commercial approval.
    spend_blockers = list(dict.fromkeys([
        *list(prepare.get("blockers") or []),
        *list(storage_status.get("blockers") or []),
        *list(estimate.get("blockers") or []),
    ]))
    approval_blockers = list(dict.fromkeys([
        *list(delivery.get("blockers") or []),
        *list(quality.get("blockers") or []),
    ]))
    blockers = list(dict.fromkeys([*spend_blockers, *approval_blockers]))

    owner_approval_required = True
    paid_execution_authorized = False
    package_ready = (
        prepare.get("status") == "READY_FOR_OWNER_REVIEW"
        and storage_status.get("ready") is True
        and estimate.get("verified") is True
        and not spend_blockers
    )
    commercial_approval_allowed = (
        quality.get("commercial_approval_allowed") is True
        and quality.get("av_quality_ok") is True
        and quality.get("commercial_complete_allowed") is True
        and delivery.get("ready") is True
        and not approval_blockers
    )

    nci = {
        "lane": "creative_studio_commercial_acceptance",
        "mode": "PREPARE_ONLY",
        "prepare_status": prepare.get("status"),
        "private_storage_ready": storage_status.get("ready"),
        "delivery_ready": delivery.get("ready"),
        "quality_blockers": list(quality.get("blockers") or []),
        "av_quality_ok": quality.get("av_quality_ok") is True,
        "commercial_approval_allowed": commercial_approval_allowed,
        "cost_cap_usd": str(cap.quantize(Decimal("0.01"))),
        "checked_cost_usd": estimate.get("checked_cost_usd"),
        "quote_verified": bool(estimate.get("verified")),
        "paid_execution_authorized": False,
        "generation_submitted": False,
        "verification": "unverified",
        "production_ready": False,
        "synthetic_fixture_is_not_commercial": True,
        "note": (
            "Central Intelligence readiness summary only. Paid generation remains "
            "blocked until explicit owner approval of the cost estimate. "
            "AV gate failures block commercial approval."
        ),
    }

    return {
        "mode": "CONTROLLED_ACCEPTANCE_PREPARE",
        "status": "READY_FOR_OWNER_COST_APPROVAL" if package_ready else "BLOCKED",
        "prepare": prepare,
        "private_storage": storage_status,
        "protected_delivery": delivery,
        "media_quality": quality,
        "commercial_approval_allowed": commercial_approval_allowed,
        "generation_cost_estimate": {
            **estimate,
            "owner_approval_required": owner_approval_required,
            "paid_execution_authorized": paid_execution_authorized,
            "approval_phrase_required": (
                "Approve one five-second Creative Studio generation at or below "
                f"${cap.quantize(Decimal('0.01'))} USD on staging only"
            ),
        },
        "blockers": blockers,
        "generation_submitted": False,
        "provider_charge_incurred": False,
        "paid_execution_authorized": False,
        "stripe_live": False,
        "auto_publish": False,
        "customer_delivery_authorized": False,
        "nci_summary": nci,
        "note": (
            "Controlled acceptance package only. Do not execute paid generation "
            "without the exact owner approval phrase and verified staging storage. "
            "Synthetic fixtures must never be represented as generated commercials."
        ),
    }
