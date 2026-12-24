"""Genuine Kling motion path: estimates + hard budget gate (no live spend in unit tests)."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _clear_genuine_motion_spend(monkeypatch):
    """record_genuine_motion_spend mutates process env; isolate every test."""
    monkeypatch.delenv("NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD", raising=False)
    yield
    monkeypatch.delenv("NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD", raising=False)


def test_estimate_line_items_and_rates():
    from app.core.nova.creative_studio.genuine_motion import (
        estimate_genuine_commercial_usd,
        estimate_kling_v3_i2v_usd,
        estimate_lipsync_usd,
    )

    assert estimate_kling_v3_i2v_usd(duration_seconds=5, generate_audio=False) == pytest.approx(0.56)
    assert estimate_lipsync_usd(clip_count=1) == pytest.approx(0.07)
    assert estimate_lipsync_usd(clip_count=6) == pytest.approx(0.42)
    estimate = estimate_genuine_commercial_usd()
    assert estimate["estimated_total_usd"] > 0.56
    assert estimate["billable_without_ceiling"] is False
    assert estimate["models"]["image_to_video"].endswith("v3/pro/image-to-video")
    ids = {row["id"] for row in estimate["line_items"]}
    assert "proof_5s_i2v" in ids
    assert "commercial_30s_i2v_segments" in ids


def test_budget_gate_requires_explicit_ceiling(monkeypatch):
    from app.core.nova.creative_studio.genuine_motion import (
        GenuineMotionBudgetError,
        assert_budget_allows,
        record_genuine_motion_spend,
    )

    monkeypatch.delenv("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD", raising=False)
    with pytest.raises(GenuineMotionBudgetError) as blocked:
        assert_budget_allows(0.68)
    assert blocked.value.code == "GENUINE_MOTION_BUDGET_CEILING_REQUIRED"

    monkeypatch.setenv("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD", "0.50")
    with pytest.raises(GenuineMotionBudgetError) as over:
        assert_budget_allows(0.68)
    assert over.value.code == "GENUINE_MOTION_BUDGET_EXCEEDED"

    monkeypatch.setenv("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD", "5.00")
    ok = assert_budget_allows(0.68)
    assert ok["allowed"] is True
    assert ok["budget_ceiling_usd"] == 5.0

    # Cumulative ceiling: prior spend + new estimate must fit.
    record_genuine_motion_spend(0.68)
    ok2 = assert_budget_allows(4.08, ceiling_usd=5.0)
    assert ok2["projected_cumulative_usd"] == pytest.approx(4.76)
    record_genuine_motion_spend(4.08)
    with pytest.raises(GenuineMotionBudgetError) as cum:
        assert_budget_allows(0.50, ceiling_usd=5.0)
    assert cum.value.code == "GENUINE_MOTION_BUDGET_EXCEEDED"


def test_script_segments_cover_thirty_seconds():
    from app.core.nova.creative_studio.genuine_motion import commercial_script_segments

    script = (
        "Welcome to AMICOR. AMICOR helps everyday business work. "
        "We prepare research and drafts you can review. "
        "See clearer follow-ups and practical software demonstration. "
        "Visit getamicor.com today."
    )
    segments = commercial_script_segments(script, segment_count=6)
    assert len(segments) == 6
    assert segments[0]["duration_seconds"] == 5
    assert segments[-1]["start_seconds"] == 25
    assert "getamicor.com" in segments[-1]["narration"].casefold()


def test_readiness_reports_missing_ceiling_and_live_flags(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "test-key-not-real")
    monkeypatch.delenv("NOVA_CREATIVE_VIDEO_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_KLING_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD", raising=False)
    from app.core.nova.creative_studio.genuine_motion import genuine_motion_readiness

    status = genuine_motion_readiness()
    assert status["fal_key_present"] is True
    assert status["live_ready"] is False
    assert status["billable_allowed"] is False
    assert status["purchases_credits"] is False
    assert "ceiling" in (status.get("blocker") or "").lower() or "LIVE" in (status.get("blocker") or "")


def test_assemble_genuine_proof_dry_run_without_live(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    monkeypatch.setenv("FAL_KEY", "test-key-not-real")
    monkeypatch.setenv("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD", "5.00")
    monkeypatch.delenv("NOVA_CREATIVE_VIDEO_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_KLING_LIVE_ENABLED", raising=False)

    from app.core.nova.creative_studio.service import CreativeStudioService
    from app.core.nova.creative_studio.store import CreativeStudioStore

    svc = CreativeStudioService(CreativeStudioStore())
    project = svc.create_project(
        "owner-genuine",
        {
            "title": "Genuine motion dry run",
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
        },
    )
    result = svc.assemble_genuine_walking_proof(
        "owner-genuine",
        project["id"],
        budget_ceiling_usd=5.0,
        dry_run=True,
    )
    assert result["dry_run"] is True
    assert result["true_ai_motion_synthesis"] is False
    assert result["estimated_usd"] > 0
    assert result["purchases_credits"] is False


def test_assemble_genuine_30s_dry_run_and_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    monkeypatch.setenv("FAL_KEY", "test-key-not-real")
    monkeypatch.setenv("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD", "5.00")
    monkeypatch.delenv("NOVA_CREATIVE_VIDEO_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_KLING_LIVE_ENABLED", raising=False)

    from app.core.nova.creative_studio.service import CreativeStudioError, CreativeStudioService
    from app.core.nova.creative_studio.store import CreativeStudioStore

    svc = CreativeStudioService(CreativeStudioStore())
    project = svc.create_project(
        "owner-genuine-30",
        {
            "title": "Genuine 30s dry run",
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
        },
    )
    # Commercial planning quote is 6*0.56 motion plus 30*0.014 lip sync = 3.78.
    # A $5 ceiling still allows the dry-run estimate path.
    result = svc.assemble_genuine_walking_commercial_30s(
        "owner-genuine-30",
        project["id"],
        budget_ceiling_usd=5.0,
        dry_run=True,
        allow_existing_credits=True,
    )
    assert result["dry_run"] is True
    assert result["segments_planned"] == 6
    assert result["true_ai_motion_synthesis"] is False
    assert result["purchases_credits"] is False
    assert result["estimated_usd"] == pytest.approx(3.78)

    with pytest.raises(CreativeStudioError) as blocked:
        svc.assemble_genuine_walking_commercial_30s(
            "owner-genuine-30",
            project["id"],
            budget_ceiling_usd=1.0,
            dry_run=True,
        )
    assert blocked.value.code == "GENUINE_MOTION_BUDGET_EXCEEDED"
