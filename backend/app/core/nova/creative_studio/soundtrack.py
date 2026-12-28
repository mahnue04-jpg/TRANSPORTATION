"""Offline soundtrack mix and original score generation. No paid providers.

The mix path accepts owner-supplied or synthetic test beds. Original scores are
generated in process from sine, bass, and percussion voices. No sample library
is loaded. Vocal production and mastering are handled separately.
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path
from typing import Any

ALLOWED_BED_SOURCES = {"synthetic_test", "user_supplied", "licensed", "original_local"}
MAX_BED_SECONDS = 120.0
MAX_AUDIO_BYTES = 12 * 1024 * 1024


class SoundtrackError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _ffmpeg() -> str:
    import shutil
    system = shutil.which("ffmpeg")
    if system:
        return system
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
            "Soundtrack beds must be synthetic_test, user_supplied, licensed, or original_local.",
        )
    if bed_seconds is not None:
        try:
            seconds_value = float(bed_seconds)
        except (TypeError, ValueError) as exc:
            raise SoundtrackError("BED_DURATION_INVALID", "Soundtrack bed duration must be a finite number.") from exc
        if seconds_value != seconds_value or seconds_value in {float("inf"), float("-inf")}:
            raise SoundtrackError("BED_DURATION_INVALID", "Soundtrack bed duration must be a finite number.")
        if seconds_value <= 0 or seconds_value > MAX_BED_SECONDS:
            raise SoundtrackError("BED_DURATION_INVALID", "Soundtrack bed duration must be between 0 and 120 seconds.")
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
            raise SoundtrackError("BED_DURATION_INVALID", "Soundtrack bed duration must be a finite value up to 120 seconds.")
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
        "[1:a]aformat=sample_fmts=fltp:channel_layouts=mono,volume=0.22[bed];"
        "[0:a]aformat=sample_fmts=fltp:channel_layouts=mono,asplit=2[narr][side0];"
        "[side0]apad[side];"
        "[bed][side]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=280:makeup=1[ducked];"
        "[narr][ducked]amix=inputs=2:duration=longest:dropout_transition=0,alimiter=limit=0.95[mix]",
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

    # Uploaded vocals may be MP3/M4A. Decode before PCM-only diagnostics.
    diagnostic_wav = output_wav.with_name(output_wav.stem + "-vocal-diagnostic.wav")
    try:
        decoded = subprocess.run(
            [_ffmpeg(), "-y", "-i", str(narration), "-ac", "1", "-ar", "24000",
             "-c:a", "pcm_s16le", str(diagnostic_wav)],
            check=False, capture_output=True, text=True, timeout=60,
        )
        if decoded.returncode != 0:
            raise SoundtrackError("VOCAL_DECODE_FAILED", "Vocal audio could not be decoded.")
        narration_rms = _wav_rms_windows(diagnostic_wav)
    finally:
        diagnostic_wav.unlink(missing_ok=True)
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
        "original_music_generated": source == "original_local",
        "output_name": output_wav.name,
        "hiphop_or_vocal_production": False,
        "mastering": False,
        "preview_only": True,
        "genuine_motion_certified": False,
        "commercial_approval": False,
    }


GENRES = {
    "hiphop": {"tempo": 90, "scale": (110.00, 130.81, 146.83, 164.81), "swing": 0.08},
    "rnb": {"tempo": 78, "scale": (146.83, 174.61, 196.00, 220.00), "swing": 0.04},
    "gospel": {"tempo": 72, "scale": (130.81, 164.81, 196.00, 261.63), "swing": 0.0},
    "instrumental": {"tempo": 100, "scale": (196.00, 246.94, 293.66, 329.63), "swing": 0.0},
    "cinematic": {"tempo": 66, "scale": (98.00, 116.54, 146.83, 174.61), "swing": 0.0},
}
MOOD_GENRE = {"bright": "instrumental", "warm": "rnb", "night": "cinematic"}


def write_original_score(
    path: Path,
    *,
    seconds: float,
    mood: str = "bright",
    genre: str | None = None,
    tempo: int | None = None,
    instruments: dict[str, bool] | None = None,
) -> dict[str, Any]:
    """Write an original mono score. No third-party samples or paid music provider."""
    duration = float(seconds)
    if duration != duration or duration <= 0 or duration > MAX_BED_SECONDS:
        raise SoundtrackError("BED_DURATION_INVALID", "Original soundtrack duration must be between 0 and 120 seconds.")
    chosen_mood = str(mood or "bright").strip().lower()
    chosen_genre = str(genre or MOOD_GENRE.get(chosen_mood) or "").strip().lower()
    if chosen_genre not in GENRES:
        raise SoundtrackError("GENRE_INVALID", "Soundtrack genre must be hiphop, rnb, gospel, instrumental, or cinematic.")
    spec = GENRES[chosen_genre]
    try:
        bpm = int(spec["tempo"] if tempo is None else tempo)
    except (TypeError, ValueError, OverflowError) as exc:
        raise SoundtrackError("TEMPO_INVALID", "Soundtrack tempo must be a finite integer between 60 and 140.") from exc
    if bpm < 60 or bpm > 140:
        raise SoundtrackError("TEMPO_INVALID", "Soundtrack tempo must be between 60 and 140.")
    enabled = {"drums": True, "bass": True, "keys": True, "melody": True}
    if instruments:
        for key in enabled:
            if key in instruments:
                enabled[key] = bool(instruments[key])
    if not any(enabled.values()):
        raise SoundtrackError("INSTRUMENT_REQUIRED", "Enable at least one instrument.")
    notes = spec["scale"]
    rate = 24000
    frames = max(1, int(duration * rate))
    path.parent.mkdir(parents=True, exist_ok=True)
    beat = max(1, int(rate * 60 / bpm))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        payload = bytearray()
        for index in range(frames):
            t = index / rate
            step = int(t * bpm / 60) % len(notes)
            sample = 0.0
            # Beat-relative envelopes prevent abrupt note changes and clicks.
            phase = (index % beat) / beat
            bar = (index // (beat * 4)) % 4
            beat_number = (index // beat) % 4
            section = (index // (beat * 16)) % 3
            root = notes[bar % len(notes)]
            attack = min(1.0, phase * 40.0)
            release = min(1.0, (1.0 - phase) * 12.0)
            env = attack * release
            local_t = (index % beat) / rate
            if enabled["melody"]:
                freq = notes[step] * 2
                lead_gain = (0.07, 0.10, 0.05)[section]
                if chosen_genre == "cinematic":
                    lead_gain *= 0.65
                sample += lead_gain * env * (math.sin(2 * math.pi * freq * local_t) + 0.22 * math.sin(4 * math.pi * freq * local_t))
            if enabled["bass"]:
                sample += 0.15 * env * math.sin(2 * math.pi * root / 2 * local_t)
            if enabled["keys"]:
                for ratio in (1.0, 1.25 if chosen_genre in {"gospel", "instrumental"} else 1.2, 1.5):
                    sample += 0.025 * env * math.sin(2 * math.pi * root * ratio * local_t)
            if enabled["drums"]:
                kick_beats = (0,) if chosen_genre == "cinematic" else (0, 2)
                if beat_number in kick_beats and local_t < 0.18:
                    sample += 0.28 * math.exp(-local_t * 24) * math.sin(2 * math.pi * (48 * local_t + 65 * (1 - math.exp(-local_t * 30)) / 30))
                if beat_number in (1, 3) and local_t < 0.12:
                    noise = (((index * 1103515245 + 12345) >> 16) & 32767) / 16384 - 1
                    sample += 0.16 * noise * math.exp(-local_t * 38)
                subdivision = max(1, beat // (4 if chosen_genre == "hiphop" else 2))
                subdivision_index = (index % beat) // subdivision
                delay = int(subdivision * spec["swing"]) if subdivision_index % 2 else 0
                hat_t = ((index % subdivision) - delay) / rate
                if 0 <= hat_t < 0.035 and chosen_genre != "cinematic":
                    noise = (((index * 1664525 + 1013904223) >> 12) & 32767) / 16384 - 1
                    sample += 0.045 * noise * math.exp(-hat_t * 100)
            sample *= min(1.0, index / (rate * 0.015), (frames - 1 - index) / (rate * 0.08))
            payload.extend(struct.pack("<h", max(-32767, min(32767, int(sample * 32767)))))
        handle.writeframes(bytes(payload))
    return {
        "ok": True,
        "output_wav": str(path),
        "duration_seconds": duration,
        "mood": chosen_mood,
        "genre": chosen_genre,
        "tempo": bpm,
        "instruments": enabled,
        "original_music_generated": True,
        "sample_library_used": False,
        "paid_provider_charges": False,
        "preview_only": True,
        "commercial_approval": False,
        "mastering": False,
    }


def write_movie_score(path: Path, *, seconds: float) -> dict[str, Any]:
    """Original light orchestral-style synthesized bed, using the existing no-cost audio workflow."""
    duration = float(seconds)
    if not math.isfinite(duration) or not 0 < duration <= MAX_BED_SECONDS:
        raise SoundtrackError("BED_DURATION_INVALID", "Movie score duration must be up to 120 seconds.")
    rate = 24000
    chords = ((130.81,164.81,196.00,246.94),(110.00,130.81,164.81,220.00),
              (146.83,174.61,220.00,261.63),(98.00,146.83,196.00,246.94))
    beat = 60/84
    path.parent.mkdir(parents=True,exist_ok=True)
    payload = bytearray()
    for i in range(int(duration * rate)):
        t=i/rate
        chord=chords[int(t/(beat*8))%len(chords)]
        measure=(t%(beat*8))/(beat*8)
        pad_envelope=min(1.0,measure*8,(1-measure)*8)
        pad=sum(math.sin(2*math.pi*f*t)+.12*math.sin(4*math.pi*f*t) for f in chord[:3])*.027*pad_envelope
        step=int(t/(beat/2)); rel=t%(beat/2)
        tone=chord[(step*3+step//7)%4]*2
        pluck=.075*min(1,rel/.018)*math.exp(-rel*8)*(math.sin(2*math.pi*tone*rel)+.2*math.sin(4*math.pi*tone*rel))
        bass=.045*math.sin(2*math.pi*chord[0]/2*t)*pad_envelope
        fade=min(1,t/1.5,(duration-t)/2.5)
        sample=max(-.95,min(.95,(pad+pluck+bass)*max(0,fade)))
        payload.extend(struct.pack("<h",int(sample*32767)))
    with wave.open(str(path),"wb") as handle:
        handle.setnchannels(1);handle.setsampwidth(2);handle.setframerate(rate);handle.writeframes(payload)
    return {"ok": True, "output_wav": str(path), "duration_seconds": duration,
            "genre": "cinematic", "tempo": 84, "original_music_generated": True,
            "sample_library_used": False, "paid_provider_charges": False, "preview_only": True}


def write_original_lyrics(*, genre: str, theme: str = "the studio") -> dict[str, Any]:
    """Write original lyric lines in process. This does not call a paid lyric model."""
    chosen = str(genre or "instrumental").strip().lower()
    if chosen not in GENRES:
        raise SoundtrackError("GENRE_INVALID", "Lyrics need a supported soundtrack genre.")
    subject = " ".join(str(theme or "the studio").split())[:40] or "the studio"
    banks = {
        "hiphop": (
            f"Step in time, {subject} on the line",
            "Keep the pocket tight and the story clear",
            "Original bars, no borrowed hook",
            "Close the verse and leave the beat to ring",
        ),
        "rnb": (
            f"Hold the note, {subject} stays close",
            "Soft and steady through the evening air",
            "An original line for an open room",
            "Let the last phrase settle and stay",
        ),
        "gospel": (
            f"Lift the song, {subject} in the light",
            "Every voice can carry the refrain",
            "Original words for a gathered room",
            "Send the blessing out and home again",
        ),
        "instrumental": (
            f"No vocal, {subject} in the melody",
            "The lead line answers the low bass",
            "An original theme with room to breathe",
            "Resolve the phrase and let it end",
        ),
        "cinematic": (
            f"Open wide, {subject} on the horizon",
            "Low strings hold while the scene turns",
            "An original cue for the longer shot",
            "Fade the final chord into quiet",
        ),
    }
    lines = list(banks[chosen])
    return {
        "genre": chosen,
        "theme": subject,
        "lines": lines,
        "lyrics": "\n".join(lines),
        "original_lyrics": True,
        "paid_provider_charges": False,
    }


def pad_wav_to_seconds(source_wav: Path, output_wav: Path, seconds: float) -> Path:
    import subprocess

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    run = subprocess.run(
        [_ffmpeg(), "-y", "-i", str(source_wav), "-af", "apad", "-t", str(seconds), "-ac", "1", "-ar", "24000", str(output_wav)],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if run.returncode != 0 or not output_wav.is_file():
        raise SoundtrackError("PAD_FAILED", "Soundtrack could not be padded to the project duration.")
    return output_wav


def master_soundtrack(source_wav: Path, output_wav: Path) -> dict[str, Any]:
    """Local mix polish: high-pass, gentle compression, and a peak limit. Not a commercial master certification."""
    import subprocess

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    command = [
        _ffmpeg(),
        "-y",
        "-i",
        str(source_wav),
        "-af",
        "highpass=f=40,acompressor=threshold=-18dB:ratio=3:attack=15:release=180,alimiter=limit=0.89",
        "-ac",
        "1",
        "-ar",
        "24000",
        str(output_wav),
    ]
    run = subprocess.run(command, check=False, capture_output=True, text=True, timeout=90)
    if run.returncode != 0 or not output_wav.is_file() or output_wav.stat().st_size < 200:
        detail = (run.stderr or run.stdout or "master failed").strip().splitlines()
        raise SoundtrackError("MASTER_FAILED", (detail[-1] if detail else "Soundtrack mastering failed.")[:300])
    mp3 = output_wav.with_suffix(".mp3")
    encoded = subprocess.run(
        [_ffmpeg(), "-y", "-i", str(output_wav), "-codec:a", "libmp3lame", "-q:a", "4", str(mp3)],
        check=False,
        capture_output=True,
        text=True,
        timeout=90,
    )
    return {
        "ok": True,
        "output_wav": str(output_wav),
        "output_mp3": str(mp3) if encoded.returncode == 0 and mp3.is_file() else "",
        "mastering": True,
        "commercial_master_certified": False,
        "paid_provider_charges": False,
    }

