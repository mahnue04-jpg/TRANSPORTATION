"""Automatic audiovisual quality gates for AMICOR commercial approval.

Evaluates lip/caption/narration alignment, audio delay, sync drift, motion and
character consistency from cue/metadata probes. Fails closed: commercial
approval is blocked when required checks fail. Never contacts paid providers.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence


_FALLBACK_ENGINES = {"espeak", "espeak-ng", "festival", "sapi5-robotic"}
_NATURAL_ENGINES = {"edge-tts", "neural", "openai", "elevenlabs", "licensed_neural"}


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[A-Za-z0-9']+", str(text or "").casefold()) if w]


def _cue_span(cues: Sequence[Mapping[str, Any]]) -> tuple[float, float]:
    if not cues:
        return 0.0, 0.0
    starts = [float(c.get("start") or 0.0) for c in cues]
    ends = [float(c.get("end") or 0.0) for c in cues]
    return min(starts), max(ends)


def evaluate_caption_alignment(
    *,
    script: str,
    caption_cues: Sequence[Mapping[str, Any]] | None,
    audio_duration_seconds: float | None,
    max_start_delay_seconds: float = 0.35,
    max_end_drift_seconds: float = 0.45,
    max_inter_cue_gap_seconds: float = 0.75,
) -> dict[str, Any]:
    cues = list(caption_cues or [])
    blockers: list[str] = []
    script_words = _words(script)
    caption_words = _words(" ".join(str(c.get("text") or "") for c in cues))

    if not script_words:
        blockers.append("SCRIPT_EMPTY")
    if not cues:
        blockers.append("CAPTION_CUES_MISSING")
    if audio_duration_seconds is None or float(audio_duration_seconds) <= 0:
        blockers.append("AUDIO_DURATION_REQUIRED")

    missing = [w for w in script_words if w not in caption_words]
    # Allow small stemming noise: only flag if >10% of script words absent.
    if script_words and len(missing) / max(1, len(script_words)) > 0.1:
        blockers.append("CAPTION_MISSING_WORDS")

    start, end = _cue_span(cues)
    delay = start
    if cues and delay > max_start_delay_seconds:
        blockers.append("AUDIO_CAPTION_START_DELAY")
    if audio_duration_seconds is not None and cues:
        drift = abs(float(audio_duration_seconds) - end)
        if drift > max_end_drift_seconds:
            blockers.append("CAPTION_AUDIO_END_DRIFT")
        if end > float(audio_duration_seconds) + 0.05:
            blockers.append("CAPTIONS_EXTEND_PAST_AUDIO")

    for index, cue in enumerate(cues):
        try:
            c_start = float(cue.get("start"))
            c_end = float(cue.get("end"))
        except (TypeError, ValueError):
            blockers.append("CAPTION_CUE_TIMESTAMP_INVALID")
            continue
        if c_end <= c_start:
            blockers.append("CAPTION_CUE_NON_POSITIVE")
        if index > 0:
            try:
                prev_end = float(cues[index - 1].get("end"))
            except (TypeError, ValueError):
                continue
            gap = c_start - prev_end
            if gap > max_inter_cue_gap_seconds:
                blockers.append("CAPTION_INTER_CUE_GAP")
            if gap < -0.05:
                blockers.append("CAPTION_CUE_OVERLAP")

    return {
        "ok": not blockers,
        "blockers": list(dict.fromkeys(blockers)),
        "script_word_count": len(script_words),
        "caption_word_count": len(caption_words),
        "missing_word_count": len(missing),
        "start_delay_seconds": round(delay, 3) if cues else None,
        "end_seconds": round(end, 3) if cues else None,
        "audio_duration_seconds": audio_duration_seconds,
    }


def evaluate_lip_sync_cues(
    *,
    mouth_envelope: Sequence[float] | None,
    rms_envelope: Sequence[float] | None,
    caption_cues: Sequence[Mapping[str, Any]] | None,
    fps: int = 24,
    min_speech_correlation: float = 0.35,
    max_idle_open_ratio: float = 0.25,
) -> dict[str, Any]:
    """Heuristic lip-sync gate: mouth openness should track speech energy."""
    mouth = [float(x) for x in (mouth_envelope or [])]
    rms = [float(x) for x in (rms_envelope or [])]
    blockers: list[str] = []
    if not mouth or not rms:
        blockers.append("LIP_SYNC_ENVELOPE_MISSING")
        return {"ok": False, "blockers": blockers, "correlation": None, "idle_open_ratio": None}

    n = min(len(mouth), len(rms))
    mouth = mouth[:n]
    rms = rms[:n]
    if n < max(8, int(fps)):
        blockers.append("LIP_SYNC_ENVELOPE_TOO_SHORT")

    mean_m = sum(mouth) / n
    mean_r = sum(rms) / n
    num = sum((mouth[i] - mean_m) * (rms[i] - mean_r) for i in range(n))
    den_m = sum((mouth[i] - mean_m) ** 2 for i in range(n)) ** 0.5
    den_r = sum((rms[i] - mean_r) ** 2 for i in range(n)) ** 0.5
    corr = (num / (den_m * den_r)) if den_m > 1e-9 and den_r > 1e-9 else 0.0
    if corr < min_speech_correlation:
        blockers.append("LIP_SYNC_SPEECH_CORRELATION_LOW")

    quiet = [i for i, e in enumerate(rms) if e < 0.08]
    idle_open = 0.0
    if quiet:
        idle_open = sum(1 for i in quiet if mouth[i] > 0.35) / len(quiet)
        if idle_open > max_idle_open_ratio:
            blockers.append("LIP_SYNC_IDLE_MOUTH_OPEN")

    # Word-level presence: require cues when envelope exists.
    if not caption_cues:
        blockers.append("LIP_SYNC_WORD_CUES_MISSING")

    return {
        "ok": not blockers,
        "blockers": list(dict.fromkeys(blockers)),
        "correlation": round(corr, 4),
        "idle_open_ratio": round(idle_open, 4),
        "frames": n,
        "fps": fps,
    }


def evaluate_narration_quality(
    *,
    script: str,
    spoken_transcript: str | None = None,
    engine: str | None = None,
    license_name: str | None = None,
    audio_present: bool = False,
) -> dict[str, Any]:
    blockers: list[str] = []
    eng = str(engine or "").strip().lower()
    if not audio_present:
        blockers.append("NARRATION_AUDIO_MISSING")
    if any(token in eng for token in _FALLBACK_ENGINES) or "espeak" in eng:
        blockers.append("NARRATION_ENGINE_UNNATURAL")
    if license_name and "GPL" in str(license_name).upper():
        blockers.append("NARRATION_LICENSE_GPL")
    script_words = _words(script)
    spoken_words = _words(spoken_transcript or "")
    if spoken_transcript is not None and script_words:
        missing = [w for w in script_words if w not in spoken_words]
        if len(missing) / max(1, len(script_words)) > 0.08:
            blockers.append("NARRATION_MISSING_WORDS")
        extra_ratio = max(0, len(spoken_words) - len(script_words)) / max(1, len(script_words))
        if extra_ratio > 0.25:
            blockers.append("NARRATION_UNEXPECTED_EXTRA_WORDS")
    natural = any(token in eng for token in _NATURAL_ENGINES) if eng else False
    return {
        "ok": not blockers,
        "blockers": list(dict.fromkeys(blockers)),
        "engine": engine,
        "natural_engine_indicated": natural,
        "audio_present": audio_present,
    }


def evaluate_motion_and_character(
    *,
    metadata: Mapping[str, Any] | None,
    scene_count: int = 0,
) -> dict[str, Any]:
    meta = dict(metadata or {})
    blockers: list[str] = []
    if meta.get("fixture_kind") == "SYNTHETIC_OFFLINE_NOT_PROVIDER":
        blockers.append("SYNTHETIC_FIXTURE_NOT_COMMERCIAL")
    if meta.get("commercial_slideshow") is True or str(meta.get("render_mode") or "") in {
        "ffmpeg_compat_stills",
        "browser_artwork_slideshow",
        "offline_montage_not_lipsync",
    }:
        blockers.append("SLIDESHOW_MOTION_INSUFFICIENT")
    if meta.get("real_motion") is not True and meta.get("true_ai_motion_synthesis") is not True:
        blockers.append("REAL_MOTION_UNVERIFIED")
    if meta.get("actor_movement_verified") is not True and meta.get("body_motion_verified") is not True:
        blockers.append("ACTOR_GESTURE_UNVERIFIED")
    if meta.get("facial_expression_verified") is not True:
        blockers.append("FACIAL_EXPRESSION_UNVERIFIED")
    if meta.get("character_appearance_consistent") is not True:
        blockers.append("CHARACTER_APPEARANCE_INCONSISTENT")
    if scene_count and scene_count >= 2 and meta.get("cross_scene_identity_verified") is not True:
        blockers.append("CROSS_SCENE_IDENTITY_UNVERIFIED")
    return {
        "ok": not blockers,
        "blockers": list(dict.fromkeys(blockers)),
        "real_motion": meta.get("real_motion") is True,
        "lip_sync_flag": meta.get("lip_sync") is True or meta.get("body_lipsync") is True,
    }


def run_av_quality_gate(
    *,
    script: str,
    metadata: Mapping[str, Any] | None = None,
    caption_cues: Sequence[Mapping[str, Any]] | None = None,
    mouth_envelope: Sequence[float] | None = None,
    rms_envelope: Sequence[float] | None = None,
    audio_duration_seconds: float | None = None,
    spoken_transcript: str | None = None,
    scene_count: int = 0,
    require_envelopes: bool = False,
) -> dict[str, Any]:
    """Aggregate AV QA. Commercial approval must remain false when not ok."""
    meta = dict(metadata or {})
    if meta.get("fixture_kind") == "SYNTHETIC_OFFLINE_NOT_PROVIDER":
        # Synthetic fixtures are tools, never commercials.
        return {
            "ok": False,
            "commercial_approval_allowed": False,
            "blockers": ["SYNTHETIC_FIXTURE_NOT_COMMERCIAL"],
            "checks": {"synthetic": True},
            "note": "Synthetic offline fixtures must never be represented as generated commercials.",
        }

    narration = meta.get("narration") if isinstance(meta.get("narration"), dict) else {}
    captions = evaluate_caption_alignment(
        script=script,
        caption_cues=caption_cues or meta.get("caption_cues"),
        audio_duration_seconds=audio_duration_seconds
        if audio_duration_seconds is not None
        else meta.get("duration_seconds"),
    )
    lip_inputs_present = mouth_envelope is not None or rms_envelope is not None or require_envelopes
    if lip_inputs_present:
        lips = evaluate_lip_sync_cues(
            mouth_envelope=mouth_envelope or meta.get("mouth_envelope"),
            rms_envelope=rms_envelope or meta.get("rms_envelope"),
            caption_cues=caption_cues or meta.get("caption_cues"),
        )
    else:
        # Metadata-only path still requires explicit verified lip-sync flag.
        lips = {
            "ok": meta.get("lip_sync") is True and meta.get("lip_sync_verified") is True,
            "blockers": [] if (meta.get("lip_sync") is True and meta.get("lip_sync_verified") is True) else ["LIP_SYNC_UNVERIFIED"],
            "correlation": meta.get("lip_sync_correlation"),
            "idle_open_ratio": None,
        }
    narration_q = evaluate_narration_quality(
        script=script,
        spoken_transcript=spoken_transcript or meta.get("spoken_transcript"),
        engine=str(narration.get("engine") or meta.get("narration_engine") or ""),
        license_name=str(narration.get("license") or meta.get("voice_license") or ""),
        audio_present=bool(meta.get("audio_present") is True or meta.get("has_audio") is True),
    )
    motion = evaluate_motion_and_character(metadata=meta, scene_count=scene_count)

    blockers = list(dict.fromkeys([
        *list(captions.get("blockers") or []),
        *list(lips.get("blockers") or []),
        *list(narration_q.get("blockers") or []),
        *list(motion.get("blockers") or []),
    ]))
    ok = not blockers
    return {
        "ok": ok,
        "commercial_approval_allowed": ok,
        "blockers": blockers,
        "checks": {
            "captions": captions,
            "lip_sync": lips,
            "narration": narration_q,
            "motion_character": motion,
        },
        "note": (
            "Automatic AV quality gate. Failures block commercial approval. "
            "Does not authorize paid generation or publish."
        ),
    }


def apply_av_gate_to_metadata(metadata: dict[str, Any], gate: Mapping[str, Any]) -> dict[str, Any]:
    """Stamp gate results onto asset metadata; never flips publish_ready true here."""
    meta = dict(metadata or {})
    checks = gate.get("checks") if isinstance(gate.get("checks"), Mapping) else {}
    captions = checks.get("captions") if isinstance(checks.get("captions"), Mapping) else {}
    lips = checks.get("lip_sync") if isinstance(checks.get("lip_sync"), Mapping) else {}
    narration = checks.get("narration") if isinstance(checks.get("narration"), Mapping) else {}
    motion = checks.get("motion_character") if isinstance(checks.get("motion_character"), Mapping) else {}

    meta["av_quality_ok"] = gate.get("ok") is True
    meta["av_quality_blockers"] = list(gate.get("blockers") or [])
    meta["commercial_approval_allowed"] = gate.get("commercial_approval_allowed") is True
    meta["caption_alignment_ok"] = captions.get("ok") is True
    meta["lip_sync_verified"] = lips.get("ok") is True
    meta["narration_quality_ok"] = narration.get("ok") is True
    meta["motion_character_ok"] = motion.get("ok") is True
    if gate.get("ok") is not True:
        meta["commercial_complete"] = False
        meta["publish_ready"] = False
        meta["quality_state"] = meta.get("quality_state") or "PREVIEW_ONLY"
    return meta
