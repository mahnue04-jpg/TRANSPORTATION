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


def _first_speech_frame(rms: Sequence[float], *, threshold: float = 0.12) -> int | None:
    for index, value in enumerate(rms):
        if float(value) >= threshold:
            return index
    return None


def _nearest_speech_frame(
    rms: Sequence[float],
    *,
    target_frame: int,
    threshold: float = 0.12,
    max_search_frames: int,
) -> int | None:
    """Return nearest frame with speech energy within the search radius."""
    if not rms:
        return None
    n = len(rms)
    target = max(0, min(n - 1, int(target_frame)))
    if float(rms[target]) >= threshold:
        return target
    for delta in range(1, max_search_frames + 1):
        left = target - delta
        right = target + delta
        left_ok = left >= 0 and float(rms[left]) >= threshold
        right_ok = right < n and float(rms[right]) >= threshold
        if left_ok and right_ok:
            # Prefer the earlier speech frame when both sides qualify.
            return left
        if left_ok:
            return left
        if right_ok:
            return right
    return None


def evaluate_av_timing_and_drift(
    *,
    caption_cues: Sequence[Mapping[str, Any]] | None,
    rms_envelope: Sequence[float] | None,
    mouth_envelope: Sequence[float] | None = None,
    fps: int = 24,
    audio_duration_seconds: float | None = None,
    scene_boundaries: Sequence[float] | None = None,
    max_word_lag_seconds: float = 0.28,
    max_mean_abs_lag_seconds: float = 0.18,
    max_scene_boundary_drift_seconds: float = 0.40,
) -> dict[str, Any]:
    """Measurable timing checks: caption vs speech energy and scene boundary drift."""
    cues = list(caption_cues or [])
    rms = [float(x) for x in (rms_envelope or [])]
    mouth = [float(x) for x in (mouth_envelope or [])]
    blockers: list[str] = []
    lags: list[float] = []
    threshold = 0.12
    search_frames = max(1, int(fps * max(0.6, max_word_lag_seconds * 2.5)))

    if not cues:
        blockers.append("TIMING_CAPTION_CUES_MISSING")
    if not rms:
        blockers.append("TIMING_RMS_ENVELOPE_MISSING")
        return {
            "ok": False,
            "blockers": blockers,
            "word_lag_seconds": [],
            "mean_abs_lag_seconds": None,
            "max_abs_lag_seconds": None,
            "onset_lag_seconds": None,
            "scene_boundary_drifts_seconds": [],
            "metrics": {"fps": fps},
            "commercial_rejection_required": True,
        }

    first_speech = _first_speech_frame(rms, threshold=threshold)
    first_cue_start = None
    for cue in cues:
        try:
            first_cue_start = float(cue.get("start"))
            break
        except (TypeError, ValueError):
            blockers.append("TIMING_CUE_TIMESTAMP_INVALID")
    onset_lag = None
    if first_speech is not None and first_cue_start is not None:
        # Positive = captions start before measurable speech energy.
        onset_lag = round((first_speech / float(fps)) - first_cue_start, 4)
        if abs(onset_lag) > max_word_lag_seconds:
            blockers.append("SYNC_WORD_LAG_EXCEEDED")
    elif cues and first_speech is None:
        blockers.append("SYNC_WORD_ENERGY_MISSING")
        onset_lag = None

    for cue in cues:
        try:
            start = float(cue.get("start"))
            end = float(cue.get("end") or start)
        except (TypeError, ValueError):
            blockers.append("TIMING_CUE_TIMESTAMP_INVALID")
            continue
        mid = (start + end) / 2.0
        frame = max(0, min(len(rms) - 1, int(round(mid * fps))))
        speech_frame = _nearest_speech_frame(
            rms,
            target_frame=frame,
            threshold=threshold,
            max_search_frames=search_frames,
        )
        if speech_frame is None:
            # No nearby speech energy for this caption word.
            lag = round(search_frames / float(fps), 4)
            lags.append(lag)
            blockers.append("SYNC_WORD_ENERGY_MISSING")
            blockers.append("SYNC_WORD_LAG_EXCEEDED")
            continue
        lag = round((frame - speech_frame) / float(fps), 4)
        lags.append(lag)
        if abs(lag) > max_word_lag_seconds:
            blockers.append("SYNC_WORD_LAG_EXCEEDED")

    mean_abs = (sum(abs(x) for x in lags) / len(lags)) if lags else None
    max_abs = max((abs(x) for x in lags), default=None)
    if mean_abs is not None and mean_abs > max_mean_abs_lag_seconds:
        blockers.append("SYNC_MEAN_LAG_EXCEEDED")
    if onset_lag is not None and abs(onset_lag) > max_mean_abs_lag_seconds:
        # Large global onset drift also fails the mean-lag commercial control.
        blockers.append("SYNC_MEAN_LAG_EXCEEDED")

    # Mouth vs RMS frame lag (secondary measurable).
    mouth_rms_lag = None
    if mouth and rms:
        n = min(len(mouth), len(rms))
        best_shift = 0
        best_corr = -1.0
        max_shift = min(int(fps * 0.4), max(1, n // 8))
        for shift in range(-max_shift, max_shift + 1):
            paired = []
            for i in range(n):
                j = i + shift
                if 0 <= j < n:
                    paired.append((mouth[i], rms[j]))
            if len(paired) < max(8, fps // 2):
                continue
            mm = sum(a for a, _ in paired) / len(paired)
            rr = sum(b for _, b in paired) / len(paired)
            num = sum((a - mm) * (b - rr) for a, b in paired)
            den_m = sum((a - mm) ** 2 for a, _ in paired) ** 0.5
            den_r = sum((b - rr) ** 2 for _, b in paired) ** 0.5
            corr = (num / (den_m * den_r)) if den_m > 1e-9 and den_r > 1e-9 else 0.0
            if corr > best_corr:
                best_corr = corr
                best_shift = shift
        mouth_rms_lag = round(best_shift / float(fps), 4)
        if abs(mouth_rms_lag) > max_word_lag_seconds:
            blockers.append("SYNC_MOUTH_AUDIO_LAG_EXCEEDED")

    scene_drifts: list[float] = []
    if scene_boundaries:
        duration = float(audio_duration_seconds or (len(rms) / float(fps)))
        for boundary in scene_boundaries:
            try:
                b = float(boundary)
            except (TypeError, ValueError):
                blockers.append("SCENE_BOUNDARY_INVALID")
                continue
            if b < 0 or b > duration + 0.05:
                blockers.append("SCENE_BOUNDARY_OUT_OF_RANGE")
                continue
            # Drift = distance from boundary to nearest cue edge.
            edges = []
            for cue in cues:
                try:
                    edges.extend([float(cue.get("start")), float(cue.get("end"))])
                except (TypeError, ValueError):
                    continue
            if not edges:
                continue
            nearest = min(abs(b - e) for e in edges)
            scene_drifts.append(round(nearest, 4))
            if nearest > max_scene_boundary_drift_seconds:
                blockers.append("CROSS_SCENE_SYNC_DRIFT")

    return {
        "ok": not blockers,
        "blockers": list(dict.fromkeys(blockers)),
        "word_lag_seconds": lags,
        "mean_abs_lag_seconds": round(mean_abs, 4) if mean_abs is not None else None,
        "max_abs_lag_seconds": round(max_abs, 4) if max_abs is not None else None,
        "onset_lag_seconds": onset_lag,
        "mouth_rms_lag_seconds": mouth_rms_lag,
        "scene_boundary_drifts_seconds": scene_drifts,
        "thresholds": {
            "max_word_lag_seconds": max_word_lag_seconds,
            "max_mean_abs_lag_seconds": max_mean_abs_lag_seconds,
            "max_scene_boundary_drift_seconds": max_scene_boundary_drift_seconds,
        },
        "metrics": {"fps": fps, "rms_frames": len(rms), "cue_count": len(cues)},
        "commercial_rejection_required": bool(blockers),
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
    cues = caption_cues or meta.get("caption_cues")
    mouth = mouth_envelope if mouth_envelope is not None else meta.get("mouth_envelope")
    rms = rms_envelope if rms_envelope is not None else meta.get("rms_envelope")
    duration = (
        audio_duration_seconds
        if audio_duration_seconds is not None
        else meta.get("duration_seconds")
    )
    captions = evaluate_caption_alignment(
        script=script,
        caption_cues=cues,
        audio_duration_seconds=duration,
    )
    lip_inputs_present = mouth is not None or rms is not None or require_envelopes
    if lip_inputs_present:
        lips = evaluate_lip_sync_cues(
            mouth_envelope=mouth,
            rms_envelope=rms,
            caption_cues=cues,
            fps=int(meta.get("fps") or 24),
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

    timing = None
    if lip_inputs_present and rms is not None:
        boundaries = meta.get("scene_boundaries_seconds")
        if not isinstance(boundaries, list):
            boundaries = None
        timing = evaluate_av_timing_and_drift(
            caption_cues=cues,
            rms_envelope=rms,
            mouth_envelope=mouth,
            fps=int(meta.get("fps") or 24),
            audio_duration_seconds=float(duration) if duration is not None else None,
            scene_boundaries=boundaries,
        )
    elif require_envelopes:
        timing = {
            "ok": False,
            "blockers": ["TIMING_RMS_ENVELOPE_MISSING"],
            "commercial_rejection_required": True,
        }
    else:
        # Metadata path: require an explicit timing stamp for multi-scene commercials.
        if scene_count >= 2 or meta.get("require_sync_timing") is True:
            timing_ok = meta.get("sync_timing_ok") is True
            timing = {
                "ok": timing_ok,
                "blockers": [] if timing_ok else ["SYNC_TIMING_UNVERIFIED"],
                "commercial_rejection_required": not timing_ok,
                "word_lag_seconds": meta.get("word_lag_seconds") or [],
                "mean_abs_lag_seconds": meta.get("mean_abs_lag_seconds"),
            }
        else:
            timing = {
                "ok": True,
                "blockers": [],
                "commercial_rejection_required": False,
                "note": "Envelope timing deferred until RMS/mouth probes are available.",
            }

    blockers = list(dict.fromkeys([
        *list(captions.get("blockers") or []),
        *list(lips.get("blockers") or []),
        *list(narration_q.get("blockers") or []),
        *list(motion.get("blockers") or []),
        *list((timing or {}).get("blockers") or []),
    ]))
    ok = not blockers
    return {
        "ok": ok,
        "commercial_approval_allowed": ok,
        "commercial_rejection_required": not ok,
        "blockers": blockers,
        "checks": {
            "captions": captions,
            "lip_sync": lips,
            "narration": narration_q,
            "motion_character": motion,
            "timing_drift": timing,
        },
        "note": (
            "Automatic AV quality gate with measurable timing/drift checks. "
            "Failures reject commercial approval. Does not authorize paid generation or publish."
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

    timing = checks.get("timing_drift") if isinstance(checks.get("timing_drift"), Mapping) else {}
    meta["av_quality_ok"] = gate.get("ok") is True
    meta["av_quality_blockers"] = list(gate.get("blockers") or [])
    meta["commercial_approval_allowed"] = gate.get("commercial_approval_allowed") is True
    meta["commercial_rejection_required"] = gate.get("commercial_rejection_required") is True or gate.get("ok") is not True
    meta["caption_alignment_ok"] = captions.get("ok") is True
    meta["lip_sync_verified"] = lips.get("ok") is True
    meta["narration_quality_ok"] = narration.get("ok") is True
    meta["motion_character_ok"] = motion.get("ok") is True
    meta["sync_timing_ok"] = timing.get("ok") is True
    meta["mean_abs_lag_seconds"] = timing.get("mean_abs_lag_seconds")
    meta["max_abs_lag_seconds"] = timing.get("max_abs_lag_seconds")
    meta["onset_lag_seconds"] = timing.get("onset_lag_seconds")
    meta["mouth_rms_lag_seconds"] = timing.get("mouth_rms_lag_seconds")
    if gate.get("ok") is not True:
        meta["commercial_complete"] = False
        meta["publish_ready"] = False
        meta["quality_state"] = meta.get("quality_state") or "PREVIEW_ONLY"
    return meta
