"""Phase 1–5 regression: production pipeline, photo restore, provider registry."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFilter

from app.core.nova.creative_studio import (
    audio_quality,
    brand_pronunciation,
    image_studio,
    photo_restore,
    production_pipeline,
    provider_registry,
    video_studio,
)
from app.core.nova.creative_studio.flags import creative_guardrails


def _blurry_photo(path: Path) -> None:
    img = Image.new("RGB", (240, 180), (90, 95, 100))
    draw = ImageDraw.Draw(img)
    draw.ellipse((70, 40, 170, 140), fill=(180, 150, 130))
    draw.rectangle((40, 140, 200, 175), fill=(40, 50, 70))
    img = img.filter(ImageFilter.GaussianBlur(radius=2.5))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def test_live_stripe_remains_blocked() -> None:
    guards = creative_guardrails()
    assert guards.get("LIVE_STRIPE_BLOCKED") is True
    assert guards.get("LIVE_STRIPE_CHECKOUT_AVAILABLE") is False
    assert guards.get("FINANCIAL_EXECUTION_ENABLED") is False


def test_audio_quality_detects_repeats_and_cuts() -> None:
    repeats = audio_quality.detect_repeated_words("nova nova nova workspace")
    assert any(d["code"] == "repeated_word_run" for d in repeats)
    cuts = audio_quality.detect_mid_word_cuts(
        [{"word": "AMICOR", "start": 4.8, "end": 5.4}],
        [5.0],
    )
    assert cuts and cuts[0]["code"] == "word_cut_at_scene"


def test_production_pipeline_audio_gate(tmp_path: Path) -> None:
    brand_pronunciation.approve_variant("am_ih_core", approved_by="test")
    job = production_pipeline.create_production_job(
        display_script="Meet AMICOR Nova. Visit getamicor.com today.",
        pronunciation_variant_id="am_ih_core",
        voice_catalog_id="edge_jenny",
        speaking_rate="+8%",
    )
    result = production_pipeline.run_through_audio_gate(job["job_id"], out_dir=tmp_path)
    assert result["status"] in {"awaiting_video_authorization", "failed"}
    assert "voice_generation" in result["checkpoints"]
    assert "audio_quality_validation" in result["checkpoints"]
    # Must never claim production_success before video QC + owner export
    assert result["production_success"] is False
    # Resume from checkpoint
    resumed = production_pipeline.resume_production_job(job["job_id"], out_dir=tmp_path)
    assert resumed["job_id"] == job["job_id"]


def test_export_blocked_without_qc() -> None:
    job = production_pipeline.create_production_job(
        display_script="Hello AMICOR Nova.",
        pronunciation_variant_id="am_ih_core",
    )
    out = production_pipeline.approve_export(job["job_id"])
    assert out["status"] == "failed"
    assert out["error_code"] in {"PREVIEW_REQUIRED", "QC_NOT_PASSED", "FAILED_JOB"}


def test_photo_restore_preserves_original(tmp_path: Path) -> None:
    src = tmp_path / "blurry.jpg"
    _blurry_photo(src)
    result = photo_restore.restore_photograph(src, out_dir=tmp_path / "out", upscale=2)
    assert Path(result["original_preserved_path"]).is_file()
    assert Path(result["restored_path"]).is_file()
    assert Path(result["before_after_path"]).is_file()
    assert result["preservation_guarantees"]["reconstruct_faces"] is False
    assert result["honesty"]["does_not_recover_absent_detail"] is True
    assert result["cost_usd"] == 0.0
    assert result["restored_size"][0] == result["original_size"][0] * 2


def test_photo_colorize_requires_permission(tmp_path: Path) -> None:
    src = tmp_path / "bw.jpg"
    Image.new("L", (100, 80), 120).save(src)
    with pytest.raises(PermissionError):
        photo_restore.restore_photograph(src, out_dir=tmp_path / "out", colorize_bw=True)


def test_image_studio_refuses_paid_without_live() -> None:
    status = image_studio.studio_status()
    assert status["paid_generation_authorized"] is False
    refused = image_studio.request_gated_generation({"capability": "text_to_image"})
    assert refused["accepted"] is False
    assert refused["error_code"] == "IMAGE_PROVIDER_LIVE_DISABLED"


def test_provider_registry_prefers_free_voice() -> None:
    selected = provider_registry.select_engine("voice", prefer_free=True)
    assert selected["selected"]["id"] == "edge_tts"
    report = provider_registry.registry_report()
    assert report["policy"]["no_paid_subscription_without_approval"] is True


def test_video_studio_status_lists_formats() -> None:
    st = video_studio.video_studio_status()
    assert "9:16" in st["formats"]
    assert 30 in st["durations_seconds"]
    assert st["live_stripe_blocked"] is True
    plan = video_studio.production_length_plan(60)
    assert plan["drift_risk"] == "higher"
