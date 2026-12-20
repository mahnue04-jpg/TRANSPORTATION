"""Local public-domain voices stay separate from paid video generation."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.nova.creative_studio.commercial_rights import narration_rights
from app.core.nova.creative_studio.local_voice import (
    VOICES,
    dialogue_voice_pair,
    length_scale_for_speed,
    piper_bin,
    synthesize_local_voice,
    voice_catalog,
)


def test_catalog_lists_cleared_female_and_male_voices_and_rejects_restricted_ones():
    catalog = voice_catalog()
    genders = {row["gender"] for row in catalog["voices"]}
    assert genders == {"female", "male"}
    assert all(row["voice_license"] == "public-domain" for row in catalog["voices"])
    assert catalog["engine_license"] == "MIT"
    assert catalog["video_generation_blocked"] is True
    assert "edge-tts" in catalog["rejected"]
    assert "en_US-lessac-medium" in catalog["rejected"]
    pair = dialogue_voice_pair()
    assert pair["separate_voices"] is True
    assert pair["female"]["id"] != pair["male"]["id"]


def test_local_voice_rights_require_public_domain_model_card():
    cleared = narration_rights({
        "narration": {
            "engine": "piper-local",
            "license": "commercial-cleared",
            "voice_license": "public-domain",
        }
    })
    assert cleared["status"] == "GREEN"
    blocked = narration_rights({
        "narration": {"engine": "piper-local", "license": "commercial-cleared"}
    })
    assert blocked["status"] == "RED"
    assert narration_rights({"narration": {"engine": "edge-tts"}})["status"] == "RED"


def test_speed_limits_reject_rushed_or_slow_reads():
    assert length_scale_for_speed(1.0) == 1.0
    with pytest.raises(ValueError):
        length_scale_for_speed(1.5)


def test_female_acceptance_line_is_audible_when_local_engine_is_installed(tmp_path):
    if not piper_bin().is_file():
        pytest.skip("local Piper engine is not installed in this environment")
    dest = tmp_path / "female.wav"
    result = synthesize_local_voice(
        "Welcome to AMICOR. Business work stays clear, and you stay in control.",
        dest,
        voice_id="en_US-ljspeech-medium",
        speed=1.12,
    )
    assert dest.is_file()
    assert result["audio_checks"]["audible_narration"] is True
    assert result["conversational_pace"] is True
    assert result["commercial_redistribution"] is True
    assert result["video_generation_blocked"] is True
    assert VOICES["en_US-ljspeech-medium"]["gender"] == "female"
    html = Path(__file__).resolve().parents[1] / "static" / "nova-creative" / "index.html"
    text = html.read_text(encoding="utf-8")
    assert 'id="preview-local-voice"' in text
    assert 'id="record-owner-narration"' in text
    assert 'id="owner-narration-consent"' in text
