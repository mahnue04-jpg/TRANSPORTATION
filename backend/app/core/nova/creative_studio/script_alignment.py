"""Verify spoken narration against the approved display script.

Ensures every scripted content word is accounted for, detects repeats,
and blocks full-commercial generation until alignment + owner approval.
"""

from __future__ import annotations

import re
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


def verify_script_words(
    *,
    display_script: str,
    spoken_transcript: str,
    word_timestamps: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    display = caption_text(display_script)
    spoken = " ".join(str(spoken_transcript or "").split())
    expected = _content_tokens(display)
    # Map phonetic brand forms back for coverage (domains before bare AMICOR)
    spoken_norm = spoken
    spoken_norm = re.sub(
        r"\bget\s+(?:AH-mih-kor|AM\s+ih\s+core)\s+dot\s+com(?:\s+slash\s+nova\s+today)?\b",
        "getamicor.com",
        spoken_norm,
        flags=re.I,
    )
    spoken_norm = re.sub(r"\bAH-mih-kor\b", "AMICOR", spoken_norm, flags=re.I)
    spoken_norm = re.sub(r"\bAM\s+ih\s+core\b", "AMICOR", spoken_norm, flags=re.I)
    got = _content_tokens(spoken_norm)

    missing: list[str] = []
    got_bag = list(got)
    for w in expected:
        if w in got_bag:
            got_bag.remove(w)
        else:
            missing.append(w)

    # Adjacent repeats in spoken
    repeats = []
    st = _tokens(spoken_norm)
    for i in range(len(st) - 1):
        if st[i] == st[i + 1] and len(st[i]) > 3:
            repeats.append({"word": st[i], "index": i})

    interrupted = []
    for w in word_timestamps or []:
        dur = float(w.get("end") or 0) - float(w.get("start") or 0)
        token = str(w.get("word") or "")
        if len(token) >= 6 and 0 < dur < 0.08:
            interrupted.append({"word": token, "duration": dur})

    coverage = 1.0 if not expected else max(0.0, 1.0 - (len(missing) / len(expected)))
    passed = coverage >= 0.92 and not repeats and not interrupted and not missing[:1] == expected
    # Stricter: fail if any content word missing when script is short
    if missing and len(expected) <= 40:
        passed = False
    if missing and len(missing) > max(1, len(expected) // 12):
        passed = False

    return {
        "schema": "nova_script_alignment_v1",
        "passed": passed,
        "coverage": round(coverage, 4),
        "display_script": display,
        "expected_content_words": expected,
        "spoken_content_words": got,
        "missing_words": missing,
        "repeated_adjacent": repeats,
        "interrupted_short_words": interrupted,
        "ready_for_full_commercial": False,  # always requires explicit owner narration approval
        "blocks_full_commercial_until_owner_approval": True,
    }
