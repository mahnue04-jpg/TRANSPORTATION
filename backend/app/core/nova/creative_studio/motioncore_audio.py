"""Offline audio adapters for trusted, preinstalled executables and licensed assets.
No automatic downloads. Piper model and voice rights must be reviewed separately.
Rhubarb provides approximate mouth cues, not verified phoneme-level alignment.
"""
from pathlib import Path
import json
import subprocess
import tempfile
import shutil
import wave


def _run(tool, args, timeout=180, text_input=None):
    exe = shutil.which(tool)
    if not exe:
        raise RuntimeError("Missing local executable: " + tool)
    return subprocess.run([exe, *map(str, args)], input=text_input,
                          text=True, capture_output=True, check=True,
                          timeout=timeout, shell=False)


def _scratch(root):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected dedicated scratch directory")
    return Path(tempfile.mkdtemp(prefix="motioncore-audio-", dir=root))


def synthesize(text, model, config, scratch_root):
    if not isinstance(text, str) or not text.strip() or len(text) > 5000:
        raise ValueError("Invalid speech text")
    model, config = (Path(p).resolve(strict=True) for p in (model, config))
    if not model.is_file() or not config.is_file():
        raise ValueError("Missing voice model or config")
    work = _scratch(scratch_root)
    output = work / "speech.wav"
    try:
        _run("piper", ["--model", model, "--config", config,
                       "--output_file", output], text_input=text+"\n")
        with wave.open(str(output), "rb") as audio:
            duration = audio.getnframes()/audio.getframerate()
        if duration <= 0:
            raise RuntimeError("Empty speech output")
        return {"ok": True, "path": str(output), "duration_seconds": duration}
    except Exception:
        shutil.rmtree(work)
        raise


def align_mouth(audio, scratch_root):
    audio = Path(audio).resolve(strict=True)
    work = _scratch(scratch_root)
    output = work / "mouth.json"
    try:
        _run("rhubarb", ["-f", "json", "-o", output, audio])
        from .motioncore_director import validate_alignment
        with wave.open(str(audio), "rb") as wav:
            duration_ms = 1000*wav.getnframes()/wav.getframerate()
        raw = json.loads(output.read_text())["mouthCues"]
        cues = validate_alignment(
            [(round(c["start"]*1000), round(c["end"]*1000), c["value"])
             for c in raw], duration_ms)
        return {"ok": True, "cues": cues, "path": str(output),
                "alignment_kind": "approximate_viseme"}
    except Exception:
        shutil.rmtree(work)
        raise


def mux_audio(video, audio, scratch_root):
    video, audio = (Path(p).resolve(strict=True) for p in (video, audio))
    work = _scratch(scratch_root)
    output = work / "movie.mp4"
    try:
        _run("ffmpeg", ["-nostdin", "-n", "-i", video, "-i", audio,
                        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                        "-af", "apad", "-shortest", "-c:a", "aac", "-movflags", "+faststart", output])
        probe = _run("ffprobe", ["-v", "error", "-show_streams",
                                "-of", "json", output])
        kinds = {s["codec_type"] for s in json.loads(probe.stdout)["streams"]}
        if not {"video", "audio"}.issubset(kinds):
            raise RuntimeError("Missing output streams")
        return {"ok": True, "path": str(output)}
    except Exception:
        shutil.rmtree(work)
        raise
