"""Stronger automatic media quality-control gates for Creative Studio.

A frame-difference score is not proof of realistic performance.
A successful provider response is not proof of professional media quality.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .caption_verify import parse_srt, verify_captions


def _ffprobe(path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(path),
    ]
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True, timeout=60)
        return json.loads(out)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def _stream(probe: dict[str, Any], codec_type: str) -> dict[str, Any] | None:
    for s in probe.get("streams") or []:
        if s.get("codec_type") == codec_type:
            return s
    return None


def inspect_media(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        return {"ok": False, "error": "missing_file", "path": str(p)}
    probe = _ffprobe(p)
    if probe.get("error"):
        return {"ok": False, "error": probe["error"], "path": str(p)}
    v = _stream(probe, "video")
    a = _stream(probe, "audio")
    fmt = probe.get("format") or {}
    duration = float(fmt.get("duration") or (v or {}).get("duration") or 0.0)
    return {
        "ok": True,
        "path": str(p),
        "duration": duration,
        "size_bytes": int(fmt.get("size") or p.stat().st_size),
        "video": {
            "codec": (v or {}).get("codec_name"),
            "width": int((v or {}).get("width") or 0),
            "height": int((v or {}).get("height") or 0),
            "nb_frames": (v or {}).get("nb_frames"),
            "avg_frame_rate": (v or {}).get("avg_frame_rate"),
        }
        if v
        else None,
        "audio": {
            "codec": (a or {}).get("codec_name"),
            "sample_rate": (a or {}).get("sample_rate"),
            "channels": (a or {}).get("channels"),
        }
        if a
        else None,
    }


def gate_audio_present(inspection: dict[str, Any]) -> dict[str, Any]:
    ok = bool(inspection.get("audio"))
    return {
        "gate": "missing_audio",
        "passed": ok,
        "severity": "critical",
        "detail": inspection.get("audio"),
    }


def gate_duration_sane(inspection: dict[str, Any], *, min_s: float = 0.5, max_s: float = 600.0) -> dict[str, Any]:
    d = float(inspection.get("duration") or 0.0)
    ok = min_s <= d <= max_s
    return {"gate": "duration", "passed": ok, "severity": "high", "duration": d}


def gate_no_forced_five_second_slots(narration: dict[str, Any] | None) -> dict[str, Any]:
    if not narration:
        return {"gate": "forced_five_second_slots", "passed": True, "severity": "high", "skipped": True}
    notes = str(narration.get("notes") or "")
    status = narration.get("status")
    # Fail if production metadata still encodes per-shot forced speech slots.
    forced = bool(narration.get("forced_five_second_slots"))
    return {
        "gate": "forced_five_second_slots",
        "passed": not forced,
        "severity": "critical",
        "status": status,
        "notes_hint": "five" in notes.lower() and "slot" in notes.lower(),
    }


def gate_captions(
    *,
    srt_text: str | None,
    speech_words: list[dict[str, Any]],
    display_script: str,
    audio_duration: float,
) -> dict[str, Any]:
    if not srt_text:
        return {"gate": "caption_verification", "passed": False, "severity": "high", "error": "missing_srt"}
    cues = parse_srt(srt_text)
    result = verify_captions(
        caption_cues=cues,
        speech_words=speech_words,
        display_script=display_script,
        audio_duration=audio_duration,
    )
    return {
        "gate": "caption_verification",
        "passed": result["passed"],
        "severity": "high",
        "result": result,
    }


def gate_silence_mouth_policy(lipsync_meta: dict[str, Any] | None) -> dict[str, Any]:
    """Reject productions that pad video past speech for Kling lipsync."""
    if not lipsync_meta:
        return {"gate": "silence_mouth_movement", "passed": True, "severity": "critical", "skipped": True}
    audio_s = float(lipsync_meta.get("audio_duration") or 0.0)
    video_s = float(lipsync_meta.get("video_duration") or 0.0)
    pad = video_s - audio_s
    # More than 250ms of post-speech video under lipsync is a reject for talk takes.
    ok = pad <= 0.25 or bool(lipsync_meta.get("silence_aware_hold_applied"))
    return {
        "gate": "silence_mouth_movement",
        "passed": ok,
        "severity": "critical",
        "audio_duration": audio_s,
        "video_duration": video_s,
        "post_speech_pad_s": round(pad, 3),
        "message": None
        if ok
        else "Video longer than speech under lipsync — mouth-in-silence risk. Reject.",
    }


def gate_interrupted_words(word_timestamps: list[dict[str, Any]], scene_cuts: list[float]) -> dict[str, Any]:
    defects = []
    for cut in scene_cuts:
        for w in word_timestamps:
            if float(w["start"]) < cut < float(w["end"]) - 0.02:
                defects.append({"word": w.get("word"), "cut": cut, "start": w["start"], "end": w["end"]})
    return {
        "gate": "interrupted_words",
        "passed": len(defects) == 0,
        "severity": "critical",
        "defects": defects,
    }


def gate_repeated_narration(audio_paths: list[str]) -> dict[str, Any]:
    """Detect naive duplicate narration files used as padding."""
    from collections import Counter

    c = Counter(audio_paths)
    dups = {k: v for k, v in c.items() if v > 1 and k}
    return {
        "gate": "repeated_narration",
        "passed": len(dups) == 0,
        "severity": "high",
        "duplicates": dups,
    }


def gate_watch_listen_required(meta: dict[str, Any] | None) -> dict[str, Any]:
    reviewed = bool((meta or {}).get("owner_or_agent_watch_listen_complete"))
    return {
        "gate": "watch_listen_review",
        "passed": reviewed,
        "severity": "critical",
        "message": (
            "Full watch-and-listen review required before owner acceptance. "
            "Automated scores alone are insufficient."
        ),
    }


def gate_provider_success_not_enough(meta: dict[str, Any] | None) -> dict[str, Any]:
    provider_ok = bool((meta or {}).get("provider_success"))
    media_ok = bool((meta or {}).get("media_quality_accepted"))
    # This gate passes only when media_quality_accepted is explicitly true.
    return {
        "gate": "provider_success_insufficient",
        "passed": media_ok,
        "severity": "critical",
        "provider_success": provider_ok,
        "media_quality_accepted": media_ok,
        "message": "Provider HTTP/job success is not proof of professional media quality.",
    }


def run_acceptance_gates(
    *,
    media_path: str | Path | None = None,
    narration: dict[str, Any] | None = None,
    srt_text: str | None = None,
    lipsync_meta: dict[str, Any] | None = None,
    scene_cuts: list[float] | None = None,
    audio_paths: list[str] | None = None,
    review_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    gates: list[dict[str, Any]] = []
    inspection = inspect_media(media_path) if media_path else None
    if inspection:
        gates.append({"gate": "media_inspect", "passed": inspection.get("ok"), "severity": "critical", "inspection": inspection})
        if inspection.get("ok"):
            gates.append(gate_audio_present(inspection))
            gates.append(gate_duration_sane(inspection))

    gates.append(gate_no_forced_five_second_slots(narration))
    if narration and srt_text is not None:
        gates.append(
            gate_captions(
                srt_text=srt_text,
                speech_words=list(narration.get("word_timestamps") or []),
                display_script=str(narration.get("display_script") or ""),
                audio_duration=float(narration.get("duration_seconds") or 0.0),
            )
        )
    gates.append(gate_silence_mouth_policy(lipsync_meta))
    gates.append(gate_interrupted_words(list((narration or {}).get("word_timestamps") or []), scene_cuts or []))
    gates.append(gate_repeated_narration(audio_paths or []))
    gates.append(gate_watch_listen_required(review_meta))
    gates.append(gate_provider_success_not_enough(review_meta))

    critical_fail = [g for g in gates if not g.get("passed") and g.get("severity") == "critical"]
    high_fail = [g for g in gates if not g.get("passed") and g.get("severity") == "high"]
    software_ready = True  # gates framework itself
    media_ready = len(critical_fail) == 0 and len(high_fail) == 0
    return {
        "schema": "nova_media_qc_gates_v1",
        "passed": media_ready,
        "software_ready": software_ready,
        "media_quality_ready": media_ready,
        "critical_failures": [g["gate"] for g in critical_fail],
        "high_failures": [g["gate"] for g in high_fail],
        "gates": gates,
        "honesty": {
            "frame_difference_not_proof": True,
            "provider_success_not_proof": True,
            "watch_listen_required": True,
        },
    }
