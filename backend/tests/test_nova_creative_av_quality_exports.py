"""AV quality gates, templates, platform exports, Growth bridge, recovery.

No paid providers, no Stripe LIVE, no publish.
"""
from __future__ import annotations

from app.core.nova.creative_studio.av_quality import (
    apply_av_gate_to_metadata,
    evaluate_av_timing_and_drift,
    evaluate_caption_alignment,
    evaluate_lip_sync_cues,
    evaluate_motion_and_character,
    evaluate_narration_quality,
    run_av_quality_gate,
)
from app.core.nova.creative_studio.short_real_video_acceptance import (
    prepare_short_real_video_acceptance,
)
from app.core.nova.creative_studio.commercial_templates import (
    list_commercial_templates,
    prepare_commercial_template,
)
from app.core.nova.creative_studio.export import commercial_complete_allowed
from app.core.nova.creative_studio.growth_creative_bridge import build_commercial_brief_from_growth
from app.core.nova.creative_studio.platform_exports import (
    list_platform_export_profiles,
    prepare_platform_export_package,
)
from app.core.nova.creative_studio.project_recovery import plan_project_recovery
from app.core.nova.creative_studio.synthetic_motion_fixture import FIXTURE_KIND


SCRIPT = (
    "AMICOR Nova helps owners run operations with clear oversight and verified progress."
)


def _cues_for(script: str, duration: float = 5.0) -> list[dict]:
    words = script.split()
    step = duration / max(1, len(words))
    cues = []
    t = 0.0
    for word in words:
        cues.append({"start": round(t, 3), "end": round(t + step, 3), "text": word})
        t += step
    return cues


def _pass_meta(**overrides):
    cues = _cues_for(SCRIPT, 5.0)
    n = 48
    # Continuous speech energy with mild variation so lip-sync correlation is defined.
    rms = [0.42 + (0.28 if i % 4 == 0 else 0.08) for i in range(n)]
    mouth = [min(1.0, r * 1.05) for r in rms]
    meta = {
        "pipeline": "presenter_30s",
        "presenter_used": True,
        "presenter": True,
        "lip_sync": True,
        "lip_sync_verified": True,
        "caption_alignment_ok": True,
        "sync_timing_ok": True,
        "commercial_rejection_required": False,
        "render_mode": "local_walking_commercial_30s",
        "quality_state": "OWNER_REVIEW_READY",
        "visual_mode": "provider_motion",
        "illustrated_fallback": False,
        "commercial_slideshow": False,
        "true_ai_motion_synthesis": True,
        "real_motion": True,
        "actor_movement_verified": True,
        "body_motion_verified": True,
        "facial_expression_verified": True,
        "character_appearance_consistent": True,
        "cross_scene_identity_verified": True,
        "license_status": "GREEN",
        "provider_clearance": True,
        "audio_present": True,
        "has_audio": True,
        "duration_seconds": 5.0,
        "caption_cues": cues,
        "mouth_envelope": mouth,
        "rms_envelope": rms,
        "spoken_transcript": SCRIPT,
        "narration_script": SCRIPT,
        "narration": {"engine": "edge-tts", "license": "commercial-cleared", "script": SCRIPT},
        "av_quality_ok": True,
        "commercial_approval_allowed": True,
        "quality_score": 92,
        "quality_score_threshold": 75,
        "quality_score_reject": False,
        "word_cues": cues,
        "word_timestamps_verified": True,
        "word_timing_mode": "provider_word_timestamps",
        "lip_sync_evidence_source": "AUDIO_RMS_FROM_MEDIA",
        "lip_sync_method": "media_rms_mouth_correlation",
        "scene_boundaries_seconds": [0.0, 2.5, 5.0],
        "width": 1280,
        "height": 720,
        "aspect_ratio": "16:9",
        "mobile_download_ready": True,
        "video_codec": "h264",
    }
    meta.update(overrides)
    return meta


def test_caption_alignment_flags_missing_words_and_delay():
    cues = _cues_for(SCRIPT, 5.0)
    ok = evaluate_caption_alignment(script=SCRIPT, caption_cues=cues, audio_duration_seconds=5.0)
    assert ok["ok"] is True

    delayed = [{"start": 1.0, "end": 1.2, "text": w} for w in SCRIPT.split()[:3]]
    bad = evaluate_caption_alignment(script=SCRIPT, caption_cues=delayed, audio_duration_seconds=5.0)
    assert bad["ok"] is False
    assert "AUDIO_CAPTION_START_DELAY" in bad["blockers"] or "CAPTION_MISSING_WORDS" in bad["blockers"]


def test_lip_sync_correlation_and_idle_mouth():
    n = 48
    rms = [0.02 + (0.7 if i % 4 == 0 else 0.03) for i in range(n)]
    mouth = [min(1.0, r * 1.05) for r in rms]
    cues = _cues_for(SCRIPT, 2.0)
    ok = evaluate_lip_sync_cues(mouth_envelope=mouth, rms_envelope=rms, caption_cues=cues)
    assert ok["ok"] is True
    assert ok["correlation"] is not None and ok["correlation"] >= 0.35

    idle = evaluate_lip_sync_cues(
        mouth_envelope=[0.9] * n,
        rms_envelope=[0.02] * n,
        caption_cues=cues,
    )
    assert idle["ok"] is False
    assert "LIP_SYNC_IDLE_MOUTH_OPEN" in idle["blockers"] or "LIP_SYNC_SPEECH_CORRELATION_LOW" in idle["blockers"]


def test_narration_rejects_espeak_and_missing_audio():
    bad = evaluate_narration_quality(script=SCRIPT, engine="espeak-ng", audio_present=True)
    assert "NARRATION_ENGINE_UNNATURAL" in bad["blockers"]
    missing = evaluate_narration_quality(script=SCRIPT, engine="edge-tts", audio_present=False)
    assert "NARRATION_AUDIO_MISSING" in missing["blockers"]


def test_motion_rejects_synthetic_fixture():
    motion = evaluate_motion_and_character(
        metadata={"fixture_kind": FIXTURE_KIND},
        scene_count=6,
    )
    assert motion["ok"] is False
    assert "SYNTHETIC_FIXTURE_NOT_COMMERCIAL" in motion["blockers"]


def test_av_gate_blocks_commercial_approval_on_failure():
    gate = run_av_quality_gate(script=SCRIPT, metadata={}, require_envelopes=False)
    assert gate["ok"] is False
    assert gate["commercial_approval_allowed"] is False
    stamped = apply_av_gate_to_metadata({}, gate)
    assert stamped["av_quality_ok"] is False
    assert stamped["commercial_complete"] is False
    assert commercial_complete_allowed(stamped) is False


def test_boolean_only_lip_sync_metadata_is_not_commercial_proof():
    """Synthetic timing/boolean stamps must never approve a commercial."""
    gate = run_av_quality_gate(
        script=SCRIPT,
        metadata={
            "lip_sync": True,
            "lip_sync_verified": True,
            "audio_present": True,
            "has_audio": True,
            "caption_cues": _cues_for(SCRIPT, 5.0),
            "duration_seconds": 5.0,
            "narration": {"engine": "edge-tts", "license": "commercial-cleared"},
            "real_motion": True,
            "true_ai_motion_synthesis": True,
            "actor_movement_verified": True,
            "body_motion_verified": True,
            "facial_expression_verified": True,
            "character_appearance_consistent": True,
            "sync_timing_ok": True,
            "per_scene_sync": [{"ok": True}, {"ok": True}],
        },
        scene_count=2,
        require_envelopes=False,
    )
    assert gate["commercial_approval_allowed"] is False
    assert gate["lip_sync_evidence_source"] == "SYNTHETIC_TIMING_METADATA"
    assert any("SYNTHETIC" in b or "ENVELOPE" in b for b in gate["blockers"])
    stamped = apply_av_gate_to_metadata({}, gate)
    assert commercial_complete_allowed(stamped) is False


def test_estimated_word_timing_without_media_envelopes_fails_commercial():
    meta = {
        "lip_sync": True,
        "lip_sync_verified": True,
        "word_timestamps_verified": False,
        "word_timing_mode": "estimated_char_weighted",
        "lip_sync_method": "phoneme_viseme_plus_waveform_aligned",
        "pipeline": "presenter_30s",
        "presenter_used": True,
        "presenter": True,
        "av_quality_ok": True,
        "commercial_approval_allowed": True,
        "caption_alignment_ok": True,
        "sync_timing_ok": True,
        "quality_score": 90,
        "quality_score_threshold": 75,
        "license_status": "GREEN",
        "provider_clearance": True,
        "true_ai_motion_synthesis": True,
        "render_mode": "local_walking_commercial_30s",
        "quality_state": "OWNER_REVIEW_READY",
        "narration": {"engine": "edge-tts", "license": "commercial-cleared"},
    }
    assert commercial_complete_allowed(meta) is False


def test_av_gate_passes_with_complete_metadata_and_envelopes():
    meta = _pass_meta()
    gate = run_av_quality_gate(
        script=SCRIPT,
        metadata=meta,
        mouth_envelope=meta["mouth_envelope"],
        rms_envelope=meta["rms_envelope"],
        caption_cues=meta["caption_cues"],
        audio_duration_seconds=5.0,
        spoken_transcript=SCRIPT,
        scene_count=6,
        require_envelopes=True,
    )
    assert gate["ok"] is True
    assert gate["commercial_approval_allowed"] is True
    assert gate["lip_sync_evidence_source"] == "AUDIO_RMS_FROM_MEDIA"
    stamped = apply_av_gate_to_metadata(meta, gate)
    assert commercial_complete_allowed(stamped) is True


def test_synthetic_fixture_never_commercial():
    gate = run_av_quality_gate(
        script=SCRIPT,
        metadata={"fixture_kind": FIXTURE_KIND},
    )
    assert gate["commercial_approval_allowed"] is False
    assert "SYNTHETIC_FIXTURE_NOT_COMMERCIAL" in gate["blockers"]


def test_commercial_templates_cover_required_products():
    listing = list_commercial_templates()
    assert listing["count"] >= 15
    for key in (
        "operations_agent",
        "voiceledger_pro",
        "growth_agent",
        "ai_receptionist",
        "work_and_revenue",
        "nova_today",
        "amicor_delivery",
        "amicor_health",
        "nova_creative_studio",
        "nova_casting",
        "ask_nova",
        "nova_snap",
        "lifesaver",
        "home_hub",
        "farm_app",
    ):
        prepared = prepare_commercial_template(key)
        assert prepared["status"] == "READY_FOR_OWNER_REVIEW"
        assert prepared["paid_generation_authorized"] is False
        assert prepared["av_requirements"]["lip_sync"] is True
        assert prepared["av_requirements"]["scene_wide_sync"] is True
        assert len(prepared["scenes"]) == 6
        assert all(scene.get("voiceover_hint") for scene in prepared["scenes"])
    for catalog_id in ("nova-creative-studio", "work-revenue", "amicor-health"):
        from app.core.nova.creative_studio.commercial_templates import (
            prepare_commercial_template_for_catalog,
        )

        mapped = prepare_commercial_template_for_catalog(catalog_id)
        assert mapped["status"] == "READY_FOR_OWNER_REVIEW"
        assert mapped["catalog_product_id"] == catalog_id


def test_quality_score_rejects_below_threshold():
    from app.core.nova.creative_studio.av_quality import score_commercial_quality

    low = score_commercial_quality(
        captions={"ok": False, "blockers": ["CAPTION_CUES_MISSING"]},
        lip_sync={"ok": False, "correlation": 0.1},
        narration={"ok": False},
        motion={"ok": False},
        timing={"ok": False, "mean_abs_lag_seconds": 0.5},
        threshold=75,
    )
    assert low["reject"] is True
    assert "QUALITY_SCORE_BELOW_THRESHOLD" in low["blockers"]
    high = score_commercial_quality(
        captions={"ok": True, "blockers": []},
        lip_sync={"ok": True, "correlation": 0.9},
        narration={"ok": True},
        motion={"ok": True},
        timing={"ok": True, "mean_abs_lag_seconds": 0.02},
        threshold=75,
    )
    assert high["reject"] is False
    assert high["score"] >= 75


def test_scene_sync_windows_reject_missing_mid_scene_energy():
    cues = _cues_for(SCRIPT, 5.0)
    n = 48
    # Energy only in first half; second scene window should fail.
    rms = [0.55 if i < 24 else 0.02 for i in range(n)]
    mouth = [min(1.0, r * 1.05) for r in rms]
    drift = evaluate_av_timing_and_drift(
        caption_cues=cues,
        rms_envelope=rms,
        mouth_envelope=mouth,
        fps=24,
        audio_duration_seconds=5.0,
        scene_boundaries=[0.0, 2.5, 5.0],
        max_word_lag_seconds=0.28,
        max_mean_abs_lag_seconds=0.18,
    )
    assert drift["ok"] is False
    assert any("SCENE_" in b for b in drift["blockers"])
    assert drift["scene_sync_windows"]


def test_measurable_timing_and_drift_rejects_large_lag():
    cues = _cues_for(SCRIPT, 5.0)
    n = 48
    # Speech energy delayed ~0.5s vs captions → should reject.
    rms = [0.02] * 12 + [0.7 if i % 3 == 0 else 0.2 for i in range(n - 12)]
    mouth = [min(1.0, r * 1.05) for r in rms]
    drift = evaluate_av_timing_and_drift(
        caption_cues=cues,
        rms_envelope=rms,
        mouth_envelope=mouth,
        fps=24,
        audio_duration_seconds=5.0,
        scene_boundaries=[0.0, 2.5, 5.0],
        max_word_lag_seconds=0.15,
        max_mean_abs_lag_seconds=0.10,
    )
    assert drift["commercial_rejection_required"] is True
    assert drift["ok"] is False
    assert drift["mean_abs_lag_seconds"] is not None


def test_short_real_video_acceptance_exposes_exact_pricing():
    from decimal import Decimal
    from unittest.mock import patch

    def adapter(cap: Decimal):
        return {
            "checked_cost_usd": "0.35",
            "currency": "USD",
            "network_contacted": False,
            "unit": "second",
            "unit_price": "0.07",
            "endpoint_id": "fal-ai/kling-video/v1/standard/image-to-video",
        }

    with patch("app.core.nova.creative_studio.private_object_storage.enabled", return_value=True), patch(
        "app.core.nova.creative_studio.private_object_storage.verify_bucket_ready",
        return_value=None,
    ):
        package = prepare_short_real_video_acceptance(quote_adapter=adapter)
    assert package["mode"] == "SHORT_REAL_VIDEO_ACCEPTANCE_PREPARE"
    assert package["status"] == "READY_FOR_OWNER_COST_APPROVAL"
    pricing = package["exact_provider_pricing"]
    assert pricing["endpoint_id"].startswith("fal-ai/kling")
    assert pricing["unit_price_usd"] == "0.07"
    assert pricing["checked_cost_usd"] == "0.35"
    assert pricing["max_cost_usd"] == "1.00"
    assert package["paid_execution_authorized"] is False
    assert package["full_30s_authorized"] is False
    assert "Approve one five-second" in package["generation_cost_estimate"]["approval_phrase_required"]


def test_platform_exports_cover_all_channels_and_block_on_av_failure():
    profiles = list_platform_export_profiles()
    for name in ("website", "facebook", "instagram", "tiktok", "youtube"):
        assert name in profiles["platforms"]
    blocked = prepare_platform_export_package(av_quality_ok=False)
    assert blocked["status"] == "BLOCKED"
    assert "AV_QUALITY_GATE_FAILED" in blocked["blockers"]
    ready = prepare_platform_export_package(
        source_metadata={"commercial_approval_allowed": True, "av_quality_ok": True},
        av_quality_ok=True,
    )
    assert ready["status"] == "READY_FOR_OWNER_EXPORT"
    assert len(ready["exports"]) == 5
    assert all(row["publish_authorized"] is False for row in ready["exports"])


def test_growth_creative_bridge_requires_owner_approval():
    blocked = build_commercial_brief_from_growth(
        growth_package={"seo_recommendations": [{"title": "Fix title tags"}]},
        owner_approved=False,
    )
    assert blocked["status"] == "BLOCKED"
    assert "GROWTH_OWNER_APPROVAL_REQUIRED" in blocked["blockers"]

    ready = build_commercial_brief_from_growth(
        growth_package={
            "owner_approved": True,
            "site_url": "https://getamicor.com",
            "seo_recommendations": [{"title": "Clarify CTA"}, {"title": "Speed up LCP"}],
            "article_briefs": [{"title": "How AMICOR audits websites"}],
            "marketing_calendar": [{"day": 1, "task": "Publish audit landing"}],
        },
        owner_approved=True,
    )
    assert ready["status"] == "READY_FOR_CREATIVE_REVIEW"
    assert ready["brief"]["paid_generation_authorized"] is False
    assert ready["nci_summary"]["paid_execution_authorized"] is False


def test_project_recovery_never_authorizes_provider_repost():
    plan = plan_project_recovery(
        jobs=[{"id": "j1", "kind": "first_shot_video", "status": "INTERRUPTED"}],
        assets=[{"url": "private-studio-s3://owner/proj/a.mp4"}],
    )
    assert plan["provider_repost_authorized"] is False
    assert plan["paid_execution_authorized"] is False
    assert plan["recoverable_jobs"][0]["provider_repost_authorized"] is False
    assert plan["private_assets_present"] is True
