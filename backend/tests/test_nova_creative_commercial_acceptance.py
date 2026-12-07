"""Controlled commercial acceptance package tests.

No provider network, no Stripe LIVE, no paid generation, no publish.
"""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from app.core.nova.creative_studio.commercial_acceptance import (
    evaluate_media_quality,
    evaluate_private_storage,
    evaluate_protected_delivery,
    prepare_generation_acceptance,
)
from app.core.nova.creative_studio.commercial_production_prepare import DEFAULT_MAX_ONE_SHOT_COST_USD


def _scene(index=1, visual_prompt="Two actors walk beside a canoe", duration_seconds=5):
    return SimpleNamespace(
        index=index,
        visual_prompt=visual_prompt,
        description="",
        duration_seconds=duration_seconds,
    )


def _image(path, *, scene_index=1, asset_id="img-1"):
    return SimpleNamespace(
        id=asset_id,
        kind="image",
        status="GENERATED",
        url=str(path),
        metadata={"scene_index": scene_index},
    )


def _verified_adapter(checked="0.35"):
    def adapter(cap: Decimal):
        assert cap <= DEFAULT_MAX_ONE_SHOT_COST_USD
        return {
            "checked_cost_usd": checked,
            "currency": "USD",
            "network_contacted": False,
            "unit": "second",
            "unit_price": "0.07",
            "endpoint_id": "fal-ai/kling-video/v1/standard/image-to-video",
        }

    return adapter


_ACCEPTANCE_SCRIPT = (
    "AMICOR Nova helps owners run operations with clear oversight and verified progress."
)


def _quality_meta(**overrides):
    words = _ACCEPTANCE_SCRIPT.split()
    step = 5.0 / max(1, len(words))
    cues = []
    t = 0.0
    for word in words:
        cues.append({"start": round(t, 3), "end": round(t + step, 3), "text": word})
        t += step
    n = 48
    rms = [0.42 + (0.28 if i % 4 == 0 else 0.08) for i in range(n)]
    mouth = [min(1.0, r * 1.05) for r in rms]
    meta = {
        "actor_movement_verified": True,
        "body_motion_verified": True,
        "real_motion": True,
        "lip_sync": True,
        "lip_sync_verified": True,
        "lip_sync_evidence_source": "AUDIO_RMS_FROM_MEDIA",
        "lip_sync_method": "media_rms_mouth_correlation",
        "word_timestamps_verified": True,
        "word_timing_mode": "provider_word_timestamps",
        "facial_expression_verified": True,
        "character_appearance_consistent": True,
        "cross_scene_identity_verified": True,
        "captions_burned_in": True,
        "caption_alignment_ok": True,
        "sync_timing_ok": True,
        "commercial_rejection_required": False,
        "quality_score": 88,
        "quality_score_threshold": 75,
        "quality_score_reject": False,
        "av_quality_ok": True,
        "commercial_approval_allowed": True,
        "caption_cues": cues,
        "word_cues": cues,
        "mouth_envelope": mouth,
        "rms_envelope": rms,
        "duration_seconds": 5.0,
        "audio_present": True,
        "has_audio": True,
        "spoken_transcript": _ACCEPTANCE_SCRIPT,
        "narration_script": _ACCEPTANCE_SCRIPT,
        "mobile_download_ready": True,
        "iphone_playback_verified": True,
        "publish_ready": False,
        "quality_state": "OWNER_REVIEW_READY",
        "pipeline": "presenter_30s",
        "presenter_used": True,
        "presenter": True,
        "license_status": "GREEN",
        "provider_clearance": True,
        "true_ai_motion_synthesis": True,
        "commercial_slideshow": False,
        "illustrated_fallback": False,
        "visual_mode": "provider_motion",
        "render_mode": "local_walking_commercial_30s",
        "narration": {
            "engine": "edge-tts",
            "license": "commercial-cleared",
            "script": _ACCEPTANCE_SCRIPT,
        },
        "scene_count": 1,
    }
    meta.update(overrides)
    return meta


def test_private_storage_disabled_blocks_acceptance():
    with patch("app.core.nova.creative_studio.private_object_storage.enabled", return_value=False):
        status = evaluate_private_storage(require_enabled=True)
    assert status["enabled"] is False
    assert status["ready"] is False
    assert "PRIVATE_STORAGE_DISABLED" in status["blockers"]


def test_private_storage_enabled_and_reachable():
    with patch("app.core.nova.creative_studio.private_object_storage.enabled", return_value=True), patch(
        "app.core.nova.creative_studio.private_object_storage.verify_bucket_ready",
        return_value=None,
    ):
        status = evaluate_private_storage()
    assert status["ready"] is True
    assert status["reachable"] is True
    assert status["blockers"] == []


def test_protected_delivery_requires_checksum_and_private_ref():
    result = evaluate_protected_delivery(
        asset_metadata={"publish_ready": False},
        private_ref=None,
        owner_id=None,
        project_id=None,
        sha256=None,
    )
    assert result["ready"] is False
    assert "PRIVATE_ASSET_REF_REQUIRED" in result["blockers"]
    assert "OWNER_PROJECT_SCOPE_REQUIRED" in result["blockers"]
    assert "CHECKSUM_REQUIRED" in result["blockers"]
    assert result["protected_playback"]["bearer_token_from_url_forbidden"] is True
    assert result["secure_downloads"]["query_token_forbidden"] is True


def test_protected_delivery_verifies_private_object():
    sha = "a" * 64
    with patch(
        "app.core.nova.creative_studio.private_object_storage.object_exists",
        return_value=True,
    ) as exists:
        result = evaluate_protected_delivery(
            asset_metadata={"publish_ready": False},
            private_ref="private-studio-s3://owner-1/proj-1/imported_video_demo.mp4",
            owner_id="owner-1",
            project_id="proj-1",
            sha256=sha,
        )
    exists.assert_called_once()
    assert result["private_object_verified"] is True
    assert result["ready"] is True
    assert result["blockers"] == []


def test_media_quality_requires_movement_lip_captions_mobile():
    blocked = evaluate_media_quality(local_mp4=None, asset_metadata={})
    assert blocked["ready"] is False
    assert "ACTOR_MOVEMENT_UNVERIFIED" in blocked["blockers"]
    assert "LIP_SYNC_UNVERIFIED" in blocked["blockers"]
    assert "CAPTIONS_UNVERIFIED" in blocked["blockers"]
    assert "MOBILE_PLAYBACK_UNVERIFIED" in blocked["blockers"]
    assert blocked["commercial_approval_allowed"] is False

    ok = evaluate_media_quality(local_mp4=None, asset_metadata=_quality_meta())
    assert ok["actor_movement_verified"] is True
    assert ok["lip_sync_verified"] is True
    assert ok["captions_verified"] is True
    assert ok["mobile_playback_verified"] is True
    assert ok["av_quality_ok"] is True
    assert ok["ready"] is True


def test_media_quality_blocks_approval_when_av_gate_fails():
    meta = _quality_meta(lip_sync=False, lip_sync_verified=False, facial_expression_verified=False)
    result = evaluate_media_quality(local_mp4=None, asset_metadata=meta)
    assert result["ready"] is False
    assert result["commercial_approval_allowed"] is False
    assert result["commercial_complete_allowed"] is False


def test_acceptance_package_never_executes_paid_generation(tmp_path):
    picture = tmp_path / "first-scene.png"
    picture.write_bytes(b"saved-image-fixture")
    sha = "b" * 64
    with patch("app.core.nova.creative_studio.private_object_storage.enabled", return_value=True), patch(
        "app.core.nova.creative_studio.private_object_storage.verify_bucket_ready",
        return_value=None,
    ), patch(
        "app.core.nova.creative_studio.private_object_storage.object_exists",
        return_value=True,
    ):
        package = prepare_generation_acceptance(
            scenes=[_scene()],
            assets=[_image(picture)],
            provider_status=SimpleNamespace(status="AVAILABLE"),
            budget_confirmed=True,
            media_resolver=lambda url: url,
            quote_adapter=_verified_adapter(),
            asset_metadata=_quality_meta(),
            private_ref="private-studio-s3://owner-1/proj-1/imported_video_demo.mp4",
            owner_id="owner-1",
            project_id="proj-1",
            sha256=sha,
        )
    assert package["mode"] == "CONTROLLED_ACCEPTANCE_PREPARE"
    assert package["status"] == "READY_FOR_OWNER_COST_APPROVAL"
    assert package["generation_submitted"] is False
    assert package["provider_charge_incurred"] is False
    assert package["paid_execution_authorized"] is False
    assert package["stripe_live"] is False
    assert package["auto_publish"] is False
    estimate = package["generation_cost_estimate"]
    assert estimate["verified"] is True
    assert estimate["checked_cost_usd"] == "0.35"
    assert estimate["max_cost_usd"] == "1.00"
    assert estimate["owner_approval_required"] is True
    assert estimate["paid_execution_authorized"] is False
    assert "Approve one five-second" in estimate["approval_phrase_required"]
    assert package["nci_summary"]["paid_execution_authorized"] is False
    assert package["nci_summary"]["generation_submitted"] is False
    assert package["nci_summary"]["verification"] == "unverified"


def test_acceptance_blocks_without_storage_even_with_quote(tmp_path):
    picture = tmp_path / "first-scene.png"
    picture.write_bytes(b"saved-image-fixture")
    with patch("app.core.nova.creative_studio.private_object_storage.enabled", return_value=False):
        package = prepare_generation_acceptance(
            scenes=[_scene()],
            assets=[_image(picture)],
            provider_status=SimpleNamespace(status="AVAILABLE"),
            budget_confirmed=True,
            media_resolver=lambda url: url,
            quote_adapter=_verified_adapter(),
            asset_metadata=_quality_meta(),
        )
    assert package["status"] == "BLOCKED"
    assert "PRIVATE_STORAGE_DISABLED" in package["blockers"]
    assert package["generation_submitted"] is False
    assert package["paid_execution_authorized"] is False
