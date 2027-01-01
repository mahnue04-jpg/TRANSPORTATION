"""Automatic rejection for silent audio and whole-image-only animation."""

from __future__ import annotations

import array
import math
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.movie_articulation import reports_are_whole_image_only
from app.core.nova.creative_studio.movie_render import MovieRenderError
from app.core.nova.creative_studio.soundtrack import _ffmpeg

SILENCE_PEAK = 400
SILENCE_RMS = 70.0


def wav_levels(path: Path) -> dict[str, float]:
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        frames = handle.readframes(handle.getnframes())
        rate = handle.getframerate() or 1
    if width != 2:
        raise MovieRenderError("AUDIO_FORMAT_INVALID", "Audio verification needs 16-bit PCM.")
    samples = array.array("h")
    samples.frombytes(frames)
    if sys.byteorder != "little":
        samples.byteswap()
    if channels > 1:
        samples = array.array("h", samples[::channels])
    if not samples:
        return {"peak": 0.0, "rms": 0.0, "duration_seconds": 0.0}
    peak = max(abs(sample) for sample in samples)
    rms = math.sqrt(sum(sample * sample for sample in samples) / len(samples))
    return {"peak": float(peak), "rms": float(rms), "duration_seconds": len(samples) / float(rate)}


def decode_to_pcm(source: Path, dest: Path) -> Path:
    decoded = subprocess.run(
        [_ffmpeg(), "-y", "-i", str(source), "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(dest)],
        check=False, capture_output=True, text=True, timeout=60,
    )
    if decoded.returncode != 0 or not dest.is_file():
        raise MovieRenderError("AUDIO_DECODE_FAILED", "Imported audio could not be decoded for verification.")
    return dest


def assert_audible_wav(path: Path, *, label: str = "audio") -> dict[str, float]:
    if not path.is_file():
        raise MovieRenderError("AUDIO_REQUIRED", f"The {label} file is missing.")
    levels = wav_levels(path)
    if levels["peak"] < SILENCE_PEAK or levels["rms"] < SILENCE_RMS:
        raise MovieRenderError("AUDIO_SILENT", f"The {label} track is silent. Silent output is rejected.")
    return levels


def verify_audio_tracks_before_render(scene: dict[str, Any], work: Path) -> dict[str, Any]:
    """Decode and measure assigned dialogue, soundtrack, and effects before frames."""
    work.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"checked": [], "audible": False}
    dialogue = Path(str(scene.get("dialogue_path") or ""))
    soundtrack = Path(str(scene.get("soundtrack_path") or ""))
    sfx = Path(str(scene.get("sfx_path") or ""))
    dialogue_text = str(scene.get("dialogue") or "").strip()
    speaking = bool(dialogue_text or scene.get("voice_id") or scene.get("dialogue_speaker_ids") or dialogue.is_file())
    if speaking and not dialogue.is_file():
        raise MovieRenderError("DIALOGUE_AUDIO_REQUIRED", "Assign an actual dialogue recording to every speaking scene before validation.")
    audible = False
    for label, path in (("dialogue", dialogue), ("soundtrack", soundtrack), ("sound effect", sfx)):
        if not path.is_file():
            continue
        pcm = decode_to_pcm(path, work / f"preflight-{label.replace(' ', '-')}.wav")
        levels = wav_levels(pcm)
        report["checked"].append({"label": label, **levels})
        if levels["peak"] >= SILENCE_PEAK and levels["rms"] >= SILENCE_RMS:
            audible = True
        elif label == "dialogue":
            raise MovieRenderError("DIALOGUE_SILENT", "The assigned dialogue does not contain audible speech activity.")
    if speaking and not audible:
        raise MovieRenderError("DIALOGUE_SILENT", "Speaking scenes need an audible dialogue track before rendering.")
    if not audible:
        raise MovieRenderError("AUDIO_SILENT", "Verify audio tracks before rendering. Silent or missing audio is rejected.")
    report["audible"] = audible
    report["speaking"] = speaking
    return report


def assert_encoded_output_acceptable(
    *,
    audio_wav: Path,
    articulation_reports: list[dict[str, Any]],
    output_mp4: Path | None = None,
) -> dict[str, Any]:
    levels = assert_audible_wav(audio_wav, label="final mix")
    if reports_are_whole_image_only(articulation_reports):
        raise MovieRenderError(
            "WHOLE_IMAGE_ANIMATION",
            "The render used only whole-image transformations. Articulated character animation is required.",
        )
    if output_mp4 is not None and (not output_mp4.is_file() or output_mp4.stat().st_size < 1024):
        raise MovieRenderError("ENCODE_FAILED", "Imported movie could not be encoded.")
    return {
        "audio_peak": levels["peak"],
        "audio_rms": levels["rms"],
        "articulated": True,
        "whole_image_transform": False,
        "rejected": False,
    }
