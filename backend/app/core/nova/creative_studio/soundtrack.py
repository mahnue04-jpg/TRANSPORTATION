"""Offline soundtrack mix and original score generation. No paid providers.

The mix path accepts owner-supplied or synthetic test beds. Original scores are
generated in process from sine, bass, and percussion voices. No sample library
is loaded. Hip-hop vocal production and mastering remain separate.
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path
from typing import Any

ALLOWED_BED_SOURCES = {"synthetic_test", "user_supplied", "licensed"}
MAX_BED_SECONDS = 60.0
MAX_AUDIO_BYTES = 12 * 1024 * 1024


class SoundtrackError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _ffmpeg() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def write_synthetic_tone_wav(path: Path, *, seconds: float, frequency: float, amplitude: float = 0.18) -> Path:
    """Write a mono 24 kHz PCM bed for offline tests. Not a licensed commercial track."""
    rate = 24000
    frames = max(1, int(float(seconds) * rate))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        payload = bytearray()
        for index in range(frames):
            sample = int(amplitude * 32767 * math.sin(2 * math.pi * frequency * index / rate))
            payload.extend(struct.pack("<h", max(-32767, min(32767, sample))))
        handle.writeframes(bytes(payload))
    return path


def _wav_rms_windows(path: Path, *, window_seconds: float = 0.05) -> list[float]:
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        raw = handle.readframes(handle.getnframes())
    if width != 2:
        raise SoundtrackError("UNSUPPORTED_WAV", "Soundtrack mix expects 16-bit PCM WAV.")
    count = len(raw) // (width * max(1, channels))
    samples = struct.unpack("<" + "h" * (count * channels), raw[: count * channels * width])
    mono = []
    for index in range(0, len(samples), channels):
        chunk = samples[index : index + channels]
        mono.append(sum(chunk) / max(1, len(chunk)))
    window = max(1, int(rate * window_seconds))
    values: list[float] = []
    for start in range(0, len(mono), window):
        piece = mono[start : start + window] or [0.0]
        rms = math.sqrt(sum(value * value for value in piece) / len(piece))
        values.append(rms)
    return values


def mix_narration_with_ducked_bed(
    *,
    narration_wav: Path,
    output_wav: Path,
    bed_wav: Path | None = None,
    bed_source: str = "synthetic_test",
    bed_seconds: float | None = None,
) -> dict[str, Any]:
    """Mix narration over a ducked bed. Never calls a paid music or voice provider."""
    source = str(bed_source or "").strip().lower()
    if source not in ALLOWED_BED_SOURCES:
        raise SoundtrackError(
            "BED_SOURCE_NOT_ALLOWED",
            "Soundtrack beds must be synthetic_test, user_supplied, or licensed.",
        )
    if bed_seconds is not None:
        try:
            seconds_value = float(bed_seconds)
        except (TypeError, ValueError) as exc:
            raise SoundtrackError("BED_DURATION_INVALID", "Soundtrack bed duration must be a finite number.") from exc
        if seconds_value != seconds_value or seconds_value in {float("inf"), float("-inf")}:
            raise SoundtrackError("BED_DURATION_INVALID", "Soundtrack bed duration must be a finite number.")
        if seconds_value <= 0 or seconds_value > MAX_BED_SECONDS:
            raise SoundtrackError("BED_DURATION_INVALID", "Soundtrack bed duration must be between 0 and 60 seconds.")
    narration = Path(narration_wav)
    if not narration.is_file():
        raise SoundtrackError("NARRATION_REQUIRED", "Narration WAV is required for soundtrack mix.")
    if narration.stat().st_size > MAX_AUDIO_BYTES:
        raise SoundtrackError("AUDIO_TOO_LARGE", "Narration exceeds the offline soundtrack size limit.")

    work_bed = Path(bed_wav) if bed_wav else None
    generated_bed = False
    if work_bed is None or not work_bed.is_file():
        if source != "synthetic_test":
            raise SoundtrackError("BED_REQUIRED", "User-supplied or licensed beds must provide an existing audio file.")
        seconds = float(bed_seconds or 5.0)
        if seconds != seconds or seconds <= 0 or seconds > MAX_BED_SECONDS:
            raise SoundtrackError("BED_DURATION_INVALID", "Soundtrack bed duration must be a finite value up to 60 seconds.")
        work_bed = output_wav.with_name(output_wav.stem + "-synthetic-bed.wav")
        write_synthetic_tone_wav(work_bed, seconds=seconds, frequency=196.0, amplitude=0.22)
        generated_bed = True
    elif work_bed.stat().st_size > MAX_AUDIO_BYTES:
        raise SoundtrackError("AUDIO_TOO_LARGE", "Soundtrack bed exceeds the offline soundtrack size limit.")

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    import subprocess

    command = [
        _ffmpeg(),
        "-y",
        "-i",
        str(narration),
        "-i",
        str(work_bed),
        "-filter_complex",
        "[1:a]aformat=sample_fmts=fltp:channel_layouts=mono,volume=0.35[bed];"
        "[0:a]aformat=sample_fmts=fltp:channel_layouts=mono[narr];"
        "[bed][narr]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=280:makeup=1[ducked];"
        "[narr][ducked]amix=inputs=2:duration=first:dropout_transition=0,alimiter=limit=0.95[mix]",
        "-map",
        "[mix]",
        "-ac",
        "1",
        "-ar",
        "24000",
        str(output_wav),
    ]
    run = subprocess.run(command, check=False, capture_output=True, text=True, timeout=60)
    if run.returncode != 0 or not output_wav.is_file() or output_wav.stat().st_size < 200:
        detail = (run.stderr or run.stdout or "mix failed").strip().splitlines()
        raise SoundtrackError("MIX_FAILED", (detail[-1] if detail else "Soundtrack mix failed.")[:300])

    narration_rms = _wav_rms_windows(narration)
    mixed_rms = _wav_rms_windows(output_wav)
    speech_windows = [index for index, value in enumerate(narration_rms) if value > 400]
    quiet_windows = [index for index, value in enumerate(narration_rms) if value <= 400]
    ducked = True
    if speech_windows and quiet_windows and mixed_rms:
        speech_level = sum(mixed_rms[i] for i in speech_windows if i < len(mixed_rms)) / max(1, len(speech_windows))
        quiet_level = sum(mixed_rms[i] for i in quiet_windows if i < len(mixed_rms)) / max(1, len(quiet_windows))
        ducked = quiet_level >= speech_level * 0.55

    return {
        "ok": True,
        "output_wav": str(output_wav),
        "bed_source": source,
        "bed_generated": generated_bed,
        "ducking": "sidechaincompress",
        "ducking_applied": True,
        "narration_priority": ducked,
        "paid_provider_charges": False,
        "original_music_generated": False,
        "output_name": output_wav.name,
        "hiphop_or_vocal_production": False,
        "mastering": False,
        "preview_only": True,
        "genuine_motion_certified": False,
        "commercial_approval": False,
    }


def write_original_score(path: Path, *, seconds: float, mood: str = "bright") -> dict[str, Any]:
    """Write an original mono score. No third-party samples or paid music provider."""
    duration = float(seconds)
    if duration != duration or duration <= 0 or duration > MAX_BED_SECONDS:
        raise SoundtrackError("BED_DURATION_INVALID", "Original soundtrack duration must be between 0 and 60 seconds.")
    chosen = str(mood or "bright").strip().lower()
    palettes = {
        "bright": (261.63, 329.63, 392.00, 523.25),
        "warm": (220.00, 261.63, 329.63, 392.00),
        "night": (196.00, 233.08, 293.66, 349.23),
    }
    if chosen not in palettes:
        raise SoundtrackError("MOOD_INVALID", "Soundtrack mood must be bright, warm, or night.")
    notes = palettes[chosen]
    rate = 24000
    frames = max(1, int(duration * rate))
    path.parent.mkdir(parents=True, exist_ok=True)
    beat = rate // 2
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        payload = bytearray()
        for index in range(frames):
            t = index / rate
            step = int(t * 2) % len(notes)
            melody = notes[step]
            bass = notes[0] / 2
            env = 0.55 + 0.45 * math.sin(2 * math.pi * t)
            sample = 0.16 * env * math.sin(2 * math.pi * melody * t)
            sample += 0.10 * math.sin(2 * math.pi * bass * t)
            sample += 0.05 * math.sin(2 * math.pi * notes[(step + 2) % len(notes)] * t)
            if index % beat < int(0.03 * rate):
                sample += 0.22 * math.sin(2 * math.pi * 70 * t)
            if index % (beat // 2) < int(0.012 * rate):
                sample += 0.08 * (1 if (index // 32) % 2 == 0 else -1)
            payload.extend(struct.pack("<h", max(-32767, min(32767, int(sample * 32767)))))
        handle.writeframes(bytes(payload))
    return {
        "ok": True,
        "output_wav": str(path),
        "duration_seconds": duration,
        "mood": chosen,
        "original_music_generated": True,
        "sample_library_used": False,
        "paid_provider_charges": False,
        "preview_only": True,
        "commercial_approval": False,
        "mastering": False,
    }
