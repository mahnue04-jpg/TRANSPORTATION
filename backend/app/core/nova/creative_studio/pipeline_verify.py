"""Prepare-only A/V sync checks for Creative Studio exports (no paid providers)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

AMICOR_SPOKEN = "AH-mih-kor"
_SYNC_TOLERANCE_SECONDS = 0.35
_SENTENCE_END = re.compile(r"[.!?]\s*$")
_AMICOR_WORD = re.compile(r"\bAMICOR\b", re.IGNORECASE)
_AMICOR_SPOKEN_RE = re.compile(r"Ah-mih-kor|AH-mih-kor", re.IGNORECASE)


def _ffmpeg_bin() -> str:
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe:
            return str(exe)
    except Exception:
        pass
    return "ffmpeg"


def _probe_seconds(path: Path | None) -> float:
    if path is None:
        return 0.0
    try:
        target = Path(path)
    except TypeError:
        return 0.0
    if not target.is_file():
        return 0.0
    try:
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(target),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if probe.returncode == 0 and probe.stdout.strip():
            return max(0.0, float(probe.stdout.strip()))
    except Exception:
        pass
    try:
        run = subprocess.run(
            [_ffmpeg_bin(), "-hide_banner", "-i", str(target)],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        text = (run.stderr or "") + (run.stdout or "")
        if "Duration:" in text:
            stamp = text.split("Duration:", 1)[1].split(",", 1)[0].strip()
            hours, minutes, seconds = stamp.split(":")
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except Exception:
        pass
    return 0.0


def _speech_complete(spoken_script: str | None) -> bool:
    text = " ".join(str(spoken_script or "").split())
    if not text:
        return False
    return bool(_SENTENCE_END.search(text))


def _pronunciation_amicor_ok(spoken_script: str | None) -> bool:
    text = str(spoken_script or "")
    if not _AMICOR_WORD.search(text):
        # Script never asked for AMICOR brand spelling → N/A, treat as ok.
        return True
    # When brand spelling appears, spoken form must use AH-mih-kor and drop literal AMICOR.
    # After TTS prep the spoken string should already contain AH-mih-kor instead of AMICOR.
    has_spoken = bool(_AMICOR_SPOKEN_RE.search(text))
    # If both appear, the literal brand token is still present → not ok for TTS.
    # Require AH-mih-kor present; literal AMICOR alone (without spoken form) fails.
    if has_spoken:
        # Remove spoken phonetic, then ensure no remaining AMICOR brand token.
        stripped = _AMICOR_SPOKEN_RE.sub(" ", text)
        return not bool(_AMICOR_WORD.search(stripped))
    return False


def _captions_ok(caption_cues: Any) -> bool:
    if caption_cues is None:
        return False
    if isinstance(caption_cues, list):
        if not caption_cues:
            return False
        for cue in caption_cues:
            if isinstance(cue, dict) and str(cue.get("text") or cue.get("content") or "").strip():
                return True
            if isinstance(cue, str) and cue.strip():
                return True
        return False
    if isinstance(caption_cues, str):
        return bool(caption_cues.strip())
    return False


def verify_av_sync(
    video_path: str | Path,
    audio_path: str | Path | None = None,
    *,
    spoken_script: str | None = None,
    caption_cues: Any = None,
    raw_narration_seconds: float | None = None,
) -> dict[str, Any]:
    """Measure A/V duration delta and speech/caption readiness for owner review."""
    video = Path(video_path) if video_path is not None else None
    audio = Path(audio_path) if audio_path is not None else None
    video_seconds = _probe_seconds(video)
    audio_seconds = _probe_seconds(audio) if audio is not None else 0.0
    if audio is None and video_seconds > 0:
        # No separate narration file — treat video duration as the audio clock.
        audio_seconds = video_seconds
    delta = float(video_seconds) - float(audio_seconds)
    sync_ok = abs(delta) < _SYNC_TOLERANCE_SECONDS
    speech_complete = _speech_complete(spoken_script)
    # Fail speech_complete when raw TTS was longer than the shipped video
    # (atrim would cut mid-sentence — the voice-interruption defect).
    raw = float(raw_narration_seconds or 0.0)
    truncated = False
    if raw > 0 and video_seconds > 0 and raw > video_seconds + 0.5:
        truncated = True
        speech_complete = False
    pronunciation_amicor_ok = _pronunciation_amicor_ok(spoken_script)
    captions_ok = _captions_ok(caption_cues)
    return {
        "video_seconds": video_seconds,
        "audio_seconds": audio_seconds,
        "delta": delta,
        "speech_complete": speech_complete,
        "speech_truncated": truncated,
        "raw_narration_seconds": raw if raw > 0 else None,
        "pronunciation_amicor_ok": pronunciation_amicor_ok,
        "sync_ok": sync_ok,
        "captions_ok": captions_ok,
    }
