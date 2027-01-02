"""Local production entrypoint; no network or project database access."""
from pathlib import Path
import json
import tempfile
import subprocess
import shutil
from .motioncore_foundation import asset_digest
from .motioncore_pipeline import produce_segment

def verify_asset(path, manifest):
    path = Path(path).resolve(strict=True)
    digest = asset_digest(path)
    record = manifest.get(digest)
    if not isinstance(record, dict) or record.get("commercial_reviewed") is not True:
        raise PermissionError("Asset requires commercial rights review")
    if not all(isinstance(record.get(k), str) and record[k].strip()
               for k in ("license", "source", "reviewer")):
        raise ValueError("Incomplete rights evidence")
    return path

def produce_local(*, scene, model, config, manifest, rig, face, action,
                  viseme_map, text, scratch_root, start_frame, end_frame,
                  fps=24, approved=False):
    if approved is not True:
        raise PermissionError("Local execution approval required")
    scene, model, config = [verify_asset(p, manifest) for p in (scene, model, config)]
    if any(type(v) is not int for v in (start_frame, end_frame, fps)):
        raise ValueError("Invalid frame parameters")
    if not 1 <= fps <= 60 or not 1 <= start_frame < end_frame <= 100000:
        raise ValueError("Invalid frame range")
    worker = Path(__file__).with_name("motioncore_blender_worker.py")
    def prepare_scene(*, source, scratch_root, cues, fps, start_frame, end_frame):
        blender = shutil.which("blender")
        if not blender:
            raise RuntimeError("Blender unavailable")
        work = Path(tempfile.mkdtemp(prefix="motioncore-scene-", dir=scratch_root))
        output = work / "prepared.blend"
        spec = work / "spec.json"
        spec.write_text(json.dumps(dict(output=str(output), rig=rig, face=face,
            action=action, viseme_map=viseme_map, cues=cues, fps=fps,
            start_frame=start_frame, end_frame=end_frame)))
        subprocess.run([blender, "--disable-autoexec", "-b", str(source),
                        "--python-exit-code", "1", "--python", str(worker),
                        "--", str(spec)], check=True, capture_output=True,
                       timeout=300)
        if not output.is_file():
            raise RuntimeError("Blender worker did not produce scene")
        return output
    return produce_segment(scene=scene, model=model, config=config, text=text,
        scratch_root=scratch_root, prepare_scene=prepare_scene,
        start_frame=start_frame, end_frame=end_frame, fps=fps, approved=True)
