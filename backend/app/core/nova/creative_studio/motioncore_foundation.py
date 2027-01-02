"""MotionCore offline foundation. No network, billing, or project mutation."""
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import shutil
import hashlib
import json

@dataclass(frozen=True)
class Cue:
    actor: str
    channel: str
    start_ms: int
    end_ms: int
    asset: str

CHANNELS = frozenset(("body", "face", "voice", "music", "camera", "world"))

def compile_timeline(cues, duration_ms):
    if type(duration_ms) is not int or duration_ms <= 0:
        raise ValueError("Invalid duration")
    tracks = {}
    for cue in cues:
        if not cue.actor or not cue.asset or cue.channel not in CHANNELS:
            raise ValueError("Invalid cue")
        if not (0 <= cue.start_ms < cue.end_ms <= duration_ms):
            raise ValueError("Cue outside scene")
        tracks.setdefault((cue.actor, cue.channel), []).append(cue)
    for track in tracks.values():
        track.sort(key=lambda c: c.start_ms)
        if any(a.end_ms > b.start_ms for a,b in zip(track,track[1:])):
            raise ValueError("Overlapping cues on exclusive track")
    return tuple(sorted((c for t in tracks.values() for c in t),
                        key=lambda c: (c.start_ms,c.actor,c.channel)))

def runtime_readiness():
    return {name: shutil.which(executable) for name,executable in
            {"blender":"blender","godot":"godot","ffmpeg":"ffmpeg",
             "ffprobe":"ffprobe"}.items()}

def asset_digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def scene_cache_key(cues, duration_ms, asset_hashes, render_settings):
    timeline = compile_timeline(cues,duration_ms)
    payload = {"timeline":[vars(c) for c in timeline],
               "duration_ms":duration_ms,"assets":asset_hashes,
               "render":render_settings}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,
                           separators=(",",":")).encode()).hexdigest()

def authorize_external_cost(estimate, approved_ceiling=0):
    estimate, ceiling = Decimal(str(estimate)), Decimal(str(approved_ceiling))
    if not estimate.is_finite() or not ceiling.is_finite():
        raise ValueError("Invalid cost")
    if estimate < 0 or ceiling < 0 or estimate > ceiling:
        raise PermissionError("External cost exceeds authorized ceiling")
    return estimate
