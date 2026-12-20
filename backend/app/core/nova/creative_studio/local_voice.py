"""Local Piper narration with public-domain English voices.

The pinned engine is the archived MIT Piper release. Current GPL Piper builds
are not used. Voice rights come from each model's MODEL_CARD. Generated audio
is not treated as cleared unless both records are present.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.natural_performance import (
    TARGET_WPM_MAX,
    TARGET_WPM_MIN,
    verify_narration_audio,
    word_count,
)
from app.core.nova.creative_studio.pipeline_verify import _ffmpeg_bin
from app.core.nova.creative_studio.pronunciation import apply_pronunciation, caption_keeps_brand

ENGINE_ID = "piper-local"
ENGINE_RELEASE = "rhasspy/piper 2023.11.14-2"
ENGINE_LICENSE = "MIT"
ENGINE_LICENSE_URL = "https://github.com/rhasspy/piper/blob/master/LICENSE.md"
PHONEMIZER_NOTE = (
    "The archived Piper binary phonemizes with bundled espeak-ng, which is GPL-3.0. "
    "The narration file is the deliverable. Redistributing the engine bundle needs a separate license review."
)

VOICES = {
    "en_US-ljspeech-medium": {
        "id": "en_US-ljspeech-medium",
        "label": "LJ Speech · female",
        "gender": "female",
        "language": "en-US",
        "dataset": "LJ Speech Dataset",
        "dataset_url": "https://keithito.com/LJ-Speech-Dataset/",
        "voice_license": "public-domain",
        "commercial_use": True,
        "attribution_required": False,
        "model_card_url": "https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/ljspeech/medium/MODEL_CARD",
    },
    "en_US-norman-medium": {
        "id": "en_US-norman-medium",
        "label": "Norman · male",
        "gender": "male",
        "language": "en-US",
        "dataset": "LibriVox recordings compiled for this voice",
        "dataset_url": "https://librivox.org",
        "voice_license": "public-domain",
        "commercial_use": True,
        "attribution_required": False,
        "model_card_url": "https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/norman/medium/MODEL_CARD",
    },
}

REJECTED_ENGINES = {
    "edge-tts": "No explicit commercial redistribution license.",
    "espeak-ng": "GPL engine. Commercial completion stays blocked for GPL narration.",
    "piper-gpl": "Current Piper engine releases are GPL-3.0-or-later.",
    "en_US-lessac-medium": "Lessac Blizzard 2013 license excludes commercial voice synthesis.",
    "en_US-amy-medium": "Dataset license is undocumented.",
    "en_US-hfc_female-medium": "CC BY-NC-SA, non-commercial.",
}


def voice_root() -> Path:
    configured = str(os.getenv("NOVA_CREATIVE_VOICE_MODEL_DIR") or "").strip()
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[4] / "data" / "nova-creative-voices"


def piper_bin() -> Path:
    configured = str(os.getenv("NOVA_CREATIVE_PIPER_BIN") or "").strip()
    if configured:
        return Path(configured)
    return voice_root() / "piper" / "piper"


def voice_catalog() -> dict[str, Any]:
    root = voice_root()
    voices = []
    for voice in VOICES.values():
        model = root / f"{voice['id']}.onnx"
        card = root / f"{voice['id']}.MODEL_CARD"
        voices.append({
            **voice,
            "model_present": model.is_file(),
            "model_card_present": card.is_file(),
            "ready": model.is_file() and card.is_file() and piper_bin().is_file(),
        })
    return {
        "engine": ENGINE_ID,
        "engine_release": ENGINE_RELEASE,
        "engine_license": ENGINE_LICENSE,
        "engine_license_url": ENGINE_LICENSE_URL,
        "phonemizer_note": PHONEMIZER_NOTE,
        "languages": ["en-US"],
        "voices": voices,
        "rejected": REJECTED_ENGINES,
        "paid_api": False,
        "video_generation_blocked": True,
    }


def _voice_or_error(voice_id: str, language: str) -> dict[str, Any]:
    voice = VOICES.get(str(voice_id or "").strip())
    if voice is None:
        raise ValueError("Choose a listed female or male voice.")
    if str(language or "en-US") != voice["language"]:
        raise ValueError("This local voice set currently supports en-US only.")
    return voice


def length_scale_for_speed(speed: float) -> float:
    rate = float(speed)
    if rate < 0.8 or rate > 1.25:
        raise ValueError("Speech speed must be between 0.80 and 1.25.")
    return round(1.0 / rate, 3)


def synthesize_local_voice(
    script: str,
    dest: Path,
    *,
    voice_id: str,
    language: str = "en-US",
    speed: float = 1.0,
) -> dict[str, Any]:
    voice = _voice_or_error(voice_id, language)
    binary = piper_bin()
    model = voice_root() / f"{voice['id']}.onnx"
    config = voice_root() / f"{voice['id']}.onnx.json"
    card = voice_root() / f"{voice['id']}.MODEL_CARD"
    if not binary.is_file() or not model.is_file() or not config.is_file() or not card.is_file():
        raise FileNotFoundError("The local voice engine or its public-domain model card is not installed.")
    card_text = card.read_text(encoding="utf-8", errors="replace").lower()
    if "public domain" not in card_text:
        raise ValueError("Voice model card does not record a public-domain license.")
    pronounced = apply_pronunciation(script)
    spoken = pronounced["spoken_script"]
    if "AMICOR" in pronounced["caption_script"] and not caption_keeps_brand(pronounced["caption_script"]):
        raise ValueError("Captions must keep AMICOR and must not show the spoken respelling.")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = dest.with_suffix(".raw.wav")
    run = subprocess.run(
        [
            str(binary),
            "--model", str(model),
            "--config", str(config),
            "--length_scale", str(length_scale_for_speed(speed)),
            "--sentence_silence", "0.22",
            "--output_file", str(raw),
        ],
        input=spoken,
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    if run.returncode != 0 or not raw.is_file():
        raise RuntimeError((run.stderr or "Local voice synthesis failed.")[:300])
    normalized = subprocess.run(
        [
            _ffmpeg_bin(), "-y", "-i", str(raw),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "24000", "-ac", "1", str(dest),
        ],
        capture_output=True,
        timeout=40,
        check=False,
    )
    raw.unlink(missing_ok=True)
    if normalized.returncode != 0 or not dest.is_file():
        raise RuntimeError("Narration loudness normalization failed.")
    checks = verify_narration_audio(dest, script)
    duration = float(checks.get("duration_seconds") or 0.0)
    wpm = round(word_count(script) / (duration / 60.0), 1) if duration else None
    return {
        "engine": ENGINE_ID,
        "engine_release": ENGINE_RELEASE,
        "engine_license": ENGINE_LICENSE,
        "voice": voice,
        "spoken_script": spoken,
        "caption_script": pronounced["caption_script"],
        "pronunciation": pronounced["applied"],
        "language": language,
        "speed": float(speed),
        "wav_path": str(dest),
        "sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
        "audio_checks": checks,
        "words_per_minute": wpm,
        "conversational_pace": bool(wpm and TARGET_WPM_MIN <= wpm <= TARGET_WPM_MAX),
        "license": "commercial-cleared",
        "voice_license": voice["voice_license"],
        "commercial_redistribution": True,
        "phonemizer_note": PHONEMIZER_NOTE,
        "paid_provider_charges": False,
        "video_generation_blocked": True,
    }


def piper_phonemes(text: str, voice_id: str = "en_US-ljspeech-medium") -> str:
    binary = piper_bin()
    model = voice_root() / f"{voice_id}.onnx"
    if not binary.is_file() or not model.is_file():
        raise FileNotFoundError("The local voice engine is not installed.")
    run = subprocess.run(
        [str(binary), "--model", str(model), "--output_file", "/tmp/nova-phoneme-check.wav", "--debug"],
        input=text,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    match = re_search_phonemes((run.stderr or "") + (run.stdout or ""))
    if not match:
        raise RuntimeError("Piper did not report phonemes.")
    return match


def re_search_phonemes(debug_text: str) -> str:
    import re

    match = re.search(r"to ids: (.+)", debug_text)
    return match.group(1).strip() if match else ""


def verify_amicor_pronunciation(voice_id: str = "en_US-ljspeech-medium") -> dict[str, Any]:
    pronounced = apply_pronunciation("Welcome to AMICOR.")
    phonemes = piper_phonemes(pronounced["spoken_script"], voice_id)
    letter_names = "eɪˈeɪtʃ" in phonemes or "ˌeɪˈeɪtʃ" in phonemes
    expected = "ɑː" in phonemes and "mˈɪ" in phonemes and "kˈɔ" in phonemes
    return {
        "caption_script": pronounced["caption_script"],
        "spoken_script": pronounced["spoken_script"],
        "approved_pronunciation": "AH-mih-kor",
        "phonemes": phonemes,
        "caption_preserves_amicor": caption_keeps_brand(pronounced["caption_script"]),
        "spoken_as_letter_names": letter_names,
        "matches_ah_mih_kor": bool(expected and not letter_names),
    }


def dialogue_voice_pair(female_voice: str = "en_US-ljspeech-medium", male_voice: str = "en_US-norman-medium") -> dict[str, Any]:
    female = VOICES.get(female_voice)
    male = VOICES.get(male_voice)
    if not female or female["gender"] != "female" or not male or male["gender"] != "male":
        raise ValueError("Two-character scenes need one female voice and one male voice.")
    return {
        "female": female,
        "male": male,
        "separate_voices": female["id"] != male["id"],
        "engine": ENGINE_ID,
    }
