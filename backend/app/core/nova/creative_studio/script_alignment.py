"""Verify spoken narration against the approved display script.

IMPORTANT: Comparing TTS *input* text to the display script is NOT acceptance.
Independent ASR (and owner listening) are required. Automated coverage alone
must never mark narration as successful.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .brand_pronunciation import caption_text


_STOP = {
    "a", "an", "the", "and", "or", "to", "of", "for", "in", "on", "at", "is", "are",
    "with", "your", "you", "our", "we", "it", "as", "by", "from",
}


def _tokens(text: str) -> list[str]:
    return [w.lower().strip(".,!?;:\"'()[]") for w in re.findall(r"\S+", text or "") if w.strip(".,!?;:\"'()[]")]


def _content_tokens(text: str) -> list[str]:
    return [t for t in _tokens(text) if t and t not in _STOP]


def normalize_brand_hearing(text: str) -> str:
    """Map common ASR/phonetic hearings of AMICOR / getamicor.com toward brand tokens."""
    t = " ".join(str(text or "").split())
    # Domain forms first
    t = re.sub(
        r"\bget\s+(?:am\s*i+\s*cor|amicor|am\s+ih\s+core|ah\s*mih\s*kor|a\s*me\s*core)\s+(?:dot|\.)\s*com\b",
        "getamicor.com",
        t,
        flags=re.I,
    )
    t = re.sub(r"\bgetamicor\s*(?:dot|\.)\s*com\b", "getamicor.com", t, flags=re.I)
    t = re.sub(
        r"\b(?:am\s+ih\s+core|ah-?mih-?kor|am\s*i+\s*cor|a\s*me\s*cor|ami\s*cor|amicore|ammicor|amakor|ammihcore)\b",
        "amicor",
        t,
        flags=re.I,
    )
    # Vosk often hears "am a core" for Ammicor / AM-ih-core intent
    t = re.sub(r"\bam\s+a\s+core\b", "amicor", t, flags=re.I)
    t = re.sub(r"\bam\s+a\s+court\b", "amicor", t, flags=re.I)
    t = re.sub(r"\bamy\s+core\b", "amicor", t, flags=re.I)
    t = re.sub(r"\bget\s+amicor\s+dot\s+com\b", "getamicor.com", t, flags=re.I)
    return t


def compare_transcript_to_script(
    *,
    display_script: str,
    asr_transcript: str,
    asr_words: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Strict comparison of independent ASR output vs approved display script."""
    display = caption_text(display_script)
    expected = _content_tokens(display)
    heard_raw = " ".join(str(asr_transcript or "").split())
    heard_norm = normalize_brand_hearing(heard_raw)
    got = _content_tokens(heard_norm)

    missing: list[str] = []
    bag = list(got)
    for w in expected:
        if w in bag:
            bag.remove(w)
        else:
            missing.append(w)
    extras = bag  # leftovers may be substitutions/hallucinations

    # Substitutions: expected words not heard, with extras present
    substitutions = []
    if missing and extras:
        for m, e in zip(missing, extras):
            substitutions.append({"expected": m, "heard_extra": e})

    repeats = []
    st = _tokens(heard_norm)
    for i in range(len(st) - 1):
        if st[i] == st[i + 1] and len(st[i]) > 2:
            repeats.append({"word": st[i], "index": i})

    truncated = []
    for w in asr_words or []:
        token = str(w.get("word") or "")
        start = float(w.get("start") or 0)
        end = float(w.get("end") or start)
        if len(token) >= 5 and 0 < (end - start) < 0.09:
            truncated.append({"word": token, "duration": round(end - start, 3)})

    # Brand-specific hearing checks
    brand_checks = {
        "amicor_heard": bool(re.search(r"\bamicor\b", heard_norm, re.I)),
        "nova_after_amicor": bool(re.search(r"\bamicor\s+nova\b", heard_norm, re.I)),
        "getamicor_com_heard": "getamicor.com" in heard_norm.lower()
        or bool(re.search(r"\bget\s+amicor\b.*\bcom\b", heard_norm, re.I)),
    }

    coverage = 1.0 if not expected else max(0.0, 1.0 - (len(missing) / len(expected)))
    # ASR metrics inform defects — NEVER auto-approve
    return {
        "schema": "nova_asr_script_alignment_v1",
        "display_script": display,
        "asr_transcript_raw": heard_raw,
        "asr_transcript_normalized": heard_norm,
        "expected_content_words": expected,
        "heard_content_words": got,
        "missing_words": missing,
        "extra_or_substituted_words": extras,
        "substitutions_sample": substitutions[:20],
        "repeated_adjacent": repeats,
        "truncated_short_words": truncated,
        "brand_checks": brand_checks,
        "coverage": round(coverage, 4),
        "asr_metrics_only": True,
        "passed_automated": False,  # owner listening required
        "ready_for_full_commercial": False,
        "blocks_full_commercial_until_owner_approval": True,
        "cannot_approve_from_coverage_alone": True,
    }


def verify_script_words(
    *,
    display_script: str,
    spoken_transcript: str,
    word_timestamps: list[dict[str, Any]] | None = None,
    source: str = "unknown",
) -> dict[str, Any]:
    """Backward-compatible wrapper.

    If ``source`` is TTS input / proportional estimates, mark as non-authoritative.
    """
    authoritative = source in {"vosk_asr", "asr", "independent_asr"}
    cmp = compare_transcript_to_script(
        display_script=display_script,
        asr_transcript=spoken_transcript,
        asr_words=word_timestamps,
    )
    cmp["source"] = source
    cmp["authoritative_asr"] = authoritative
    if not authoritative:
        cmp["false_positive_warning"] = (
            "This comparison used non-ASR text (often the TTS input). "
            "Prior 100% coverage scores were invalid for listening quality because they "
            "checked intended phonetics, not independently recognized speech."
        )
        cmp["coverage_is_not_acceptance"] = True
        cmp["passed"] = False
        cmp["passed_automated"] = False
    else:
        cmp["passed"] = False  # still require owner listen
        cmp["coverage_is_not_acceptance"] = True
    return cmp


def false_positive_root_cause() -> dict[str, Any]:
    return {
        "schema": "nova_coverage_false_positive_rca_v1",
        "what_happened": (
            "Word-coverage tests compared the display script to the TTS *spoken_script* "
            "input after normalizing 'AM ih core' → AMICOR. That proves the synthesizer "
            "was *asked* to say the words, not that the audio is natural or correctly heard."
        ),
        "why_100_percent_was_misleading": [
            "No independent speech recognition of the WAV",
            "Word timestamps were proportional estimates, not ASR timings",
            "Phonetic substitutions were mapped back to brand spelling before scoring",
            "Owner listening / naturalness / pacing were not gated",
        ],
        "fix": [
            "Require Vosk (or equivalent) ASR of the final WAV",
            "Surface ASR transcript next to the approved script",
            "Never set ready_for_full_commercial from coverage alone",
            "Require explicit owner voice-quality approval",
        ],
    }


def analyze_audio_against_script(
    *,
    wav_path: str | Path,
    display_script: str,
) -> dict[str, Any]:
    from .speech_recognition import transcribe_wav, vosk_available

    if not vosk_available():
        return {
            "ok": False,
            "error": "Vosk ASR unavailable",
            "false_positive_root_cause": false_positive_root_cause(),
        }
    asr = transcribe_wav(wav_path)
    alignment = compare_transcript_to_script(
        display_script=display_script,
        asr_transcript=asr["transcript"],
        asr_words=asr.get("words") or [],
    )
    return {
        "ok": True,
        "asr": asr,
        "alignment": alignment,
        "false_positive_root_cause": false_positive_root_cause(),
        "human_listening_required": True,
        "owner_approval_required": True,
    }
