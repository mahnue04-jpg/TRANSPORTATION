"""AMICOR 30s commercial prepare package tests. No paid generation."""
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

from app.core.nova.creative_studio.amicor_commercial_30s import (
    AMICOR_SCENES,
    TARGET_SECONDS,
    amicor_storyboard,
    prepare_amicor_commercial_30s,
    quote_30s_commercial_cost,
    render_offline_scene_fixture,
)
from app.core.nova.creative_studio.commercial_production_prepare import DEFAULT_MAX_ONE_SHOT_COST_USD
from app.core.nova.creative_studio.synthetic_motion_fixture import FIXTURE_KIND


def _adapter(checked="0.35"):
    def adapter(cap: Decimal):
        assert cap <= DEFAULT_MAX_ONE_SHOT_COST_USD
        return {
            "checked_cost_usd": checked,
            "currency": "USD",
            "network_contacted": False,
        }

    return adapter


def test_storyboard_is_complete_thirty_second_amicor_spec():
    board = amicor_storyboard()
    assert board["duration_seconds"] == TARGET_SECONDS
    assert board["shot_count"] == 6
    assert len(board["scenes"]) == 6
    assert board["paid_generation_authorized"] is False
    assert "getamicor.com" in board["narration_full"]
    assert sum(s["duration_seconds"] for s in AMICOR_SCENES) == 30
    assert all(s["voiceover_text"] for s in AMICOR_SCENES)


def test_thirty_second_cost_verifies_under_ceiling():
    quote = quote_30s_commercial_cost(quote_adapter=_adapter())
    assert quote["verified"] is True
    assert quote["checked_cost_usd"] == "2.10"  # 6 × 0.35
    assert quote["max_cost_usd"] == "8.00"
    assert quote["paid_execution_authorized"] is False
    assert "thirty-second" in quote["approval_phrase_required"]

    over = quote_30s_commercial_cost(quote_adapter=_adapter(checked="1.50"))
    assert over["verified"] is False
    assert any("UNVERIFIED" in b or "QUOTE_EXCEEDS" in b for b in over["blockers"])


def test_prepare_package_ready_with_storage_and_quote(tmp_path):
    with patch("app.core.nova.creative_studio.private_object_storage.enabled", return_value=True), patch(
        "app.core.nova.creative_studio.private_object_storage.verify_bucket_ready",
        return_value=None,
    ):
        package = prepare_amicor_commercial_30s(
            owner_id="owner-a",
            project_id="proj-1",
            quote_adapter=_adapter(),
            include_offline_fixture_dir=tmp_path / "fixtures",
        )
    assert package["mode"] == "AMICOR_COMMERCIAL_30S_PREPARE"
    assert package["status"] == "READY_FOR_OWNER_COST_APPROVAL"
    assert package["generation_submitted"] is False
    assert package["stripe_live"] is False
    assert len(package["scene_specifications"]) == 6
    assert package["cost_estimate"]["checked_cost_usd"] == "2.10"
    assert package["profitability"]["proposed_customer_price_usd"] == "149.00"
    assert package["profitability"]["estimated_provider_cost_usd"] == "2.10"
    assert package["profitability"]["gross_margin_vs_proposed_usd"] == "146.90"
    assert any(a["id"] == "thirty_second_cost_approval" for a in package["owner_approvals"]["approvals_required"])
    assert package["deployment_rollback"]["production_deploy_authorized"] is False
    fixture = package["offline_synthetic_fixture"]
    assert fixture["fixture_kind"] == FIXTURE_KIND
    assert fixture["represented_as_commercial"] is False
    assert fixture["commercial_approval_allowed"] is False
    assert Path(fixture["path"]).is_file()
    assert package["synthetic_fixture_is_not_commercial"] is True
    assert package["commercial_approval_allowed"] is False
    assert package["av_quality_gate"]["commercial_approval_allowed"] is False
    assert package["commercial_templates"]["count"] >= 15
    assert len(package["platform_exports"]["exports"]) == 5
    assert package["requires_short_acceptance_before_full_30s"] is True
    short = package["short_real_video_acceptance"]
    assert short["mode"] == "SHORT_REAL_VIDEO_ACCEPTANCE_PREPARE"
    assert short["exact_provider_pricing"]["checked_cost_usd"] == "0.35"
    assert short["paid_execution_authorized"] is False
    assert package["nci_summary"]["paid_execution_authorized"] is False
    assert package["narration"]["natural_speech_required"] is True


def test_prepare_blocks_without_storage_or_quote():
    with patch("app.core.nova.creative_studio.private_object_storage.enabled", return_value=False):
        package = prepare_amicor_commercial_30s(quote_adapter=_adapter())
    assert package["status"] == "BLOCKED"
    assert "PRIVATE_STORAGE_DISABLED" in package["blockers"]
    assert package["paid_execution_authorized"] is False

    blocked = prepare_amicor_commercial_30s()
    assert blocked["cost_estimate"]["verified"] is False
    assert blocked["generation_submitted"] is False


@pytest.mark.skipif(
    __import__("shutil").which("ffmpeg") is None,
    reason="ffmpeg required",
)
def test_offline_scene_fixture_is_not_paid(tmp_path):
    result = render_offline_scene_fixture(tmp_path, scene_index=3)
    assert result["paid_provider_render"] is False
    assert result["scene_index"] == 3
    assert Path(result["path"]).is_file()
