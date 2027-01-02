"""Opt-in local rendering adapter. No downloads, paid APIs or project writes.

Only trusted, locally authored Blender files may be supplied. This adapter
renders existing animation; it does not synthesize motion or speech.
"""
from pathlib import Path
import json
import shutil
import subprocess
import tempfile


def _tool(name):
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"Local executable unavailable: {name}")
    return path


def _run(args, timeout):
    return subprocess.run(args, check=True, capture_output=True,
                          text=True, timeout=timeout, shell=False)


def render_segment(blend_file, output_root, start_frame, end_frame,
                   fps=24, timeout=1800):
    """Render trusted animated scene into a new isolated MP4 directory."""
    if any(type(n) is not int for n in (start_frame, end_frame, fps)):
        raise ValueError("Frame parameters must be integers")
    if not 1 <= start_frame <= end_frame <= 100000:
        raise ValueError("Invalid frame range")
    if end_frame-start_frame >= 1800 or not 1 <= fps <= 60:
        raise ValueError("Segment exceeds local render limits")
    source = Path(blend_file).resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".blend":
        raise ValueError("Expected trusted local Blender scene")
    root = Path(output_root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected dedicated scratch directory")
    blender, ffmpeg, ffprobe = map(_tool, ("blender", "ffmpeg", "ffprobe"))
    work = Path(tempfile.mkdtemp(prefix="motioncore-", dir=root))
    try:
        _run([blender, "--disable-autoexec", "-b", str(source),
              "-o", str(work / "frame_#####"), "-F", "PNG",
              "-s", str(start_frame), "-e", str(end_frame), "-a"], timeout)
        expected = [work / f"frame_{n:05d}.png"
                    for n in range(start_frame, end_frame+1)]
        if not all(p.is_file() and p.stat().st_size for p in expected):
            raise RuntimeError("Incomplete frame sequence")
        output = work / "segment.mp4"
        _run([ffmpeg, "-nostdin", "-n", "-framerate", str(fps),
              "-start_number", str(start_frame), "-i",
              str(work / "frame_%05d.png"), "-frames:v",
              str(len(expected)), "-c:v", "libx264", "-pix_fmt", "yuv420p",
              "-movflags", "+faststart", str(output)], timeout)
        probe = _run([ffprobe, "-v", "error", "-count_frames",
                      "-select_streams", "v:0", "-show_streams",
                      "-of", "json", str(output)], 60)
        streams = json.loads(probe.stdout).get("streams", [])
        if not streams or int(streams[0].get("nb_read_frames", 0)) != len(expected):
            raise RuntimeError("Encoded frame count mismatch")
        for p in expected:
            p.unlink()
        return {"path": str(output), "frames": len(expected), "fps": fps,
                "duration_seconds": len(expected)/fps, "audio": False}
    except Exception:
        shutil.rmtree(work)
        raise
