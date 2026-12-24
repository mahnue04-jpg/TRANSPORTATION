"""Offline release batch stays unpaid and does not approve a full-length commercial."""

from __future__ import annotations

from pathlib import Path

from app.core.nova.creative_studio.commercial_rights import customer_delivery_rights
from app.core.nova.creative_studio.offline_release import (
    compose_original_instrumental,
    full_length_production_plan,
    narration_only_delivery_rights,
    offline_release_batch,
    original_instrumental_rights,
    piper_release_review,
    stripe_test_presence,
)
from app.core.nova.creative_studio.soundtrack import mix_narration_with_ducked_bed, write_synthetic_tone_wav


CLEARED_NARRATION = {
    "engine": "piper-local",
    "license": "commercial-cleared",
    "voice_license": "public-domain",
}


def test_narration_only_delivery_requires_explicit_gate_and_cleared_voice():
    blocked = narration_only_delivery_rights({
        "narration": {"engine": "edge-tts", "license": "AMBER"},
        "audio_mode": "narration_only",
        "soundtrack_source": "none",
    })
    assert blocked["allowed"] is False
    missing_mode = customer_delivery_rights({"narration": CLEARED_NARRATION})
    assert missing_mode["allowed"] is False
    cleared = customer_delivery_rights({
        "narration": CLEARED_NARRATION,
        "audio_mode": "narration_only",
        "soundtrack_source": "none",
    })
    assert cleared["allowed"] is True
    assert cleared["audio_mode"] == "narration_only"
    with_bed = narration_only_delivery_rights({
        "narration": CLEARED_NARRATION,
        "audio_mode": "narration_only",
        "soundtrack_source": "synthetic_test",
    })
    assert with_bed["allowed"] is False


def test_original_instrumental_is_documented_and_test_tones_stay_uncleared(tmp_path):
    score = compose_original_instrumental(tmp_path / "amicor-original.wav", seconds=2.0)
    assert score["synthetic_test_tone"] is False
    assert score["third_party_samples"] is False
    assert original_instrumental_rights(score)["status"] == "GREEN"
    tone = write_synthetic_tone_wav(tmp_path / "tone.wav", seconds=1.0, frequency=196.0)
    assert tone.is_file()
    assert original_instrumental_rights({
        "score_id": "synthetic_test",
        "synthetic_test_tone": True,
        "commercial_use": True,
    })["status"] == "RED"
    narration = tmp_path / "narration.wav"
    write_synthetic_tone_wav(narration, seconds=1.0, frequency=220.0)
    mixed = mix_narration_with_ducked_bed(
        narration_wav=narration,
        output_wav=tmp_path / "mix.wav",
        bed_source="amicor_original",
        bed_wav=tmp_path / "amicor-original.wav",
    )
    assert mixed["soundtrack_rights"] == "RED"
    assert mixed["publication_blocked"] is True


def test_piper_review_separates_output_rights_from_bundle_redistribution():
    review = piper_release_review()
    assert review["engine_license"] == "MIT"
    assert review["engine_bundle_redistribution_cleared"] is False
    assert review["owner_consent_workflow_retained"] is True
    assert review["paid_api"] is False
    assert {row["id"] for row in review["voices"]} == {"en_US-ljspeech-medium", "en_US-norman-medium"}


def test_stripe_presence_never_returns_secret_values():
    presence = stripe_test_presence()
    blob = str(presence)
    assert "sk_" + "test_" not in blob
    assert "sk_" + "live_" not in blob
    assert presence["values_returned"] is False
    assert presence["live_checkout_available"] is False
    assert presence["isolated_test_verification"]["simulation_is_not_stripe_test"] is True


def test_full_length_quotes_include_a_lower_cost_fifteen_second_option():
    plan = full_length_production_plan()
    by_duration = {row["duration_seconds"]: row for row in plan["options"]}
    assert set(by_duration) == {15, 30, 60}
    assert by_duration[15]["lower_cost_option"] is True
    assert by_duration[15]["total_usd"] == 2.31
    assert by_duration[30]["total_usd"] == 4.62
    assert by_duration[60]["total_usd"] == 9.24
    assert all(row["execute"] is False for row in plan["options"])
    assert plan["generation_invoked"] is False
    assert plan["two_character_acceptance_plan"]["dialogue"]["turns_ok"] is True
    assert plan["two_character_acceptance_plan"]["full_length_accepted"] is False
    batch = offline_release_batch()
    assert batch["full_length_commercial_accepted"] is False
    assert batch["rejected_commercial_approved"] is False
    assert batch["approved_five_second_preserved"] is True
    assert batch["paid_generation"] is False


def test_enterprise_status_keeps_full_length_commercial_unapproved():
    from app.core.nova.creative_studio.natural_performance import current_acceptance_record

    record = current_acceptance_record()
    batch = record["offline_release_batch"]
    assert record["five_second_walking_talking_accepted"] is True
    assert record["commercial_approved"] is False
    assert record["full_length_commercial_accepted"] is False
    assert batch["stripe"]["values_returned"] is False
    assert batch["production_plan"]["options"][0]["duration_seconds"] == 15
