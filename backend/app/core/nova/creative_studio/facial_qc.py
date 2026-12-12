"""Facial-region inspection for presenter sync proofs.

Detects near-static mouth shapes across speech frames. Does not replace
owner audiovisual inspection. Never contacts paid providers.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageStat


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def extract_frame_jpegs(video_path: str | Path, *, times_s: list[float], out_dir: str | Path) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for t in times_s:
        dest = out / f"frame_{t:.2f}.jpg"
        subprocess.run(
            [
                _ffmpeg(),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{t:.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                str(dest),
            ],
            check=True,
            capture_output=True,
        )
        paths.append(dest)
    return paths


def mouth_region_crop(image: Image.Image) -> Image.Image:
    """Approximate lower-face band (portrait talking-head / full-body safe)."""
    gray = image.convert("L")
    w, h = gray.size
    # Lower-middle face; works for 9:16 full-body where face is upper third
    return gray.crop((int(w * 0.32), int(h * 0.22), int(w * 0.68), int(h * 0.40)))


def analyze_mouth_motion_from_frames(frame_paths: list[Path]) -> dict[str, Any]:
    if len(frame_paths) < 2:
        return {
            "ok": False,
            "blockers": ["INSUFFICIENT_FRAMES"],
            "mean_abs_diff": None,
            "static_mouth_suspected": True,
        }
    crops = []
    for p in frame_paths:
        im = Image.open(p)
        crops.append(mouth_region_crop(im))
    base = crops[0]
    diffs: list[float] = []
    for crop in crops[1:]:
        # Resize to common size if needed
        if crop.size != base.size:
            crop = crop.resize(base.size)
        diff = ImageChops.difference(crop, base)
        diffs.append(float(ImageStat.Stat(diff).mean[0]))
    mean_diff = sum(diffs) / len(diffs)
    # Empirically: Test A static smile scored ~2–4/255. Real articulation typically >> 8.
    static = mean_diff < 6.0
    blockers = ["STATIC_MOUTH_SHAPES"] if static else []
    return {
        "ok": not static,
        "blockers": blockers,
        "mean_abs_diff": round(mean_diff, 3),
        "per_frame_diff_vs_first": [round(d, 3) for d in diffs],
        "static_mouth_threshold": 6.0,
        "static_mouth_suspected": static,
        "frame_count": len(frame_paths),
        "not_owner_listening_substitute": True,
    }


def probe_audio_silence_tail(
    video_or_audio: str | Path,
    *,
    speech_end_guess_s: float | None = None,
) -> dict[str, Any]:
    """Detect trailing near-silence after speech using ffmpeg silencedetect."""
    path = Path(video_or_audio)
    cmd = [
        _ffmpeg(),
        "-hide_banner",
        "-i",
        str(path),
        "-af",
        "silencedetect=noise=-35dB:d=0.25",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    log = (proc.stderr or "") + (proc.stdout or "")
    silences: list[dict[str, float]] = []
    start = None
    for line in log.splitlines():
        if "silence_start:" in line:
            try:
                start = float(line.split("silence_start:")[-1].strip().split()[0])
            except ValueError:
                start = None
        if "silence_end:" in line and start is not None:
            try:
                end = float(line.split("silence_end:")[-1].strip().split("|")[0].strip())
                silences.append({"start": start, "end": end})
            except ValueError:
                pass
            start = None
    # ffprobe duration
    dur_raw = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nk=1:nw=1", str(path)],
        capture_output=True,
        text=True,
    ).stdout.strip()
    try:
        duration = float(dur_raw)
    except ValueError:
        duration = 0.0
    tail_silence = False
    if silences and duration > 0:
        last = silences[-1]
        # Silence covering the last 0.4s+ of the clip is a tail
        if last["end"] >= duration - 0.05 and (last["end"] - last["start"]) >= 0.4:
            tail_silence = True
    return {
        "duration_seconds": duration,
        "silences": silences,
        "tail_silence_detected": tail_silence,
        "blockers": ["SILENCE_TAIL_PRESENT"] if tail_silence else [],
        "ok": not tail_silence,
    }


def inspect_presenter_video(
    video_path: str | Path,
    *,
    sample_times_s: list[float] | None = None,
    work_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Combined facial + silence inspection. Fail-closed for static mouths."""
    video = Path(video_path)
    if not video.is_file():
        return {"ok": False, "blockers": ["VIDEO_MISSING"], "path": str(video)}

    dur_raw = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nk=1:nw=1", str(video)],
        capture_output=True,
        text=True,
    ).stdout.strip()
    duration = float(dur_raw or "0") or 0.0
    if not sample_times_s:
        if duration <= 0:
            sample_times_s = [0.2, 0.8, 1.5]
        else:
            sample_times_s = [
                max(0.05, duration * x)
                for x in (0.05, 0.2, 0.4, 0.6, 0.8, 0.95)
            ]

    tmp_owned = work_dir is None
    work = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="nova_facial_qc_"))
    try:
        frames = extract_frame_jpegs(video, times_s=sample_times_s, out_dir=work / "frames")
        mouth = analyze_mouth_motion_from_frames(frames)
        silence = probe_audio_silence_tail(video)
        blockers = list(dict.fromkeys([*(mouth.get("blockers") or []), *(silence.get("blockers") or [])]))
        return {
            "schema": "nova_presenter_facial_qc_v1",
            "ok": not blockers,
            "blockers": blockers,
            "duration_seconds": duration,
            "mouth_motion": mouth,
            "silence": silence,
            "sample_times_s": sample_times_s,
            "human_audiovisual_inspection_required": True,
            "automated_acceptance_forbidden": True,
            "path": str(video),
        }
    finally:
        if tmp_owned:
            # leave frames only when caller provided work_dir
            pass


def inspect_and_write_report(video_path: str | Path, out_json: str | Path) -> dict[str, Any]:
    report = inspect_presenter_video(video_path)
    Path(out_json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
