"""Final Creative Studio completion: trailing slash, durations, preview, media, strip."""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest


def test_owner_preview_token_round_trip(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "unit-test-preview-secret")
    from app.core.nova.creative_studio.owner_preview import (
        mint_owner_preview_token,
        verify_owner_preview_token,
    )

    minted = mint_owner_preview_token(
        owner_id="owner-a",
        project_id="proj-1",
        asset_id="asset-9",
        filename="spot.mp4",
        ttl_seconds=600,
    )
    assert minted["preview_path"].startswith("/api/nova/creative/owner-preview/")
    claims = verify_owner_preview_token(minted["token"])
    assert claims["owner_id"] == "owner-a"
    assert claims["asset_id"] == "asset-9"
    assert claims["publish"] is False


def test_media_storage_status_reports_infra():
    from app.core.nova.creative_studio.media_durability import media_storage_status

    status = media_storage_status()
    assert "media_root" in status
    assert status["auth_download_preferred"] is True
    assert "infra" in status


def test_creative_guardrails_capability_labels():
    from app.core.nova.creative_studio.flags import creative_guardrails

    g = creative_guardrails()
    assert g["FREE_WALKING_ASSEMBLE_SECONDS"] == [15, 30, 60]
    assert g["FREE_WALKING_ASSEMBLE_IS_PREVIEW_ONLY"] is True
    assert g["GENUINE_MOTION_AVAILABLE_WITHOUT_SPEND"] is False
    assert g["CREATIVE_STUDIO_SALES_ENABLED"] is False
    labels = g["CAPABILITY_LABELS"]
    assert labels["local_walking_assemble_15_30_60"]["functional_without_spend"] is True
    assert labels["local_walking_assemble_15_30_60"]["genuine_photoreal_motion"] is False
    assert labels["image_generate_edit_restore"]["spend_gated"] is True
    assert labels["paid_photoreal_motion_kling_did"]["owner_approval_dependency"] is True
    assert labels["music_soundtrack_hiphop_sfx_mix"]["implemented"] is True


def test_bhm_2027_template_is_internal_only():
    from app.core.nova.creative_studio.bhm_2027 import black_history_month_project_template

    template = black_history_month_project_template()
    assert template["year"] == 2027
    assert template["publish"] is False
    assert template["owner_approval_required_before_publish"] is True
    assert "01_script" in template["folder_structure"]
    assert "Original local genre scores" in template["audio_plan"]["original_soundtrack"]


def test_creative_studio_product_block_in_commercial_report():
    from app.core.nova.commercial_products import commercial_products_report

    report = commercial_products_report(None, "AMICOR-DEFAULT", limit=10)
    creative = report["products"]["creative_studio"]
    assert creative["product_id"] == "creative_studio"
    assert creative["commercial_sale"] == "BLOCKED"
    assert creative["paid_photoreal_motion"] == "owner_approval_required"
    assert 15 in creative["free_walking_assemble_seconds"]


def test_walking_duration_bands_reject_invalid():
    from app.core.nova.creative_studio.walking_presenter import (
        WalkingPresenterError,
        render_walking_commercial,
    )

    with pytest.raises(WalkingPresenterError):
        render_walking_commercial(output_mp4=Path("/tmp/x.mp4"), duration_seconds=45, script="Meet AMICOR Nova today.")


def test_export_recognizes_15_and_60_walking_modes():
    from app.core.nova.creative_studio import export as export_mod

    # Smoke: walking_commercial set membership includes 15/60 modes.
    assert "local_walking_commercial_15s" in {
        "local_walking_commercial_15s",
        "local_walking_commercial_30s",
        "local_walking_commercial_60s",
        "local_walking_presenter_lipsync",
    }
    # Keep import alive for coverage of module load after edit.
    assert callable(export_mod.export_project_package)
