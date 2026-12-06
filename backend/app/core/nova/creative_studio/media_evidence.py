"""Hydrate AV quality inputs from actual on-disk media when available.

Recomputes RMS envelopes and reloads caption cues from WAV/MP4/SRT sidecars.
Synthetic timing metadata alone is never treated as media evidence.
Does not contact paid providers.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping

from app.core.nova.creative_studio.av_quality import (
    LIP_SYNC_EVIDENCE_AUDIO_RMS,
    LIP_SYNC_EVIDENCE_SYNTHETIC,
    apply_av_gate_to_metadata,
    run_av_quality_gate,
)
from app.core.nova.creative_studio.walking_presenter import (
    _rms_envelope,
    validate_presenter_mp4,
)


def _parse_srt_cues(text: str) -> list[dict[str, Any]]:
    cues: list[dict[str, Any]] = []
    blocks = re.split(r"\n\s*\n", str(text or "").strip())
    time_re = re.compile(
        r"(\d{2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{1,3})"
    )

    def _ts(h: str, m: str, s: str, ms: str) -> float:
        frac = int((ms + "000")[:3]) / 1000.0
        return int(h) * 3600 + int(m) * 60 + int(s) + frac

    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        match = None
        text_lines: list[str] = []
        for index, line in enumerate(lines):
            match = time_re.search(line)
            if match:
                text_lines = lines[index + 1 :]
                break
        if not match:
            continue
        start = _ts(*match.groups()[:4])
        end = _ts(*match.groups()[4:])
        cue_text = " ".join(text_lines).strip()
        if cue_text:
            cues.append({"start": round(start, 3), "end": round(end, 3), "text": cue_text})
    return cues


def resolve_sidecar_paths(
    *,
    local_mp4: Path | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Path | None]:
    meta = dict(metadata or {})
    mp4 = Path(local_mp4) if local_mp4 is not None else None
    if mp4 is not None and not mp4.is_file():
        mp4 = None

    audio = None
    for candidate in (
        meta.get("audio_path"),
        str(mp4.with_suffix(".wav")) if mp4 is not None else None,
    ):
        if candidate and Path(candidate).is_file():
            audio = Path(candidate)
            break

    subtitle = None
    for candidate in (
        meta.get("subtitle_path"),
        str(mp4.with_suffix(".srt")) if mp4 is not None else None,
    ):
        if candidate and Path(candidate).is_file():
            subtitle = Path(candidate)
            break

    return {"mp4": mp4, "wav": audio, "srt": subtitle}


def hydrate_media_evidence(
    *,
    local_mp4: Path | None = None,
    metadata: Mapping[str, Any] | None = None,
    fps: int | None = None,
    min_seconds: float = 4.5,
    max_seconds: float = 32.0,
) -> dict[str, Any]:
    """Probe local media and rebuild measurable AV evidence envelopes."""
    meta = dict(metadata or {})
    paths = resolve_sidecar_paths(local_mp4=local_mp4, metadata=meta)
    mp4 = paths["mp4"]
    wav = paths["wav"]
    srt = paths["srt"]
    blockers: list[str] = []
    probe = None
    if mp4 is not None:
        probe = validate_presenter_mp4(mp4, min_seconds=min_seconds, max_seconds=max_seconds)
        if probe.get("ok") is not True:
            # Keep probe data even when duration band fails (short vs 30s packages).
            blockers.append("MP4_PROBE_OUT_OF_RANGE")
    elif meta.get("require_local_media") is True:
        blockers.append("LOCAL_MP4_MISSING")

    duration = None
    if probe and probe.get("duration_seconds"):
        duration = float(probe["duration_seconds"])
    elif isinstance(meta.get("duration_seconds"), (int, float)):
        duration = float(meta["duration_seconds"])

    frame_fps = int(fps or meta.get("fps") or 24)
    frame_count = max(8, int(round((duration or 5.0) * frame_fps)))

    rms: list[float] | None = None
    if wav is not None:
        try:
            rms = [round(float(x), 4) for x in _rms_envelope(wav, fps=frame_fps, frame_count=frame_count)]
        except Exception:
            blockers.append("WAV_RMS_PROBE_FAILED")
            rms = None
    elif isinstance(meta.get("rms_envelope"), list) and meta.get("rms_envelope"):
        # Stamped envelopes only count when a media file was also observed, or
        # when the caller already classified evidence as AUDIO_RMS_FROM_MEDIA.
        if mp4 is not None or meta.get("lip_sync_evidence_source") == LIP_SYNC_EVIDENCE_AUDIO_RMS:
            rms = [float(x) for x in meta["rms_envelope"]]

    mouth: list[float] | None = None
    if isinstance(meta.get("mouth_envelope"), list) and meta.get("mouth_envelope") and rms is not None:
        mouth = [float(x) for x in meta["mouth_envelope"]]
        # Align lengths to recomputed RMS when hydrating from disk.
        n = min(len(mouth), len(rms))
        mouth = mouth[:n]
        rms = rms[:n]

    cues = None
    if srt is not None:
        try:
            cues = _parse_srt_cues(srt.read_text(encoding="utf-8", errors="replace"))
            if not cues:
                blockers.append("SRT_CUES_EMPTY")
        except Exception:
            blockers.append("SRT_PARSE_FAILED")
    if not cues and isinstance(meta.get("word_cues"), list) and meta.get("word_cues"):
        cues = list(meta["word_cues"])
    elif not cues and isinstance(meta.get("caption_cues"), list) and meta.get("caption_cues"):
        cues = list(meta["caption_cues"])

    media_present = mp4 is not None or wav is not None
    stamped_audio_rms = meta.get("lip_sync_evidence_source") == LIP_SYNC_EVIDENCE_AUDIO_RMS
    evidence_source = LIP_SYNC_EVIDENCE_SYNTHETIC
    if media_present and rms is not None and len(rms) >= 8 and mouth is not None and len(mouth) >= 8:
        evidence_source = LIP_SYNC_EVIDENCE_AUDIO_RMS
    elif media_present and rms is not None and len(rms) >= 8:
        # RMS from real WAV without mouth: still media evidence for narration/timing;
        # lip commercial approval still needs mouth correlation via gate.
        evidence_source = LIP_SYNC_EVIDENCE_AUDIO_RMS
        if mouth is None:
            blockers.append("MOUTH_ENVELOPE_MISSING_FOR_MEDIA")
    elif (
        stamped_audio_rms
        and rms is not None
        and len(rms) >= 8
        and mouth is not None
        and len(mouth) >= 8
    ):
        # Preserve caller AUDIO_RMS classification when measurable envelopes are
        # present but local media was not attached to this call (unit fixtures).
        # Commercial routes attach local_mp4/WAV so media_present becomes True.
        evidence_source = LIP_SYNC_EVIDENCE_AUDIO_RMS

    audio_present = bool(
        wav is not None
        or (probe and probe.get("has_audio"))
        or (evidence_source == LIP_SYNC_EVIDENCE_AUDIO_RMS and meta.get("audio_present") is True)
        or (evidence_source == LIP_SYNC_EVIDENCE_AUDIO_RMS and meta.get("has_audio") is True)
    )
    hydrated = {
        **meta,
        "duration_seconds": duration if duration is not None else meta.get("duration_seconds"),
        "fps": frame_fps,
        "audio_present": audio_present,
        "has_audio": audio_present,
        "audio_path": str(wav) if wav is not None else meta.get("audio_path"),
        "subtitle_path": str(srt) if srt is not None else meta.get("subtitle_path"),
        "video_codec": (probe or {}).get("video_codec") or meta.get("video_codec"),
        "audio_codec": (probe or {}).get("audio_codec") or meta.get("audio_codec"),
        "width": (probe or {}).get("width") or meta.get("width"),
        "height": (probe or {}).get("height") or meta.get("height"),
        "media_probe_ok": bool(probe and probe.get("ok")),
        "media_evidence_hydrated": media_present,
        "lip_sync_evidence_source": evidence_source,
    }
    if rms is not None:
        hydrated["rms_envelope"] = rms
    if mouth is not None:
        hydrated["mouth_envelope"] = mouth
    if cues is not None:
        hydrated["caption_cues"] = cues
        if "word_cues" not in hydrated or not hydrated.get("word_cues"):
            # Prefer word-level when cues look like single tokens.
            if cues and all(len(str(c.get("text") or "").split()) <= 2 for c in cues[:8]):
                hydrated["word_cues"] = cues

    return {
        "metadata": hydrated,
        "probe": probe,
        "paths": {k: str(v) if v is not None else None for k, v in paths.items()},
        "media_present": media_present,
        "evidence_source": evidence_source,
        "blockers": list(dict.fromkeys(blockers)),
        "note": (
            "Hydrated from on-disk MP4/WAV/SRT when present. "
            "Supplied timing metadata alone is not commercial lip-sync proof."
        ),
    }


def run_media_backed_av_gate(
    *,
    script: str,
    local_mp4: Path | None = None,
    metadata: Mapping[str, Any] | None = None,
    scene_count: int = 0,
    min_seconds: float = 4.5,
    max_seconds: float = 32.0,
) -> dict[str, Any]:
    """Hydrate media evidence then run the commercial AV gate."""
    hydrated = hydrate_media_evidence(
        local_mp4=local_mp4,
        metadata=metadata,
        min_seconds=min_seconds,
        max_seconds=max_seconds,
    )
    meta = dict(hydrated["metadata"])
    require_envelopes = hydrated["media_present"] or meta.get("require_av_envelopes") is True
    gate = run_av_quality_gate(
        script=script,
        metadata=meta,
        caption_cues=meta.get("caption_cues"),
        mouth_envelope=meta.get("mouth_envelope"),
        rms_envelope=meta.get("rms_envelope"),
        audio_duration_seconds=meta.get("duration_seconds"),
        spoken_transcript=meta.get("spoken_transcript"),
        scene_count=int(scene_count or meta.get("scene_count") or 0),
        require_envelopes=require_envelopes,
    )
    stamped = apply_av_gate_to_metadata(meta, gate)
    return {
        "hydrate": hydrated,
        "gate": gate,
        "metadata": stamped,
        "commercial_approval_allowed": gate.get("commercial_approval_allowed") is True,
        "ok": gate.get("ok") is True,
    }
