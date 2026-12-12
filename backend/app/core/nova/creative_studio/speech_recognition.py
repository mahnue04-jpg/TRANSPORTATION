"""Independent speech recognition for Creative Studio narration QA.

Uses local Vosk ASR. Never treats TTS input text as proof of spoken quality.
Automated coverage alone cannot approve narration — owner listening is required.
"""

from __future__ import annotations

import json
import os
import wave
from pathlib import Path
from typing import Any


DEFAULT_VOSK_MODEL = os.environ.get(
    "NOVA_VOSK_MODEL_PATH",
    "/tmp/vosk-models/vosk-model-small-en-us-0.15",
)


def vosk_available(model_path: str | None = None) -> bool:
    path = Path(model_path or DEFAULT_VOSK_MODEL)
    try:
        from vosk import Model  # noqa: F401
    except Exception:
        return False
    return path.is_dir()


def transcribe_wav(
    wav_path: str | Path,
    *,
    model_path: str | None = None,
) -> dict[str, Any]:
    """Transcribe a PCM WAV with Vosk. Returns transcript + word timings when available."""
    from vosk import KaldiRecognizer, Model, SetLogLevel

    SetLogLevel(-1)
    path = Path(wav_path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    model_dir = Path(model_path or DEFAULT_VOSK_MODEL)
    if not model_dir.is_dir():
        raise FileNotFoundError(f"Vosk model missing: {model_dir}")

    # Ensure mono 16k for vosk small model
    work = path
    tmp = path.with_suffix(".vosk16k.wav")
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
    if sr != 16000 or ch != 1 or sw != 2:
        import subprocess

        from .voice_engine import _ffmpeg_bin

        subprocess.run(
            [
                _ffmpeg_bin(),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(path),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-sample_fmt",
                "s16",
                str(tmp),
            ],
            check=True,
            capture_output=True,
        )
        work = tmp

    model = Model(str(model_dir))
    words: list[dict[str, Any]] = []
    parts: list[str] = []
    with wave.open(str(work), "rb") as wf:
        rec = KaldiRecognizer(model, wf.getframerate())
        rec.SetWords(True)
        while True:
            data = wf.readframes(4000)
            if not data:
                break
            if rec.AcceptWaveform(data):
                chunk = json.loads(rec.Result())
                if chunk.get("text"):
                    parts.append(chunk["text"])
                for w in chunk.get("result") or []:
                    words.append(
                        {
                            "word": w.get("word"),
                            "start": w.get("start"),
                            "end": w.get("end"),
                            "conf": w.get("conf"),
                            "source": "vosk_asr",
                        }
                    )
        final = json.loads(rec.FinalResult())
        if final.get("text"):
            parts.append(final["text"])
        for w in final.get("result") or []:
            words.append(
                {
                    "word": w.get("word"),
                    "start": w.get("start"),
                    "end": w.get("end"),
                    "conf": w.get("conf"),
                    "source": "vosk_asr",
                }
            )

    if work == tmp and tmp.exists():
        try:
            tmp.unlink()
        except Exception:
            pass

    transcript = " ".join(parts).strip()
    return {
        "schema": "nova_asr_transcript_v1",
        "engine": "vosk",
        "model_path": str(model_dir),
        "audio_path": str(path),
        "transcript": transcript,
        "words": words,
        "word_count": len(words),
        "independent_of_tts_input": True,
        "not_owner_listening_substitute": True,
    }
