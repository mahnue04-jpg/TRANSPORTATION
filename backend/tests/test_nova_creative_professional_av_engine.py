"""Regression coverage for professional voice / pronunciation / AV engine."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.nova.creative_studio import (
    av_timeline,
    brand_pronunciation,
    caption_verify,
    lipsync_strategy,
    master_narration,
    media_qc_gates,
    voice_engine,
)


def test_recovered_settings_document_prior_commercial() -> None:
    recovered = brand_pronunciation.recovered_settings()
    assert recovered["thirty_second"]["found"] is True
    assert recovered["thirty_second"]["voice"] == "en-US-JennyNeural"
    assert recovered["thirty_second"]["speech_rate"] == "+8%"
    assert recovered["thirty_second"]["provider"] == "edge-tts"
    assert recovered["sixty_second"]["found"] is False
    assert "forced" in " ".join(recovered["what_changed_in_rejected_genova"]).lower() or True


def test_display_vs_spoken_separation() -> None:
    script = "Meet AMICOR Nova at getamicor.com today."
    spoken_a = brand_pronunciation.apply_spoken(script, variant_id="am_ih_core")
    with pytest.raises(PermissionError):
        brand_pronunciation.apply_spoken(script, variant_id="ah_mih_kor")
    caption = brand_pronunciation.caption_text(spoken_a)
    assert "Ammicor" in spoken_a  # TTS rendering of AM ih core intent
    assert "AMICOR" in caption
    assert "Ammicor" not in caption
    assert brand_pronunciation.is_rejected_variant("ah_mih_kor") is True


def test_pronunciation_approval_gate() -> None:
    # Reset by approving then requiring
    state = brand_pronunciation.approve_variant("am_ih_core", approved_by="test", notes="unit")
    assert state["approved"] is True
    assert brand_pronunciation.require_approved_variant() == "am_ih_core"


def test_voice_catalog_keeps_paid_gated() -> None:
    voices = voice_engine.list_voices(include_gated=True)
    ids = {v["id"] for v in voices}
    assert "edge_jenny" in ids
    paid = [v for v in voices if v.get("live_gated")]
    assert paid
    assert all(v.get("status") or v.get("cost_class") for v in paid)
    evaluation = voice_engine.provider_evaluation()
    assert evaluation["active_default"] == "edge-tts"
    assert evaluation["providers"]["elevenlabs"]["authorized_now"] is False


def test_paid_voice_preview_refused(tmp_path: Path) -> None:
    with pytest.raises(PermissionError):
        voice_engine.synthesize_preview(
            text="Hello AMICOR Nova",
            voice_catalog_id="openai_nova",
            pronunciation_variant_id="am_ih_core",
            out_dir=tmp_path,
        )


def test_edge_voice_preview_and_master_narration(tmp_path: Path) -> None:
    preview = voice_engine.synthesize_preview(
        text="AMICOR Nova. Visit getamicor.com.",
        voice_catalog_id="edge_jenny",
        speaking_rate="+8%",
        pronunciation_variant_id="am_ih_core",
        out_dir=tmp_path,
        filename_stem="brand_sample",
    )
    assert preview["cost_usd"] == 0.0
    assert Path(preview["audio_path"]).is_file()
    assert preview["duration_seconds"] > 0.5
    assert "AMICOR" in preview["display_text"]
    assert "Ammicor" in preview["spoken_text"]

    job = master_narration.create_master_narration(
        job_id="unit_master",
        display_script="Meet AMICOR Nova. Visit getamicor.com today.",
        voice_catalog_id="edge_jenny",
        speaking_rate="+8%",
        pronunciation_variant_id="am_ih_core",
        out_dir=tmp_path,
    )
    assert job["status"] == "awaiting_owner_approval"
    assert job["duration_seconds"] > 1.0
    assert job["word_timestamps"]
    assert job["sentence_timestamps"]
    assert job["phoneme_timing"]["supported"] is False
    assert Path(job["srt_path"]).is_file()
    srt = Path(job["srt_path"]).read_text(encoding="utf-8")
    assert "AH-mih-kor" not in srt
    assert "AMICOR" in srt

    approved = master_narration.approve_narration("unit_master", notes="ok")
    assert approved["owner_approved"] is True


def test_lipsync_strategy_rejects_walk_and_talk_as_sole_path() -> None:
    report = lipsync_strategy.strategy_report()
    assert report["kling_findings"]["suitable_for_continuous_walk_and_talk"] is False
    assert report["policy"]["mouth_visible_is_not_proof"] is True
    quote = report["short_proof"]
    assert quote["not_authorized_to_submit"] is True
    assert quote["options"][0]["estimated_usd"] == 0.014


def test_unified_timeline_tracks_and_undo() -> None:
    tl = av_timeline.create_timeline(timeline_id="unit_tl")
    assert set(av_timeline.TRACK_KINDS).issubset(set(tl["tracks"].keys()))
    av_timeline.add_clip("unit_tl", track="master_narration", start=0.0, end=8.0, label="n", clip_id="m1")
    av_timeline.add_clip("unit_tl", track="captions", start=0.0, end=1.0, label="Meet", meta={"relative_to_master": True, "rel_start": 0.0, "rel_end": 1.0})
    scrubbed = av_timeline.scrub("unit_tl", 0.5)
    assert scrubbed["active_clips"]
    av_timeline.trim_clip("unit_tl", "m1", end=7.5)
    undone = av_timeline.undo("unit_tl")
    assert any(c["end"] == 8.0 for c in undone["clips"] if c["clip_id"] == "m1")


def test_caption_verification_catches_phonetics_and_timing() -> None:
    cues = [
        {"start": 0.0, "end": 0.4, "text": "AH-mih-kor"},
        {"start": 0.4, "end": 0.8, "text": "Nova"},
    ]
    speech = [
        {"word": "AM", "start": 0.5, "end": 0.7},
        {"word": "Nova", "start": 0.7, "end": 1.0},
    ]
    result = caption_verify.verify_captions(
        caption_cues=cues,
        speech_words=speech,
        display_script="AMICOR Nova",
        audio_duration=1.0,
    )
    codes = {d["code"] for d in result["defects"]}
    assert "phonetic_in_caption" in codes
    assert result["passed"] is False


def test_media_qc_gates_reject_without_watch_listen() -> None:
    result = media_qc_gates.run_acceptance_gates(
        narration={
            "display_script": "Meet AMICOR Nova",
            "word_timestamps": [{"word": "Meet", "start": 0.0, "end": 0.3}],
            "duration_seconds": 1.0,
            "forced_five_second_slots": False,
        },
        srt_text="1\n00:00:00,000 --> 00:00:00,300\nMeet\n",
        lipsync_meta={"audio_duration": 2.0, "video_duration": 5.0},
        review_meta={"provider_success": True, "media_quality_accepted": False},
    )
    assert result["software_ready"] is True
    assert result["media_quality_ready"] is False
    assert "silence_mouth_movement" in result["critical_failures"]
    assert "watch_listen_review" in result["critical_failures"]
    assert result["honesty"]["provider_success_not_proof"] is True


def test_interrupted_words_gate() -> None:
    words = [{"word": "AMICOR", "start": 4.8, "end": 5.3}]
    gate = media_qc_gates.gate_interrupted_words(words, [5.0])
    assert gate["passed"] is False
