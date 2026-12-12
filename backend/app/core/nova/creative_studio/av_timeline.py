"""Unified audiovisual production timeline for Creative Studio.

All tracks share one timebase. Prevents accumulated drift across scenes.
"""

from __future__ import annotations

import json
import uuid
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


TRACK_KINDS = (
    "video_scenes",
    "master_narration",
    "character_dialogue",
    "background_music",
    "sound_effects",
    "captions",
    "transitions",
    "end_cards",
)


@dataclass
class TimelineClip:
    clip_id: str
    track: str
    start: float
    end: float
    label: str = ""
    asset_path: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def duration(self) -> float:
        return max(0.0, float(self.end) - float(self.start))


@dataclass
class Timeline:
    timeline_id: str
    fps: float = 24.0
    timebase: str = "seconds"
    duration: float = 0.0
    clips: list[TimelineClip] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    redo_stack: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def as_dict(self) -> dict[str, Any]:
        return {
            "timeline_id": self.timeline_id,
            "fps": self.fps,
            "timebase": self.timebase,
            "duration": self.duration,
            "clips": [c.as_dict() for c in self.clips],
            "tracks": {k: [c.as_dict() for c in self.clips if c.track == k] for k in TRACK_KINDS},
            "can_undo": bool(self.history),
            "can_redo": bool(self.redo_stack),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


_TIMELINES: dict[str, Timeline] = {}


def create_timeline(*, timeline_id: str | None = None, fps: float = 24.0) -> dict[str, Any]:
    tid = timeline_id or f"tl_{uuid.uuid4().hex[:10]}"
    tl = Timeline(timeline_id=tid, fps=fps)
    _TIMELINES[tid] = tl
    return tl.as_dict()


def get_timeline(timeline_id: str) -> dict[str, Any] | None:
    tl = _TIMELINES.get(timeline_id)
    return tl.as_dict() if tl else None


def _snapshot(tl: Timeline) -> dict[str, Any]:
    return {
        "duration": tl.duration,
        "clips": [c.as_dict() for c in tl.clips],
    }


def _restore(tl: Timeline, snap: dict[str, Any]) -> None:
    tl.duration = float(snap["duration"])
    tl.clips = [
        TimelineClip(
            clip_id=c["clip_id"],
            track=c["track"],
            start=float(c["start"]),
            end=float(c["end"]),
            label=c.get("label") or "",
            asset_path=c.get("asset_path"),
            meta=dict(c.get("meta") or {}),
        )
        for c in snap["clips"]
    ]
    tl.updated_at = _now()


def _mutate(tl: Timeline) -> None:
    tl.history.append(_snapshot(tl))
    tl.redo_stack.clear()
    if len(tl.history) > 50:
        tl.history = tl.history[-50:]


def add_clip(
    timeline_id: str,
    *,
    track: str,
    start: float,
    end: float,
    label: str = "",
    asset_path: str | None = None,
    meta: dict[str, Any] | None = None,
    clip_id: str | None = None,
) -> dict[str, Any]:
    tl = _TIMELINES.get(timeline_id)
    if not tl:
        raise KeyError(f"Unknown timeline: {timeline_id}")
    if track not in TRACK_KINDS:
        raise ValueError(f"Unknown track: {track}. Expected one of {TRACK_KINDS}")
    if end < start:
        raise ValueError("end must be >= start")
    _mutate(tl)
    clip = TimelineClip(
        clip_id=clip_id or f"clip_{uuid.uuid4().hex[:8]}",
        track=track,
        start=float(start),
        end=float(end),
        label=label,
        asset_path=asset_path,
        meta=dict(meta or {}),
    )
    tl.clips.append(clip)
    tl.duration = max(tl.duration, clip.end)
    tl.updated_at = _now()
    return clip.as_dict()


def trim_clip(timeline_id: str, clip_id: str, *, start: float | None = None, end: float | None = None) -> dict[str, Any]:
    tl = _TIMELINES.get(timeline_id)
    if not tl:
        raise KeyError(f"Unknown timeline: {timeline_id}")
    clip = next((c for c in tl.clips if c.clip_id == clip_id), None)
    if not clip:
        raise KeyError(f"Unknown clip: {clip_id}")
    _mutate(tl)
    if start is not None:
        clip.start = float(start)
    if end is not None:
        clip.end = float(end)
    if clip.end < clip.start:
        raise ValueError("invalid trim")
    tl.duration = max((c.end for c in tl.clips), default=0.0)
    tl.updated_at = _now()
    return clip.as_dict()


def replace_clip_asset(timeline_id: str, clip_id: str, asset_path: str, *, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    tl = _TIMELINES.get(timeline_id)
    if not tl:
        raise KeyError(f"Unknown timeline: {timeline_id}")
    clip = next((c for c in tl.clips if c.clip_id == clip_id), None)
    if not clip:
        raise KeyError(f"Unknown clip: {clip_id}")
    _mutate(tl)
    clip.asset_path = asset_path
    if meta:
        clip.meta.update(meta)
    tl.updated_at = _now()
    return clip.as_dict()


def scrub(timeline_id: str, t: float) -> dict[str, Any]:
    tl = _TIMELINES.get(timeline_id)
    if not tl:
        raise KeyError(f"Unknown timeline: {timeline_id}")
    t = float(t)
    frame = int(round(t * tl.fps))
    active = [c.as_dict() for c in tl.clips if c.start <= t < c.end or (t == tl.duration and c.end == tl.duration)]
    return {
        "timeline_id": timeline_id,
        "t": t,
        "frame": frame,
        "fps": tl.fps,
        "active_clips": active,
    }


def align_audio_to_master(timeline_id: str, *, master_clip_id: str) -> dict[str, Any]:
    """Rebase caption/dialogue clip starts relative to master narration start (drift guard)."""
    tl = _TIMELINES.get(timeline_id)
    if not tl:
        raise KeyError(f"Unknown timeline: {timeline_id}")
    master = next((c for c in tl.clips if c.clip_id == master_clip_id), None)
    if not master or master.track != "master_narration":
        raise ValueError("master_clip_id must reference a master_narration clip")
    _mutate(tl)
    offset = master.start
    shifted = 0
    for c in tl.clips:
        if c.track in {"captions", "character_dialogue"} and c.meta.get("relative_to_master"):
            # relative times stored in meta
            rel_start = float(c.meta.get("rel_start", 0.0))
            rel_end = float(c.meta.get("rel_end", c.duration))
            c.start = offset + rel_start
            c.end = offset + rel_end
            shifted += 1
    tl.duration = max((c.end for c in tl.clips), default=0.0)
    tl.updated_at = _now()
    return {"shifted_clips": shifted, "master_start": offset, "duration": tl.duration}


def undo(timeline_id: str) -> dict[str, Any]:
    tl = _TIMELINES.get(timeline_id)
    if not tl:
        raise KeyError(f"Unknown timeline: {timeline_id}")
    if not tl.history:
        raise RuntimeError("nothing to undo")
    tl.redo_stack.append(_snapshot(tl))
    snap = tl.history.pop()
    _restore(tl, snap)
    return tl.as_dict()


def redo(timeline_id: str) -> dict[str, Any]:
    tl = _TIMELINES.get(timeline_id)
    if not tl:
        raise KeyError(f"Unknown timeline: {timeline_id}")
    if not tl.redo_stack:
        raise RuntimeError("nothing to redo")
    tl.history.append(_snapshot(tl))
    snap = tl.redo_stack.pop()
    _restore(tl, snap)
    return tl.as_dict()


def build_from_master_narration(
    *,
    timeline_id: str,
    narration: dict[str, Any],
    scene_plan: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Seed timeline from an approved (or draft) master narration — one audio authority."""
    create_timeline(timeline_id=timeline_id)
    tl = _TIMELINES[timeline_id]
    dur = float(narration.get("duration_seconds") or 0.0)
    add_clip(
        timeline_id,
        track="master_narration",
        start=0.0,
        end=dur,
        label="master_narration",
        asset_path=narration.get("audio_path"),
        clip_id="master_audio",
        meta={"job_id": narration.get("job_id"), "authoritative": True},
    )
    for i, w in enumerate(narration.get("word_timestamps") or []):
        # Store relative caption segments for drift-safe align
        add_clip(
            timeline_id,
            track="captions",
            start=float(w["start"]),
            end=float(w["end"]),
            label=str(w.get("word") or ""),
            clip_id=f"cap_{i}",
            meta={
                "relative_to_master": True,
                "rel_start": float(w["start"]),
                "rel_end": float(w["end"]),
                "display_safe": True,
            },
        )
    for i, scene in enumerate(scene_plan or []):
        add_clip(
            timeline_id,
            track="video_scenes",
            start=float(scene.get("start", 0.0)),
            end=float(scene.get("end", dur)),
            label=scene.get("label") or f"scene_{i}",
            asset_path=scene.get("asset_path"),
            meta=dict(scene.get("meta") or {}),
        )
    # End card after narration
    add_clip(
        timeline_id,
        track="end_cards",
        start=dur,
        end=dur + 2.0,
        label="getamicor.com",
        meta={"cta": "getamicor.com"},
    )
    return get_timeline(timeline_id) or {}


def export_timeline_json(timeline_id: str, path: str | Path) -> str:
    data = get_timeline(timeline_id)
    if not data:
        raise KeyError(timeline_id)
    Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return str(path)
