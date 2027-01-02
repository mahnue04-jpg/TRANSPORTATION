"""Trusted Blender worker. Run inside Blender with a prepared scene loaded.
No downloads or changes to original scene files.
"""
import json
import sys
from pathlib import Path
import bpy


def prepare(spec):
    source = Path(bpy.data.filepath).resolve(strict=True)
    output = Path(spec["output"]).resolve()
    if output == source or output.exists() or output.suffix != ".blend":
        raise ValueError("Expected a new isolated blend file")
    rig = bpy.data.objects[spec["rig"]]
    mesh = bpy.data.objects[spec["face"]]
    if rig.type != "ARMATURE" or mesh.type != "MESH":
        raise ValueError("Invalid character rig")
    fps = int(spec["fps"])
    if not 1 <= fps <= 60:
        raise ValueError("Invalid fps")
    scene = bpy.context.scene
    scene.render.fps = fps
    scene.render.fps_base = 1
    start, end = int(spec["start_frame"]), int(spec["end_frame"])
    if not 1 <= start < end:
        raise ValueError("Invalid frame range")
    scene.frame_start, scene.frame_end = start, end
    action = bpy.data.actions[spec["action"]]
    data = rig.animation_data_create()
    if data.action or len(data.nla_tracks):
        raise ValueError("Expected clean animation rig")
    track = data.nla_tracks.new()
    strip = track.strips.new(action.name, start, action)
    strip.repeat = max(1.0, (end-start+1)/max(1.0, strip.action_frame_end-strip.action_frame_start))
    strip.frame_end = end+1
    keys = mesh.data.shape_keys
    if keys is None or keys.animation_data is not None:
        raise ValueError("Expected clean facial shape keys")
    mapping = spec["viseme_map"]
    names = set(mapping.values())
    if not names or any(n not in keys.key_blocks or n == keys.reference_key.name for n in names):
        raise ValueError("Invalid viseme mapping")
    previous = 0
    for a,b,label in spec["cues"]:
        if not previous <= a < b <= (end-start+1)*1000/fps:
            raise ValueError("Invalid cue timing")
        if label not in mapping and label != "X":
            raise ValueError("Unmapped viseme")
        for name in names:
            key = keys.key_blocks[name]
            key.value = float(mapping.get(label) == name)
            key.keyframe_insert(data_path="value", frame=start+a*fps/1000)
        previous = b
    for name in names:
        key = keys.key_blocks[name]
        key.value = 0
        key.keyframe_insert(data_path="value", frame=start+previous*fps/1000)
    bpy.ops.wm.save_as_mainfile(filepath=str(output), copy=True)
    if not output.is_file():
        raise RuntimeError("Prepared scene missing")


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--")+1:]
    if len(args) != 1:
        raise ValueError("Expected one trusted JSON specification")
    prepare(json.loads(Path(args[0]).read_text()))
