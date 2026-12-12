"""Automatic caption verification against speech timing and brand spelling."""

from __future__ import annotations

import re
from typing import Any

from .brand_pronunciation import brand_dictionary, caption_text


BRAND_DISPLAY_FORMS = {k.lower(): v["display"] for k, v in brand_dictionary().items()}


def _norm_word(w: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "", w.lower())


def parse_srt(srt_text: str) -> list[dict[str, Any]]:
    blocks = re.split(r"\n\s*\n", srt_text.strip())
    rows: list[dict[str, Any]] = []
    for block in blocks:
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        # index optional
        if "-->" in lines[0]:
            timing, text_lines = lines[0], lines[1:]
        elif len(lines) >= 2 and "-->" in lines[1]:
            timing, text_lines = lines[1], lines[2:]
        else:
            continue
        m = re.match(
            r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})",
            timing.strip(),
        )
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        text = " ".join(text_lines).strip()
        rows.append({"start": start, "end": end, "text": text})
    return rows


def verify_captions(
    *,
    caption_cues: list[dict[str, Any]],
    speech_words: list[dict[str, Any]],
    display_script: str,
    audio_duration: float,
    premature_tol: float = 0.35,
    delayed_tol: float = 0.45,
    linger_tol: float = 0.5,
) -> dict[str, Any]:
    """Compare captions to speech word timings and brand spelling rules."""
    defects: list[dict[str, Any]] = []
    display_script = caption_text(display_script)
    expected_words = [_norm_word(w) for w in re.findall(r"\S+", display_script)]
    caption_words = [_norm_word(c["text"]) for c in caption_cues]
    speech_norm = [_norm_word(str(w.get("word") or w.get("text") or "")) for w in speech_words]

    # Phonetic leaks in captions
    for i, c in enumerate(caption_cues):
        t = c["text"]
        if re.search(r"AH-mih-kor|AM\s+ih\s+core", t, re.I):
            defects.append(
                {
                    "code": "phonetic_in_caption",
                    "severity": "high",
                    "index": i,
                    "text": t,
                    "message": "Phonetic substitution must never appear in customer-facing captions.",
                }
            )

    # Brand spelling
    for i, c in enumerate(caption_cues):
        low = c["text"].lower()
        if "amicor" in low and "AMICOR" not in c["text"] and "getamicor" not in low:
            # allow getamicor.com casing
            if not re.search(r"getamicor\.com", c["text"], re.I):
                defects.append(
                    {
                        "code": "incorrect_brand_spelling",
                        "severity": "high",
                        "index": i,
                        "text": c["text"],
                        "message": "AMICOR must use official brand casing in captions.",
                    }
                )

    # Missing / repeated relative to display script (bag-of-words light check)
    from collections import Counter

    exp_c = Counter(w for w in expected_words if w)
    cap_c = Counter(w for w in caption_words if w)
    for w, n in exp_c.items():
        if cap_c[w] < n and w not in {"a", "the", "and", "to", "for", "of"}:
            defects.append(
                {
                    "code": "missing_word",
                    "severity": "medium",
                    "word": w,
                    "expected": n,
                    "found": cap_c[w],
                }
            )
    for w, n in cap_c.items():
        if exp_c[w] and n > exp_c[w] + 1:
            defects.append(
                {
                    "code": "repeated_word",
                    "severity": "medium",
                    "word": w,
                    "expected": exp_c[w],
                    "found": n,
                }
            )

    # Timing vs speech
    n = min(len(caption_cues), len(speech_words))
    for i in range(n):
        c = caption_cues[i]
        s = speech_words[i]
        s_start = float(s.get("start") or 0.0)
        s_end = float(s.get("end") or s_start)
        if float(c["start"]) < s_start - premature_tol:
            defects.append(
                {
                    "code": "premature_caption",
                    "severity": "high",
                    "index": i,
                    "caption_start": c["start"],
                    "speech_start": s_start,
                }
            )
        if float(c["start"]) > s_start + delayed_tol:
            defects.append(
                {
                    "code": "delayed_caption",
                    "severity": "high",
                    "index": i,
                    "caption_start": c["start"],
                    "speech_start": s_start,
                }
            )
        if float(c["end"]) > s_end + linger_tol:
            defects.append(
                {
                    "code": "caption_after_speech",
                    "severity": "medium",
                    "index": i,
                    "caption_end": c["end"],
                    "speech_end": s_end,
                }
            )

    # Captions during trailing silence
    if speech_words:
        last_speech = max(float(w.get("end") or 0.0) for w in speech_words)
        for i, c in enumerate(caption_cues):
            if float(c["start"]) >= last_speech + 0.2:
                defects.append(
                    {
                        "code": "caption_during_silence",
                        "severity": "high",
                        "index": i,
                        "caption_start": c["start"],
                        "last_speech": last_speech,
                    }
                )

    # Duration overrun
    for i, c in enumerate(caption_cues):
        if float(c["end"]) > float(audio_duration) + 0.15:
            defects.append(
                {
                    "code": "caption_past_audio",
                    "severity": "medium",
                    "index": i,
                    "caption_end": c["end"],
                    "audio_duration": audio_duration,
                }
            )

    high = sum(1 for d in defects if d.get("severity") == "high")
    passed = high == 0
    return {
        "schema": "nova_caption_verification_v1",
        "passed": passed,
        "defect_count": len(defects),
        "high_severity_count": high,
        "defects": defects,
        "caption_cue_count": len(caption_cues),
        "speech_word_count": len(speech_words),
        "display_script": display_script,
        "styling_guidance": {
            "position": "lower_third_safe",
            "margin_percent": 8,
            "max_chars_per_line": 42,
            "font": "sans-serif-bold",
            "background": "semi_transparent_bar",
            "never_show_phonetics": True,
        },
    }


def caption_style_css() -> str:
    return (
        "position:absolute;left:8%;right:8%;bottom:8%;"
        "font-family:system-ui,Segoe UI,sans-serif;font-weight:700;"
        "font-size:clamp(14px,2.4vw,28px);line-height:1.25;text-align:center;"
        "color:#fff;background:rgba(0,0,0,.55);padding:.35em .55em;border-radius:4px;"
    )
