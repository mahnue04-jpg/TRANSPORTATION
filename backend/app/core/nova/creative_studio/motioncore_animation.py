"""Blender-side adapter for trusted, pre-rigged characters and local motion clips.
Requires bpy inside Blender. No network, model downloads or project saves.
"""
import math


def apply_motion(rig, action, start_frame, end_frame, source_start, source_end):
    """Schedule an existing compatible skeletal animation action on an NLA track."""
    if rig.type != "ARMATURE":
        raise ValueError("Expected skeletal armature")
    if not all(math.isfinite(v) for v in
               (start_frame, end_frame, source_start, source_end)):
        raise ValueError("Nonfinite animation timing")
    if start_frame < 1 or end_frame <= start_frame or source_end <= source_start:
        raise ValueError("Invalid animation range")
    if source_start < action.frame_range[0] or source_end > action.frame_range[1]:
        raise ValueError("Clip exceeds source action")
    data = rig.animation_data_create()
    if data.action is not None:
        raise ValueError("Use an isolated rig without an active action")
    for track in data.nla_tracks:
        for strip in track.strips:
            if start_frame < strip.frame_end and end_frame > strip.frame_start:
                raise ValueError("Overlapping body animation")
    track = data.nla_tracks.new()
    track.name = "MotionCore Body"
    try:
        strip = track.strips.new(action.name, int(start_frame), action)
        strip.action_frame_start = source_start
        strip.action_frame_end = source_end
        strip.frame_start = start_frame
        strip.scale = (end_frame-start_frame)/(source_end-source_start)
        strip.extrapolation = "NOTHING"
        return strip
    except Exception:
        data.nla_tracks.remove(track)
        raise


def apply_face(mesh, cues, fps, origin_frame=1):
    """Keyframe supplied aligned viseme/expression weights on an isolated mesh.

    cues: iterable of (milliseconds, {shape_key_name: weight}).
    Timing must come from real audio alignment, not estimated text duration.
    """
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("Invalid frame rate")
    keys = mesh.data.shape_keys
    if keys is None:
        raise ValueError("Character has no facial shape keys")
    cues = list(cues)
    previous = -1
    names = set()
    for ms, weights in cues:
        if not math.isfinite(ms) or ms < 0 or ms <= previous:
            raise ValueError("Invalid or unordered facial timing")
        previous = ms
        for name, weight in weights.items():
            if name == keys.reference_key.name or name not in keys.key_blocks:
                raise ValueError("Unknown facial shape key")
            if not math.isfinite(weight) or not 0 <= weight <= 1:
                raise ValueError("Invalid facial weight")
            names.add(name)
    if not cues or not names:
        raise ValueError("No facial animation supplied")
    for ms, weights in cues:
        frame = origin_frame + ms*fps/1000
        for name in sorted(names):
            key = keys.key_blocks[name]
            key.value = weights.get(name, 0.0)
            key.keyframe_insert(data_path="value", frame=frame,
                                group="MotionCore Face")
    return len(cues)
