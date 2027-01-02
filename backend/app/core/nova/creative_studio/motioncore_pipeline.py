"""Explicitly approved local pipeline for trusted, prepared animated scenes.
No downloads, deployment, database access or paid API calls.
Facial animation preparation must be supplied by a trusted Blender worker.
"""
from pathlib import Path
import shutil
import subprocess
import json
from .motioncore_audio import synthesize, align_mouth, mux_audio
from .motioncore_render import render_segment
from .motioncore_foundation import authorize_external_cost


def preflight():
    tools = {name: shutil.which(name) for name in
             ("blender", "piper", "rhubarb", "ffmpeg", "ffprobe")}
    return {"ready": all(tools.values()), "tools": tools,
            "missing": [name for name, path in tools.items() if not path]}


def produce_segment(*, scene, text, model, config, scratch_root,
                    prepare_scene, start_frame, end_frame, fps=24,
                    approved=False):
    """Run speech, alignment, trusted animation preparation, render and mux.
    prepare_scene must create a new blend file inside scratch_root and apply
    compatible body actions and visemes. Never pass untrusted callbacks.
    """
    authorize_external_cost(0, 0)
    if approved is not True:
        raise PermissionError("Local execution approval required")
    readiness = preflight()
    if not readiness["ready"]:
        raise RuntimeError("Missing runtime: " + ", ".join(readiness["missing"]))
    if not callable(prepare_scene):
        raise ValueError("Trusted animation worker required")
    root = Path(scratch_root).resolve(strict=True)
    source = Path(scene).resolve(strict=True)
    if not root.is_dir() or not source.is_file():
        raise ValueError("Invalid scratch or source")
    speech = synthesize(text, model, config, root)
    alignment = align_mouth(speech["path"], root)
    duration = (end_frame-start_frame+1)/fps
    if speech["duration_seconds"] > duration:
        raise ValueError("Dialogue exceeds scene duration")
    prepared = Path(prepare_scene(source=source, scratch_root=root,
                    cues=alignment["cues"], fps=fps,
                    start_frame=start_frame, end_frame=end_frame)).resolve(strict=True)
    if prepared == source or not prepared.is_relative_to(root):
        raise ValueError("Worker must return an isolated scene copy")
    video = render_segment(prepared, root, start_frame, end_frame, fps)
    result = mux_audio(video["path"], speech["path"], root)
    probe = subprocess.run([readiness["tools"]["ffprobe"], "-v", "error",
                            "-show_format", "-show_streams", "-of", "json",
                            result["path"]], check=True, capture_output=True,
                           text=True, timeout=60)
    metadata = json.loads(probe.stdout)
    if abs(float(metadata["format"]["duration"])-duration) > 0.15:
        raise RuntimeError("Unexpected final duration")
    subprocess.run([readiness["tools"]["ffmpeg"], "-nostdin", "-v", "error",
                    "-xerror", "-i", result["path"], "-f", "null", "-"],
                   check=True, capture_output=True, timeout=180)
    return {"ok": True, "path": result["path"], "duration_seconds": duration,
            "alignment_kind": alignment["alignment_kind"],
            "quality_review_required": True}
