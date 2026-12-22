"""Commercial narration adapter. edge-tts is not a commercial production engine."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import wave
from pathlib import Path

ENGINE_NAME = "piper"
ENGINE_VERSION = "1.9.2"
DEFAULT_PRONUNCIATIONS = {
    "getamicor.com": "get AH mih kor dot com",
    "AMICOR": "AH mih kor",
    "VoiceLedger": "Voice Ledger",
    "Work & Revenue": "Work and Revenue",
    "Work and Revenue": "Work and Revenue",
}
VOICES = {
    "female": {
        "id": "en_US-kathleen-medium",
        "gender": "female",
        "model": "en_US-kathleen-medium.onnx",
        "config": "en_US-kathleen-medium.onnx.json",
        "card": "en_US-kathleen-medium.MODEL_CARD",
    },
    "male": {
        "id": "en_US-joe-medium",
        "gender": "male",
        "model": "en_US-joe-medium.onnx",
        "config": "en_US-joe-medium.onnx.json",
        "card": "en_US-joe-medium.MODEL_CARD",
    },
}
RATE_PERCENT = {
    "slow": -12,
    "natural": 0,
    "brisk": 12,
    "-12%": -12,
    "-8%": -8,
    "+0%": 0,
    "+8%": 8,
    "+12%": 12,
}


class NarrationError(RuntimeError):
    pass


def voice_dir() -> Path:
    configured = os.environ.get("PIPER_VOICE_DIR", "").strip()
    if configured:
        return Path(configured)
    windows_voices = Path.home() / "amicor-tools" / "piper-voices"
    if windows_voices.is_dir():
        return windows_voices
    return Path.home() / ".local" / "share" / "amicor" / "piper-voices"


def piper_command() -> list[str] | None:
    configured = os.environ.get("PIPER_BIN", "").strip()
    if configured:
        path = Path(configured)
        if path.is_file() and os.access(path, os.X_OK):
            return [str(path)]
        return None
    found = shutil.which("piper")
    if found:
        return [found]
    local = Path.home() / ".local" / "bin" / "piper"
    if local.is_file() and os.access(local, os.X_OK):
        return [str(local)]
    scripts = Path.home() / "AppData" / "Roaming" / "Python"
    if scripts.is_dir():
        for candidate in sorted(scripts.glob("Python*/Scripts/piper.exe")):
            if candidate.is_file():
                return [str(candidate)]
    return None


def piper_version() -> str:
    command = piper_command()
    if command is None:
        return ""
    try:
        output = subprocess.check_output([*command, "--version"], text=True, stderr=subprocess.STDOUT, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ""
    return output.strip()


def normalize_rate(value: object) -> int:
    text = str(value or "natural").strip().lower()
    if text in RATE_PERCENT:
        return RATE_PERCENT[text]
    match = re.fullmatch(r"([+-]?\d{1,2})%", text)
    if match:
        percent = int(match.group(1))
        if -20 <= percent <= 20:
            return percent
    raise NarrationError("speaking speed must be slow, natural, brisk, or a percent from -20 to 20")


def length_scale(rate_percent: int) -> float:
    speed = 1.0 + (rate_percent / 100.0)
    return round(1.0 / speed, 4)


def apply_pronunciation(text: str, pronunciations: dict[str, str] | None = None) -> str:
    spoken = str(text or "")
    mapping = dict(DEFAULT_PRONUNCIATIONS)
    if pronunciations:
        mapping.update({str(key): str(value) for key, value in pronunciations.items()})
    for source, replacement in sorted(mapping.items(), key=lambda item: len(item[0]), reverse=True):
        spoken = re.sub(re.escape(source), replacement, spoken, flags=re.I)
    return spoken


def select_voice(choice: object) -> dict[str, str]:
    key = str(choice or "female").strip().lower()
    if key in VOICES:
        return VOICES[key]
    for voice in VOICES.values():
        if voice["id"] == key:
            return voice
    raise NarrationError("voice must be female, male, en_US-kathleen-medium, or en_US-joe-medium")


def voice_files(choice: object) -> tuple[Path, Path, Path]:
    voice = select_voice(choice)
    root = voice_dir()
    return root / voice["model"], root / voice["config"], root / voice["card"]


def narration_blockers(choice: object = "female") -> list[str]:
    blockers: list[str] = []
    if piper_command() is None:
        blockers.append("Piper 1.9.2 is not installed")
    elif "1.9.2" not in piper_version():
        blockers.append("Installed Piper is not version 1.9.2")
    try:
        model, config, card = voice_files(choice)
    except NarrationError as exc:
        return [str(exc)]
    missing = [path.name for path in (model, config, card) if not path.is_file()]
    if missing:
        blockers.append("Commercial voice files are not installed: " + ", ".join(missing))
    return blockers


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        frames = handle.getnframes()
        rate = handle.getframerate()
    if rate <= 0 or frames <= 0:
        raise NarrationError(f"narration file has no audio: {path}")
    return frames / float(rate)


def synthesize_line(
    text: str,
    dest: Path,
    *,
    voice: object = "female",
    speech_rate: object = "natural",
    pronunciations: dict[str, str] | None = None,
) -> dict[str, object]:
    """Write a 48 kHz mono WAV with Piper. Does not call edge-tts."""
    blockers = narration_blockers(voice)
    if blockers:
        raise NarrationError("; ".join(blockers))
    command = piper_command()
    if command is None:
        raise NarrationError("Piper 1.9.2 is not installed")
    model, config, _card = voice_files(voice)
    spoken = apply_pronunciation(text, pronunciations)
    if not spoken.strip():
        raise NarrationError("narration text is empty")
    rate = normalize_rate(speech_rate)
    from commercial.production.tools import ensure_tool_path

    ensure_tool_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = dest.with_suffix(".piper.wav")
    subprocess.run(
        [
            *command,
            "--model",
            str(model),
            "--config",
            str(config),
            "--length-scale",
            str(length_scale(rate)),
            "--output_file",
            str(raw),
        ],
        input=spoken,
        text=True,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw), "-ac", "1", "-ar", "48000", str(dest)],
        check=True,
        capture_output=True,
    )
    raw.unlink(missing_ok=True)
    return {
        "engine": ENGINE_NAME,
        "engine_version": ENGINE_VERSION,
        "voice": select_voice(voice)["id"],
        "spoken": spoken,
        "speech_rate_percent": rate,
        "duration_seconds": round(wav_duration(dest), 3),
        "path": str(dest),
    }
