"""Acceptance regressions: script alignment, sync prep, photo strength, image local ops."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.core.nova.creative_studio import (
    image_studio,
    phoneme_approx,
    photo_restore,
    production_acceptance,
    script_alignment,
    sync_proof_package,
)
from app.core.nova.creative_studio.flags import creative_guardrails
from app.core.nova.creative_studio.voice_engine import recovered_default_profile, save_voice_profile


def test_jenny_plus8_profile_preserved() -> None:
    p = recovered_default_profile()
    assert p.voice_catalog_id == "edge_jenny"
    assert p.speaking_rate == "+8%"
    saved = save_voice_profile(p)
    assert saved["profile_id"] == "recovered_jenny_plus8"


def test_script_alignment_never_auto_approves_without_owner() -> None:
    # Even a clean normalized transcript cannot auto-approve listening quality.
    ok = script_alignment.verify_script_words(
        display_script="Meet AMICOR Nova today at getamicor.com",
        spoken_transcript="Meet AM ih core Nova today at get AM ih core dot com",
        source="tts_input",
    )
    assert ok["passed"] is False
    assert ok["coverage_is_not_acceptance"] is True
    assert "false_positive_warning" in ok
    bad = script_alignment.verify_script_words(
        display_script="Meet AMICOR Nova workspace freight growth",
        spoken_transcript="Meet Meet Meet Nova",
        source="vosk_asr",
    )
    assert bad["passed"] is False
    assert bad["cannot_approve_from_coverage_alone"] is True


def test_ah_mih_kor_rejected() -> None:
    from app.core.nova.creative_studio import brand_pronunciation

    assert brand_pronunciation.is_rejected_variant("ah_mih_kor") is True
    with pytest.raises(PermissionError):
        brand_pronunciation.approve_variant("ah_mih_kor")


def test_sync_proof_package_does_not_submit(tmp_path: Path) -> None:
    pkg = sync_proof_package.prepare_sync_proof_packages(
        out_dir=tmp_path,
        pronunciation_variant_id="am_ih_core",
    )
    assert pkg["paid_submit"] is False
    assert pkg["full_commercial_blocked"] is True
    assert all(not p["authorized_to_submit"] for p in pkg["proofs"])
    assert pkg["proofs"][0]["estimated_usd"] == 0.014
    assert pkg["proofs"][1]["estimated_usd"] == 0.574


def test_phoneme_eval_honesty() -> None:
    ev = phoneme_approx.lipsync_engine_evaluation()
    assert ev["policy"]["no_paid_submit_without_owner_approval"] is True
    assert ev["kling"]["acceptable_for_continuous_walk_talk"] is False
    approx = phoneme_approx.approximate_phonemes("AMICOR Nova")
    assert approx["suitable_as_lipsync_proof"] is False


def test_photo_restore_strength_and_export(tmp_path: Path) -> None:
    src = tmp_path / "d.jpg"
    Image.new("RGB", (120, 90), (80, 70, 60)).save(src)
    result = photo_restore.restore_photograph(src, out_dir=tmp_path / "o", strength=0.8, upscale=2)
    assert result["strength"] == 0.8
    assert result["honesty"]["ai_inferred_reconstruction"] is False
    assert result["proportion_preserved"] is True
    assert Path(result["export_zip_path"]).is_file()


def test_image_studio_local_ops(tmp_path: Path) -> None:
    src = tmp_path / "w.png"
    img = Image.new("RGB", (200, 150), (255, 255, 255))
    ImageDraw.Draw(img).rectangle((60, 40, 140, 110), fill=(20, 40, 60))
    img.save(src)
    rep = image_studio.local_background_replace(src, out_dir=tmp_path)
    assert Path(rep["output_path"]).is_file()
    exp = image_studio.local_image_expand(src, out_dir=tmp_path, pad_px=20)
    assert Path(exp["output_path"]).is_file()
    assert exp["honesty"].startswith("Canvas padding")
    caps = image_studio.capability_matrix_for_ui()
    assert caps["gated_paid_provider"]
    assert caps["local_available_now"]


def test_enterprise_bridge_keeps_live_off() -> None:
    payload = production_acceptance.enterprise_dashboard_payload()
    assert payload["live_payments_enabled"] is False
    assert creative_guardrails()["LIVE_STRIPE_BLOCKED"] is True
    assert payload["customer_isolation"]["postgres_backed_jobs"] is True
