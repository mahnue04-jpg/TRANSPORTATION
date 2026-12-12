"""Master narration workflow: approve script → full narration → timestamps → owner gate.

One authoritative audio timeline. No arbitrary 5s speech slots. No word cutting.
No duplicated narration to pad duration.
"""

from __future__ import annotations

import json
import re
import wave
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .brand_pronunciation import apply_spoken, caption_text, recovered_commercial_script
from .voice_engine import synthesize_preview


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class NarrationJob:
    job_id: str
    display_script: str
    spoken_script: str
    voice_catalog_id: str
    speaking_rate: str
    pitch: str
    pronunciation_variant_id: str | None
    audio_path: str | None = None
    duration_seconds: float | None = None
    word_timestamps: list[dict[str, Any]] = field(default_factory=list)
    sentence_timestamps: list[dict[str, Any]] = field(default_factory=list)
    pause_regions: list[dict[str, Any]] = field(default_factory=list)
    transcript: str = ""
    owner_approved: bool = False
    approved_at: str | None = None
    status: str = "draft"
    created_at: str = field(default_factory=_now)
    notes: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


_JOBS: dict[str, NarrationJob] = {}


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _estimate_word_timestamps(text: str, duration: float) -> list[dict[str, Any]]:
    """Proportional word timing from audio duration (edge-tts has no phoneme stream).

    Marked as estimated — not Whisper/provider phoneme truth.
    """
    words = [w for w in re.findall(r"\S+", text) if w]
    if not words or duration <= 0:
        return []
    # Soft pause budget ~8% of duration distributed at sentence ends.
    pause_budget = duration * 0.08
    speak_budget = max(0.01, duration - pause_budget)
    per = speak_budget / len(words)
    t = 0.0
    rows: list[dict[str, Any]] = []
    for i, w in enumerate(words):
        start = t
        end = t + per
        rows.append(
            {
                "index": i,
                "word": w.strip(".,!?;:"),
                "raw": w,
                "start": round(start, 3),
                "end": round(end, 3),
                "source": "proportional_estimate",
            }
        )
        t = end
        if w.endswith((".", "!", "?")):
            t += pause_budget / max(1, text.count(".") + text.count("!") + text.count("?"))
    if rows:
        rows[-1]["end"] = round(duration, 3)
    return rows


def _sentence_timestamps(words: list[dict[str, Any]], script: str) -> list[dict[str, Any]]:
    sentences = _sentences(script)
    if not sentences or not words:
        return []
    rows: list[dict[str, Any]] = []
    wi = 0
    for si, sent in enumerate(sentences):
        n = len(re.findall(r"\S+", sent))
        chunk = words[wi : wi + n]
        wi += n
        if not chunk:
            continue
        rows.append(
            {
                "index": si,
                "text": sent,
                "start": chunk[0]["start"],
                "end": chunk[-1]["end"],
                "word_count": len(chunk),
            }
        )
    return rows


def _pause_regions(words: list[dict[str, Any]], duration: float, min_gap: float = 0.18) -> list[dict[str, Any]]:
    pauses: list[dict[str, Any]] = []
    if not words:
        if duration > min_gap:
            pauses.append({"start": 0.0, "end": round(duration, 3), "kind": "full_silence"})
        return pauses
    if words[0]["start"] >= min_gap:
        pauses.append({"start": 0.0, "end": words[0]["start"], "kind": "leading"})
    for a, b in zip(words, words[1:]):
        gap = float(b["start"]) - float(a["end"])
        if gap >= min_gap:
            pauses.append({"start": a["end"], "end": b["start"], "kind": "inter_word", "gap": round(gap, 3)})
    if duration - float(words[-1]["end"]) >= min_gap:
        pauses.append({"start": words[-1]["end"], "end": round(duration, 3), "kind": "trailing"})
    return pauses


def create_master_narration(
    *,
    job_id: str,
    display_script: str | None = None,
    voice_catalog_id: str = "edge_jenny",
    speaking_rate: str = "+8%",
    pitch: str = "+0Hz",
    pronunciation_variant_id: str,
    out_dir: str | Path,
) -> dict[str, Any]:
    script = caption_text(display_script or recovered_commercial_script())
    spoken = apply_spoken(script, variant_id=pronunciation_variant_id)
    preview = synthesize_preview(
        text=script,
        voice_catalog_id=voice_catalog_id,
        speaking_rate=speaking_rate,
        pitch=pitch,
        pronunciation_variant_id=pronunciation_variant_id,
        out_dir=out_dir,
        filename_stem=f"master_narration_{job_id}",
        apply_brand_pronunciation=True,
    )
    duration = float(preview["duration_seconds"])
    words = _estimate_word_timestamps(spoken, duration)
    sentences = _sentence_timestamps(words, spoken)
    pauses = _pause_regions(words, duration)
    job = NarrationJob(
        job_id=job_id,
        display_script=script,
        spoken_script=spoken,
        voice_catalog_id=voice_catalog_id,
        speaking_rate=speaking_rate,
        pitch=pitch,
        pronunciation_variant_id=pronunciation_variant_id,
        audio_path=preview["audio_path"],
        duration_seconds=duration,
        word_timestamps=words,
        sentence_timestamps=sentences,
        pause_regions=pauses,
        transcript=spoken,
        status="awaiting_owner_approval",
        notes=(
            "Authoritative single narration track. Word timestamps are proportional estimates "
            "from edge-tts duration (no phoneme stream). Do not slice into fixed 5s speech slots."
        ),
    )
    _JOBS[job_id] = job
    meta_path = Path(out_dir) / f"master_narration_{job_id}.json"
    meta_path.write_text(json.dumps(job.as_dict(), indent=2) + "\n", encoding="utf-8")
    # Write word-level SRT using display words mapped by index where possible.
    srt_path = Path(out_dir) / f"master_narration_{job_id}.srt"
    _write_display_srt(script, words, srt_path, duration)
    result = job.as_dict()
    result["srt_path"] = str(srt_path)
    result["meta_path"] = str(meta_path)
    result["phoneme_timing"] = {
        "supported": False,
        "reason": "edge-tts does not expose phoneme/viseme streams; Azure Speech would when approved.",
    }
    return result


def _write_display_srt(display_script: str, spoken_words: list[dict[str, Any]], path: Path, duration: float) -> None:
    display_words = re.findall(r"\S+", display_script)
    # Align by index; if counts differ, prefer display branding on caption text.
    n = min(len(display_words), len(spoken_words))
    lines: list[str] = []
    for i in range(n):
        w = display_words[i].strip(".,!?;:")
        # Keep punctuation-friendly brand forms
        raw_disp = display_words[i]
        start = spoken_words[i]["start"]
        end = spoken_words[i]["end"] if i + 1 < n else duration
        if i + 1 < n:
            end = spoken_words[i]["end"]
        lines.append(f"{i + 1}")
        lines.append(f"{_ts(start)} --> {_ts(end)}")
        lines.append(raw_disp)
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _ts(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def get_narration(job_id: str) -> dict[str, Any] | None:
    j = _JOBS.get(job_id)
    return j.as_dict() if j else None


def approve_narration(job_id: str, *, notes: str = "") -> dict[str, Any]:
    j = _JOBS.get(job_id)
    if not j:
        raise KeyError(f"Unknown narration job: {job_id}")
    if not j.audio_path or not Path(j.audio_path).is_file():
        raise FileNotFoundError("Narration audio missing")
    j.owner_approved = True
    j.approved_at = _now()
    j.status = "owner_approved"
    j.notes = notes or j.notes
    return j.as_dict()


def require_approved_narration(job_id: str) -> NarrationJob:
    j = _JOBS.get(job_id)
    if not j or not j.owner_approved:
        raise PermissionError("Master narration is not owner-approved.")
    return j


def wav_duration(path: str | Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return float(wf.getnframes()) / float(wf.getframerate() or 1)
