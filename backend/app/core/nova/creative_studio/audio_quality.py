"""Audio quality validation for Creative Studio master narration.

Detects cut-offs, unexpected silence, repeated words, incomplete sentences,
and missing audio — before any final video render.
"""

from __future__ import annotations

import re
import wave
from pathlib import Path
from typing import Any

from .av_sync_pipeline import measure_speech_bounds


def _load_pcm16(path: Path) -> tuple[int, bytes]:
    with wave.open(str(path), "rb") as wf:
        if wf.getsampwidth() != 2:
            raise ValueError("wav_must_be_pcm16")
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    return sr, raw


def detect_repeated_words(transcript: str, *, min_run: int = 3) -> list[dict[str, Any]]:
    words = [w.lower().strip(".,!?;:") for w in re.findall(r"\S+", transcript or "")]
    defects: list[dict[str, Any]] = []
    i = 0
    while i < len(words):
        j = i + 1
        while j < len(words) and words[j] == words[i] and words[i]:
            j += 1
        run = j - i
        if run >= min_run:
            defects.append({"code": "repeated_word_run", "word": words[i], "count": run, "index": i})
        i = j
    # Adjacent duplicate pairs (same word twice when not intentional emphasis short words)
    for idx in range(len(words) - 1):
        if words[idx] and words[idx] == words[idx + 1] and len(words[idx]) > 3:
            defects.append({"code": "adjacent_repeat", "word": words[idx], "index": idx})
    return defects


def detect_incomplete_sentences(transcript: str) -> list[dict[str, Any]]:
    text = " ".join(str(transcript or "").split())
    if not text:
        return [{"code": "empty_transcript", "severity": "critical"}]
    defects: list[dict[str, Any]] = []
    # Trailing conjunction / cut mid-thought
    if re.search(r"\b(and|or|but|with|to|for|the|a|an)\s*$", text, re.I):
        defects.append({"code": "trailing_conjunction", "severity": "high", "tail": text[-40:]})
    # No terminal punctuation on multi-clause scripts
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if len(text.split()) >= 8 and not re.search(r"[.!?]$", text):
        defects.append({"code": "missing_terminal_punctuation", "severity": "medium"})
    for s in sentences:
        if len(s.split()) >= 4 and not re.search(r"[.!?]$", s) and s is sentences[-1]:
            # last fragment without end mark already covered; skip
            pass
        # Very short dangling fragment after a period
    if sentences and len(sentences[-1].split()) <= 2 and not re.search(r"[.!?]$", text):
        defects.append({"code": "dangling_fragment", "severity": "high", "fragment": sentences[-1]})
    return defects


def detect_mid_word_cuts(word_timestamps: list[dict[str, Any]], scene_cuts: list[float] | None = None) -> list[dict[str, Any]]:
    defects: list[dict[str, Any]] = []
    for cut in scene_cuts or []:
        for w in word_timestamps:
            start = float(w.get("start") or 0.0)
            end = float(w.get("end") or start)
            if start < cut < end - 0.02:
                defects.append(
                    {
                        "code": "word_cut_at_scene",
                        "severity": "critical",
                        "word": w.get("word"),
                        "cut": cut,
                        "start": start,
                        "end": end,
                    }
                )
    # Abrupt end: last word shorter than typical when next would be expected
    if word_timestamps:
        last = word_timestamps[-1]
        dur = float(last.get("end") or 0) - float(last.get("start") or 0)
        token = str(last.get("word") or "")
        if len(token) >= 6 and dur < 0.08:
            defects.append({"code": "truncated_final_word", "severity": "high", "word": token, "duration": dur})
    return defects


def validate_master_audio(
    *,
    wav_path: str | Path,
    display_script: str,
    spoken_transcript: str,
    word_timestamps: list[dict[str, Any]] | None = None,
    scene_cuts: list[float] | None = None,
    max_leading_silence_s: float = 0.8,
    max_trailing_silence_s: float = 1.2,
    max_internal_silence_s: float = 1.5,
) -> dict[str, Any]:
    path = Path(wav_path)
    defects: list[dict[str, Any]] = []
    if not path.is_file() or path.stat().st_size < 64:
        return {
            "schema": "nova_audio_quality_v1",
            "passed": False,
            "defects": [{"code": "missing_audio", "severity": "critical"}],
            "ready_for_video": False,
        }

    try:
        bounds = measure_speech_bounds(path)
    except Exception as exc:  # noqa: BLE001
        return {
            "schema": "nova_audio_quality_v1",
            "passed": False,
            "defects": [{"code": "audio_unreadable", "severity": "critical", "detail": str(exc)}],
            "ready_for_video": False,
        }

    if bounds.active_seconds < 0.35:
        defects.append({"code": "no_speech_detected", "severity": "critical"})
    if bounds.speech_start > max_leading_silence_s:
        defects.append(
            {
                "code": "unexpected_leading_silence",
                "severity": "medium",
                "seconds": round(bounds.speech_start, 3),
            }
        )
    if bounds.silence_tail_seconds > max_trailing_silence_s:
        defects.append(
            {
                "code": "unexpected_trailing_silence",
                "severity": "high",
                "seconds": round(bounds.silence_tail_seconds, 3),
            }
        )

    # Internal silence gaps from word timestamps
    words = list(word_timestamps or [])
    for a, b in zip(words, words[1:]):
        gap = float(b.get("start") or 0) - float(a.get("end") or 0)
        if gap >= max_internal_silence_s:
            defects.append(
                {
                    "code": "internal_silence_gap",
                    "severity": "high",
                    "gap": round(gap, 3),
                    "after": a.get("word"),
                    "before": b.get("word"),
                }
            )

    defects.extend(detect_repeated_words(spoken_transcript or display_script))
    defects.extend(detect_incomplete_sentences(spoken_transcript or display_script))
    defects.extend(detect_mid_word_cuts(words, scene_cuts))

    # Script coverage: spoken should cover key content words from display script
    display_tokens = {
        w.lower().strip(".,!?;:")
        for w in re.findall(r"\S+", display_script or "")
        if len(w) > 3
    }
    spoken_tokens = {
        w.lower().strip(".,!?;:")
        for w in re.findall(r"\S+", spoken_transcript or "")
        if len(w) > 3
    }
    # Phonetic forms may replace brand words — map common ones
    for phonetic in ("ah-mih-kor", "amicor"):
        if phonetic in spoken_tokens or "am" in spoken_tokens:
            display_tokens.discard("amicor")
    missing = sorted(display_tokens - spoken_tokens)
    # Allow phonetic brand substitution
    missing = [m for m in missing if m not in {"amicor", "getamicor.com"}]
    if missing and len(missing) > max(2, len(display_tokens) // 5):
        defects.append({"code": "script_coverage_low", "severity": "high", "missing_sample": missing[:12]})

    critical = [d for d in defects if d.get("severity") == "critical" or d.get("code") in {
        "missing_audio",
        "no_speech_detected",
        "word_cut_at_scene",
        "repeated_word_run",
    }]
    high = [d for d in defects if d.get("severity") == "high"]
    passed = len(critical) == 0 and len(high) == 0
    return {
        "schema": "nova_audio_quality_v1",
        "passed": passed,
        "ready_for_video": passed,
        "defects": defects,
        "speech_bounds": bounds.as_dict(),
        "voice_consistency_note": "Caller must keep the same voice_catalog_id for the full production.",
    }
