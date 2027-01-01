"""Speech-driven visemes from dialogue audio and optional spoken text.

Mouth shapes follow the audible speech clock. When dialogue text is present,
local phoneme or grapheme visemes are aligned to voiced windows. This is not
photoreal lip sync.
"""

from __future__ import annotations

import array
import math
import shutil
import subprocess
import sys
import wave
from pathlib import Path

from app.core.nova.creative_studio.movie_render import MovieRenderError
from app.core.nova.creative_studio.soundtrack import _ffmpeg

VISEMES = ("rest", "closed", "narrow", "open", "round", "wide")
_PHONEME_VISEME = {
    "AA": "open", "AE": "wide", "AH": "open", "AO": "round", "AW": "round",
    "AY": "wide", "EH": "wide", "ER": "round", "EY": "narrow", "IH": "narrow",
    "IY": "narrow", "OW": "round", "OY": "round", "UH": "round", "UW": "round",
    "B": "closed", "P": "closed", "M": "closed",
    "F": "narrow", "V": "narrow",
    "TH": "narrow", "DH": "narrow",
    "S": "narrow", "Z": "narrow", "SH": "narrow", "ZH": "narrow",
    "T": "closed", "D": "closed", "N": "closed", "L": "narrow",
    "K": "open", "G": "open", "NG": "closed",
    "CH": "narrow", "JH": "narrow",
    "R": "round", "W": "round", "Y": "narrow", "HH": "open",
}
_GRAPH_VISEME = {
    "a": "open", "e": "wide", "i": "narrow", "o": "round", "u": "round",
    "b": "closed", "p": "closed", "m": "closed",
    "f": "narrow", "v": "narrow", "w": "round", "q": "round",
    "s": "narrow", "z": "narrow", "c": "narrow", "x": "narrow",
    "t": "closed", "d": "closed", "n": "closed", "l": "narrow",
}


def _decode_pcm(source: Path, work: Path) -> tuple[array.array, int]:
    decoded = work / f"{source.stem}-lipsync.wav"
    result = subprocess.run(
        [_ffmpeg(), "-y", "-i", str(source), "-t", "25", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(decoded)],
        check=False, capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0 or not decoded.is_file():
        raise MovieRenderError("DIALOGUE_DECODE_FAILED", "Assigned dialogue audio could not be decoded.")
    with wave.open(str(decoded), "rb") as handle:
        rate = handle.getframerate()
        samples = array.array("h")
        samples.frombytes(handle.readframes(handle.getnframes()))
        if sys.byteorder != "little":
            samples.byteswap()
    return samples, rate


def _window_activity(samples: array.array, rate: int, frames: int, fps: int) -> list[tuple[float, float]]:
    windows = []
    for frame in range(max(frames, math.ceil(len(samples) * fps / max(1, rate)))):
        piece = samples[int(frame * rate / fps):int((frame + 1) * rate / fps)]
        if not piece:
            windows.append((0.0, 0.0))
            continue
        mean = sum(piece) / len(piece)
        rms = math.sqrt(sum((sample - mean) ** 2 for sample in piece) / len(piece))
        crossing = sum((piece[i - 1] - mean < 0) != (piece[i] - mean < 0) for i in range(1, len(piece))) / max(1, len(piece) - 1)
        windows.append((rms, crossing))
    return windows


def _text_visemes(text: str) -> list[str]:
    spoken = " ".join(str(text or "").split())
    if not spoken:
        return []
    binary = shutil.which("espeak-ng") or shutil.which("espeak")
    if binary:
        try:
            pronounced = subprocess.run(
                [binary, "-q", "-x", "--sep=|", spoken],
                check=False, capture_output=True, text=True, timeout=15,
            )
            tokens = [token.strip().upper() for token in (pronounced.stdout or "").replace("_", "|").split("|") if token.strip()]
            mapped = [_PHONEME_VISEME.get(token, "open") for token in tokens if token.isalpha() or token in _PHONEME_VISEME]
            if mapped:
                return mapped
        except (OSError, subprocess.TimeoutExpired):
            pass
    shapes: list[str] = []
    for char in spoken.lower():
        if char in _GRAPH_VISEME:
            shapes.append(_GRAPH_VISEME[char])
        elif char.isspace() or char in ".,!?;:":
            shapes.append("rest")
    return shapes or ["open"]


def speech_driven_visemes(
    source: Path,
    work: Path,
    *,
    frames: int,
    fps: int,
    dialogue: str = "",
) -> dict[str, object]:
    """Return per-frame visemes driven by the dialogue waveform and spoken text."""
    samples, rate = _decode_pcm(source, work)
    if len(samples) >= 25 * rate:
        raise MovieRenderError("DIALOGUE_TOO_LONG", "Use a scene-specific utterance shorter than 25 seconds for bounded validation.")
    windows = _window_activity(samples, rate, frames, fps)
    peak = max((value for value, _ in windows), default=0.0)
    if peak < 70:
        raise MovieRenderError("DIALOGUE_SILENT", "The assigned dialogue does not contain audible speech activity.")
    gate = max(65.0, peak * 0.045)
    if any(value > gate for value, _ in windows[frames + 1:]):
        raise MovieRenderError("DIALOGUE_TOO_LONG", "Assigned dialogue extends beyond the scene; increase its duration or supply the matching utterance.")
    text_shapes = _text_visemes(dialogue)
    voiced = [index for index, (rms, _) in enumerate(windows[:frames]) if rms >= gate]
    shapes: list[str] = []
    for index, (rms, crossing) in enumerate(windows[:frames]):
        if rms < gate:
            shapes.append("rest")
            continue
        if text_shapes and voiced:
            position = voiced.index(index) if index in voiced else 0
            cursor = int(position * len(text_shapes) / max(1, len(voiced)))
            shapes.append(text_shapes[min(cursor, len(text_shapes) - 1)])
            continue
        if crossing > 0.20:
            shapes.append("narrow")
        elif rms / peak > 0.70:
            shapes.append("open")
        elif rms / peak > 0.35:
            shapes.append("round")
        else:
            shapes.append("closed")
    return {
        "visemes": shapes,
        "speech_driven": True,
        "phoneme_aligned_lip_sync": bool(text_shapes),
        "audio_timing": "speech_text_aligned" if text_shapes else "waveform_activity",
        "peak_rms": peak,
    }
