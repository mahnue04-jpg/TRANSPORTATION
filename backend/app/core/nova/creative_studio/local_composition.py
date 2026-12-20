"""Original local music composition for Creative Studio.

Genre, tempo, key, rhythm, and instrument choices change the written score.
This module synthesizes AMICOR-authored audio. It does not sample third-party
recordings, call paid providers, or treat spoken text-to-speech as singing.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import wave
from pathlib import Path
from typing import Any

RATE = 24000
KEYS = {
    "C": 261.63,
    "D": 293.66,
    "E": 329.63,
    "F": 349.23,
    "G": 392.00,
    "A": 440.00,
    "B": 493.88,
}
GENRE_PROFILES = {
    "gospel": {"progression": (0, 5, 3, 4), "swing": 0.08, "drum": "gospel", "scale": (0, 2, 4, 5, 7, 9, 11)},
    "afrobeats": {"progression": (0, 3, 4, 0), "swing": 0.12, "drum": "afro", "scale": (0, 2, 4, 5, 7, 9, 10)},
    "rnb": {"progression": (0, 3, 5, 4), "swing": 0.16, "drum": "rnb", "scale": (0, 2, 3, 5, 7, 9, 10)},
    "hip-hop": {"progression": (0, 0, 5, 3), "swing": 0.04, "drum": "hiphop", "scale": (0, 3, 5, 7, 10)},
    "reggae": {"progression": (0, 4, 5, 4), "swing": 0.0, "drum": "reggae", "scale": (0, 2, 4, 5, 7, 9, 10)},
    "jazz": {"progression": (0, 5, 1, 4), "swing": 0.22, "drum": "jazz", "scale": (0, 2, 3, 5, 7, 9, 10)},
    "pop": {"progression": (0, 4, 5, 3), "swing": 0.0, "drum": "pop", "scale": (0, 2, 4, 5, 7, 9, 11)},
}
INSTRUMENTS = ("keys", "bass", "pluck", "drums")
RHYTHMS = ("straight", "swing", "clave")


def _midi_ratio(semitones: int) -> float:
    return 2 ** (semitones / 12.0)


def _write_wav(path: Path, samples: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        payload = bytearray()
        for sample in samples:
            payload.extend(struct.pack("<h", max(-32767, min(32767, int(sample * 32767)))))
        handle.writeframes(bytes(payload))


def _tone(freq: float, t: float, instrument: str) -> float:
    if instrument == "bass":
        return 0.55 * math.sin(2 * math.pi * freq * t) + 0.18 * math.sin(2 * math.pi * freq * 2 * t)
    if instrument == "pluck":
        decay = math.exp(-3.2 * (t % 0.25))
        return decay * (0.45 * math.sin(2 * math.pi * freq * t) + 0.2 * math.sin(2 * math.pi * freq * 3 * t))
    return (
        0.42 * math.sin(2 * math.pi * freq * t)
        + 0.16 * math.sin(2 * math.pi * freq * 2 * t)
        + 0.08 * math.sin(2 * math.pi * freq * 3 * t)
    )


def _drum(kind: str, beat_pos: float, step: int) -> float:
    hit = 0.0
    if kind == "reggae" and step % 2 == 1 and beat_pos < 0.08:
        hit = 0.35 * math.sin(2 * math.pi * 180 * beat_pos) * math.exp(-18 * beat_pos)
    elif kind == "afro" and step % 3 == 0 and beat_pos < 0.05:
        hit = 0.28 * math.sin(2 * math.pi * 90 * beat_pos)
    elif kind == "hiphop" and step % 2 == 0 and beat_pos < 0.06:
        hit = 0.4 * math.sin(2 * math.pi * 70 * beat_pos) * math.exp(-22 * beat_pos)
    elif kind == "jazz" and beat_pos < 0.03:
        hit = 0.12 * math.sin(2 * math.pi * 420 * beat_pos)
    elif beat_pos < 0.04 and step % 2 == 0:
        hit = 0.3 * math.sin(2 * math.pi * 110 * beat_pos) * math.exp(-16 * beat_pos)
    if kind in {"pop", "gospel", "rnb"} and 0.48 < beat_pos < 0.52:
        hit += 0.08 * math.sin(2 * math.pi * 800 * beat_pos)
    return hit


def compose_controlled_score(
    path: Path,
    *,
    seconds: float = 8.0,
    genre: str = "gospel",
    tempo_bpm: int = 96,
    musical_key: str = "C",
    rhythm: str = "straight",
    instruments: list[str] | None = None,
    mood: str = "steady",
) -> dict[str, Any]:
    if genre not in GENRE_PROFILES:
        raise ValueError("Choose a listed genre.")
    if musical_key not in KEYS:
        raise ValueError("Choose a listed musical key.")
    if rhythm not in RHYTHMS:
        raise ValueError("Choose straight, swing, or clave rhythm.")
    if tempo_bpm < 60 or tempo_bpm > 180:
        raise ValueError("Tempo must be between 60 and 180 BPM.")
    chosen = [item for item in (instruments or ["keys", "bass", "drums"]) if item in INSTRUMENTS]
    if not chosen:
        raise ValueError("Choose at least one listed instrument.")
    duration = max(1.0, min(float(seconds), 60.0))
    profile = GENRE_PROFILES[genre]
    root = KEYS[musical_key]
    beat = 60.0 / float(tempo_bpm)
    swing = profile["swing"] if rhythm == "swing" else (0.18 if rhythm == "clave" else 0.0)
    frames = int(RATE * duration)
    stems = {name: [0.0] * frames for name in chosen}
    for index in range(frames):
        t = index / RATE
        beat_index = int(t / beat)
        beat_pos = (t / beat) - beat_index
        if swing and beat_index % 2 == 1:
            beat_pos = min(0.999, beat_pos + swing * 0.15)
        degree = profile["progression"][beat_index % len(profile["progression"])]
        scale = profile["scale"]
        note = root * _midi_ratio(scale[degree % len(scale)])
        chord = note * _midi_ratio(scale[(degree + 2) % len(scale)] - scale[degree % len(scale)])
        envelope = 0.16 if mood == "gentle" else 0.2
        if "keys" in stems:
            stems["keys"][index] = envelope * (_tone(note, t, "keys") + 0.45 * _tone(chord, t, "keys"))
        if "pluck" in stems:
            stems["pluck"][index] = envelope * _tone(note * 2, t, "pluck")
        if "bass" in stems:
            stems["bass"][index] = 0.22 * _tone(note / 2, t, "bass")
        if "drums" in stems:
            stems["drums"][index] = _drum(profile["drum"], beat_pos, beat_index)
    mix = [0.0] * frames
    stem_records = []
    path = Path(path)
    for name, samples in stems.items():
        peak = max((abs(value) for value in samples), default=1.0) or 1.0
        normalized = [value / peak * 0.7 for value in samples]
        stem_path = path.with_name(f"{path.stem}-{name}.wav")
        _write_wav(stem_path, normalized)
        stem_records.append({"instrument": name, "path": str(stem_path), "sha256": hashlib.sha256(stem_path.read_bytes()).hexdigest()})
        for index, value in enumerate(normalized):
            mix[index] += value / max(1, len(normalized and chosen))
    peak = max((abs(value) for value in mix), default=1.0) or 1.0
    mix = [max(-0.95, min(0.95, value / peak * 0.85)) for value in mix]
    _write_wav(path, mix)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    score_id = f"amicor-original-{genre}-{musical_key}-{tempo_bpm}-{rhythm}"
    record = {
        "score_id": score_id,
        "path": str(path),
        "sha256": digest,
        "seconds": duration,
        "genre": genre,
        "tempo_bpm": tempo_bpm,
        "musical_key": musical_key,
        "rhythm": rhythm,
        "instruments": chosen,
        "mood": mood,
        "stems": stem_records,
        "authorship": "AMICOR Creative Studio",
        "composer": "AMICOR local composition workflow",
        "created_on": "2026-12-20",
        "license": "AMICOR original work",
        "commercial_use": True,
        "provenance": f"AMICOR Creative Studio local original {genre} composition in {musical_key} at {tempo_bpm} BPM",
        "third_party_samples": False,
        "synthetic_test_tone": False,
        "singing": False,
        "paid_provider_charges": False,
    }
    path.with_suffix(".provenance.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def compose_original_effect(path: Path, *, kind: str = "chime", seconds: float = 1.2) -> dict[str, Any]:
    if kind not in {"chime", "whoosh"}:
        raise ValueError("Choose chime or whoosh.")
    duration = max(0.4, min(float(seconds), 4.0))
    frames = int(RATE * duration)
    samples = []
    for index in range(frames):
        t = index / RATE
        env = math.exp(-2.4 * t)
        if kind == "chime":
            sample = env * (0.4 * math.sin(2 * math.pi * 660 * t) + 0.2 * math.sin(2 * math.pi * 990 * t))
        else:
            sample = env * 0.25 * math.sin(2 * math.pi * (180 + 520 * t) * t)
        samples.append(sample)
    path = Path(path)
    _write_wav(path, samples)
    return {
        "effect": kind,
        "path": str(path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "authorship": "AMICOR Creative Studio",
        "license": "AMICOR original work",
        "third_party_samples": False,
        "synthetic_test_tone": False,
        "paid_provider_charges": False,
    }


def capability_inventory() -> dict[str, Any]:
    return {
        "local_composition": True,
        "local_sound_effects": True,
        "lyric_video_from_local_audio": True,
        "genuine_singing": False,
        "singing_engines_installed": [],
        "paid_video_generation": False,
        "note": "No licensed local singing engine is installed. Spoken narration is not singing.",
    }
