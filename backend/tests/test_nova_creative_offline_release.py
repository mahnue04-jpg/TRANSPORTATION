"""Offline release preparation records the five-second acceptance and spends nothing."""

from __future__ import annotations

from pathlib import Path

from app.core.nova.creative_studio.natural_performance import (
    APPROVED_FIVE_SECOND_CHECKSUM,
    current_acceptance_record,
    offline_release_preparation,
    thirty_second_generation_allowed,
)
from app.core.nova.creative_studio.studio_checkout import checkout_readiness
from app.core.nova.creative_studio.walking_presenter import synthesize_female_narration


def test_five_second_acceptance_does_not_approve_the_full_length_commercial():
    record = current_acceptance_record()
    assert record["five_second_walking_talking_accepted"] is True
    assert record["five_second_checksum_sha256"] == APPROVED_FIVE_SECOND_CHECKSUM
    assert record["five_second_observed_cost_usd"] == 0.63
    assert record["five_second_reported_balance_usd"] == 2.4763684
    assert record["owner_visual_review"] == "failed"
    assert record["commercial_approved"] is False
    assert record["full_length_commercial_accepted"] is False
    assert record["publish_ready"] is False
    assert thirty_second_generation_allowed(record) is False
    assert record["rejected_commercial"]["checksum_sha256"] != APPROVED_FIVE_SECOND_CHECKSUM


def test_offline_release_preparation_stays_local_and_unpaid():
    prepared = offline_release_preparation()
    assert prepared["durations_seconds"] == [15, 30, 60]
    assert prepared["preview_only"] is True
    assert prepared["paid_generation"] is False
    assert prepared["full_length_commercial_accepted"] is False
    assert prepared["dialogue"]["plan"]["turns_ok"] is True
    assert prepared["dialogue"]["voices"]["separate_voices"] is True
    assert prepared["soundtrack"]["commercial_bed_cleared"] is False
    assert prepared["stripe"]["live_checkout_available"] is False
    assert prepared["stripe"]["distinction"] in {"actual_stripe_test", "local_simulation_only"}
    assert prepared["customer_price_usd"] == 49.0
    readiness = checkout_readiness()
    if readiness["real_test_checkout_available"]:
        assert prepared["stripe"]["distinction"] == "actual_stripe_test"
    else:
        assert prepared["stripe"]["distinction"] == "local_simulation_only"


def test_deterministic_narration_does_not_call_network_speech(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.core.nova.creative_studio.local_voice.piper_bin",
        lambda: Path("/missing/piper"),
    )
    called = {"edge": False}

    def _no_edge(*_args, **_kwargs):
        called["edge"] = True
        raise AssertionError("edge-tts must not run")

    monkeypatch.setattr("edge_tts.Communicate", _no_edge, raising=False)
    result = synthesize_female_narration(
        "Welcome to AMICOR.",
        tmp_path / "narration.wav",
    )
    assert called["edge"] is False
    assert result["engine"] == "pytest-local-tone"
    assert result["paid_provider_charges"] is False
    assert Path(result["wav_path"]).is_file()
    assert "AMICOR" in result["caption_script"]
    assert "Ah-mih-kor" in result["spoken_script"]
