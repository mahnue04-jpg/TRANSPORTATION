"""Media-backed AV evidence: re-probe on-disk WAV/SRT; refuse spoofed PIXEL_FACE.

No paid providers, no Stripe LIVE, no publish.
"""
from __future__ import annotations

import struct
import wave
from pathlib import Path

from app.core.nova.creative_studio.av_quality import classify_lip_sync_evidence
from app.core.nova.creative_studio.commercial_acceptance import evaluate_media_quality
from app.core.nova.creative_studio.media_evidence import (
    hydrate_media_evidence,
    run_media_backed_av_gate,
)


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


def _write_tone_wav(path: Path, *, seconds: float = 5.0, rate: int = 24000) -> None:
    """Write a simple amplitude-modulated tone so RMS envelope has speech energy."""
    import math

    n = int(rate * seconds)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = bytearray()
        for i in range(n):
            # Burst every ~0.17s so correlation windows see energy variance.
            envelope = 0.55 if (i // int(rate * 0.04)) % 4 == 0 else 0.12
            sample = int(12000 * envelope * math.sin(2 * math.pi * 220 * (i / rate)))
            frames += struct.pack("<h", max(-32767, min(32767, sample)))
        wf.writeframes(frames)


def _write_srt(path: Path, cues: list[dict]) -> None:
    lines: list[str] = []
    for index, cue in enumerate(cues, start=1):
        start = float(cue["start"])
        end = float(cue["end"])

        def _ts(value: float) -> str:
            ms = int(round(value * 1000))
            h, rem = divmod(ms, 3_600_000)
            m, rem = divmod(rem, 60_000)
            s, milli = divmod(rem, 1000)
            return f"{h:02d}:{m:02d}:{s:02d},{milli:03d}"

        lines.append(str(index))
        lines.append(f"{_ts(start)} --> {_ts(end)}")
        lines.append(str(cue["text"]))
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def test_pixel_face_label_alone_is_not_commercial_proof():
    n = 48
    rms = [0.42 + (0.28 if i % 4 == 0 else 0.08) for i in range(n)]
    mouth = [min(1.0, r * 1.05) for r in rms]
    result = classify_lip_sync_evidence(
        metadata={
            "lip_sync_evidence_source": "PIXEL_FACE_FROM_MEDIA",
            "lip_sync": True,
            "lip_sync_verified": True,
        },
        mouth_envelope=mouth,
        rms_envelope=rms,
    )
    assert result["source"] != "PIXEL_FACE_FROM_MEDIA"
    assert "PIXEL_FACE_PROBE_UNVERIFIED" in result["blockers"]
    assert result["commercial_ok"] is False


def test_hydrate_reloads_rms_and_srt_from_disk(tmp_path: Path):
    wav = tmp_path / "clip.wav"
    srt = tmp_path / "clip.srt"
    cues = _cues_for(SCRIPT, 5.0)
    _write_tone_wav(wav, seconds=5.0)
    _write_srt(srt, cues)

    n = 120
    mouth = [0.5 + (0.2 if i % 4 == 0 else 0.05) for i in range(n)]
    hydrated = hydrate_media_evidence(
        local_mp4=None,
        metadata={
            "audio_path": str(wav),
            "subtitle_path": str(srt),
            "mouth_envelope": mouth,
            "duration_seconds": 5.0,
            "fps": 24,
            "narration_script": SCRIPT,
        },
        min_seconds=4.5,
        max_seconds=6.5,
    )
    assert hydrated["media_present"] is True
    assert hydrated["evidence_source"] == "AUDIO_RMS_FROM_MEDIA"
    assert hydrated["metadata"]["media_evidence_hydrated"] is True
    assert isinstance(hydrated["metadata"]["rms_envelope"], list)
    assert len(hydrated["metadata"]["rms_envelope"]) >= 8
    assert hydrated["metadata"]["caption_cues"]
    assert hydrated["paths"]["wav"] == str(wav)
    assert hydrated["paths"]["srt"] == str(srt)


def test_media_backed_gate_rejects_missing_media_when_envelopes_required(tmp_path: Path):
    # Metadata claims AUDIO_RMS but no file → hydrate leaves synthetic path unless
    # stamped envelopes + explicit source are trusted by classify. Gate with no media
    # and require_av_envelopes still needs measurable envelopes.
    gate = run_media_backed_av_gate(
        script=SCRIPT,
        local_mp4=None,
        metadata={
            "require_av_envelopes": True,
            "lip_sync": True,
            "narration_script": SCRIPT,
        },
    )
    assert gate["ok"] is False
    assert gate["commercial_approval_allowed"] is False


def test_evaluate_media_quality_includes_hydrate_block(tmp_path: Path):
    wav = tmp_path / "proof.wav"
    srt = tmp_path / "proof.srt"
    cues = _cues_for(SCRIPT, 5.0)
    _write_tone_wav(wav, seconds=5.0)
    _write_srt(srt, cues)
    n = 120
    rms_seed = [0.42 + (0.28 if i % 4 == 0 else 0.08) for i in range(n)]
    mouth = [min(1.0, r * 1.05) for r in rms_seed]
    meta = {
        "audio_path": str(wav),
        "subtitle_path": str(srt),
        "mouth_envelope": mouth,
        "rms_envelope": rms_seed,
        "caption_cues": cues,
        "word_cues": cues,
        "word_timestamps_verified": True,
        "word_timing_mode": "provider_word_timestamps",
        "lip_sync_evidence_source": "AUDIO_RMS_FROM_MEDIA",
        "lip_sync_method": "media_rms_mouth_correlation",
        "lip_sync": True,
        "lip_sync_verified": True,
        "captions_burned_in": True,
        "mobile_download_ready": True,
        "actor_movement_verified": True,
        "real_motion": True,
        "true_ai_motion_synthesis": True,
        "body_motion_verified": True,
        "facial_expression_verified": True,
        "character_appearance_consistent": True,
        "cross_scene_identity_verified": True,
        "sync_timing_ok": True,
        "audio_present": True,
        "has_audio": True,
        "duration_seconds": 5.0,
        "fps": 24,
        "narration_script": SCRIPT,
        "spoken_transcript": SCRIPT,
        "narration": {"engine": "edge-tts", "license": "commercial-cleared", "script": SCRIPT},
        "scene_boundaries_seconds": [0.0, 2.5, 5.0],
        "scene_count": 2,
        "video_codec": "h264",
        "width": 1280,
        "height": 720,
        "license_status": "GREEN",
        "provider_clearance": True,
        "pipeline": "presenter_5s_proof",
        "presenter_used": True,
        "quality_state": "OWNER_REVIEW_READY",
    }
    result = evaluate_media_quality(local_mp4=None, asset_metadata=meta)
    assert "media_hydrate" in result
    assert result["media_hydrate"]["media_present"] is True
    assert result["lip_sync_evidence_source"] == "AUDIO_RMS_FROM_MEDIA"
