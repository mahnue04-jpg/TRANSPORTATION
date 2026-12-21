"""Continuous presenter timeline and offline quality checks.

This module plans one uninterrupted presenter performance for 15, 30, and 60
seconds. It does not call paid providers and it does not restart the presenter
pose at an internal segment boundary. Video generation stays blocked until a
local, commercially permitted runtime is actually present.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import wave
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.pipeline_verify import _ffmpeg_bin, _probe_seconds, verify_av_sync

SUPPORTED_DURATIONS = (15, 30, 60)
NARRATION_PATH = Path("/opt/cursor/artifacts/crystal-continuous-engine/continuous-narration-15s.wav")
_HOLD_DIFF = 0.4
_CUT_DIFF = 40.0
_MAX_INTERNAL_SILENCE = 0.8


def local_presenter_runtime() -> dict[str, Any]:
    """Report whether a local presenter runtime exists. Never installs or downloads."""
    modules = {
        name: importlib.util.find_spec(name) is not None
        for name in ("torch", "onnxruntime", "cv2", "mediapipe")
    }
    missing = [name for name, present in modules.items() if not present]
    return {
        "modules": modules,
        "missing_modules": missing,
        "local_generation_ready": False,
        "paid_provider_allowed": False,
        "reason": (
            "No local presenter or lip-sync runtime is installed. "
            "Billable motion and lip-sync providers stay disabled."
        ),
    }


def plan_continuous_presenter(
    duration_seconds: int,
    *,
    narration_seconds: float,
    identity: str = "Crystal",
) -> dict[str, Any]:
    """Plan one continuous performance. Internal cuts may not reset the pose."""
    duration = int(duration_seconds)
    if duration not in SUPPORTED_DURATIONS:
        raise ValueError("Presenter duration must be 15, 30, or 60 seconds.")
    spoken = max(0.0, float(narration_seconds))
    if spoken <= 0:
        raise ValueError("Continuous narration must be generated before presenter movement.")
    if spoken > duration + 0.05:
        raise ValueError("Narration is longer than the commercial duration.")
    runtime = local_presenter_runtime()
    return {
        "identity": identity,
        "duration_seconds": duration,
        "narration_seconds": round(spoken, 3),
        "closing_hold_seconds": round(max(0.0, duration - spoken), 3),
        "narration_first": True,
        "pose_restart_allowed": False,
        "forward_movement_required": True,
        "mouth_closed_during_silence": True,
        "segment_boundaries_continue_pose": True,
        "supported_durations": list(SUPPORTED_DURATIONS),
        "generation_ready": False,
        "paid_generation": False,
        "runtime": runtime,
        "blocked_reason": runtime["reason"],
    }


def _fps_from_rate(raw: str) -> float:
    text = str(raw or "").strip()
    if not text or text == "0/0":
        return 0.0
    if "/" in text:
        numerator, denominator = text.split("/", 1)
        try:
            denom = float(denominator)
            if denom == 0:
                return 0.0
            return float(numerator) / denom
        except ValueError:
            return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _probe_fps(path: Path) -> float:
    try:
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=r_frame_rate",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if probe.returncode == 0:
            fps = _fps_from_rate(probe.stdout)
            if fps > 0:
                return fps
    except Exception:
        pass
    try:
        run = subprocess.run(
            [_ffmpeg_bin(), "-hide_banner", "-i", str(path)],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception:
        return 0.0
    text = (run.stderr or "") + (run.stdout or "")
    match = re.search(r"Video:.*?(\d+(?:\.\d+)?)\s*fps", text)
    if not match:
        return 0.0
    return float(match.group(1))


def _decode_gray_frames(path: Path, *, width: int = 134, height: int = 240) -> tuple[int, bytes]:
    raw = subprocess.check_output(
        [
            _ffmpeg_bin(),
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-vf",
            f"scale={width}:{height},format=gray",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    size = width * height
    return size, raw[: len(raw) - (len(raw) % size)]


def _frame_diff(left: bytes, right: bytes) -> float:
    if not left or len(left) != len(right):
        return 0.0
    return sum(abs(right[index] - left[index]) for index in range(len(left))) / len(left)


def _silence_windows(path: Path) -> tuple[bool, list[dict[str, float]]]:
    if not path.is_file():
        return False, []
    try:
        run = subprocess.run(
            [
                _ffmpeg_bin(),
                "-hide_banner",
                "-i",
                str(path),
                "-af",
                "silencedetect=noise=-35dB:d=0.25",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    except Exception:
        return False, []
    if run.returncode != 0:
        return False, []
    windows: list[dict[str, float]] = []
    start: float | None = None
    for line in (run.stderr or "").splitlines():
        if "silence_start:" in line:
            start = float(line.split("silence_start:")[-1].strip())
        elif "silence_end:" in line and start is not None:
            end_text = line.split("silence_end:")[-1].split("|")[0].strip()
            end = float(end_text)
            windows.append({"start": start, "end": end, "duration": round(end - start, 3)})
            start = None
    if start is not None:
        end = _probe_seconds(path)
        if end > start:
            windows.append({"start": start, "end": end, "duration": round(end - start, 3)})
    return True, windows


def _audio_gaps(windows: list[dict[str, float]], media_seconds: float) -> list[dict[str, float]]:
    """Return internal silences. A closing hold that runs to the end is allowed."""
    gaps: list[dict[str, float]] = []
    for row in windows:
        if row["duration"] <= _MAX_INTERNAL_SILENCE:
            continue
        reaches_end = media_seconds > 0 and row["end"] >= media_seconds - 0.08
        if reaches_end and row["start"] > 0.05:
            continue
        gaps.append(row)
    return gaps


def inspect_presenter_quality(
    video_path: str | Path,
    audio_path: str | Path | None = None,
    *,
    expect_continuous_pose: bool = True,
) -> dict[str, Any]:
    """Measure continuity defects. This does not verify phoneme-level lip sync."""
    video = Path(video_path)
    audio = Path(audio_path) if audio_path is not None else None
    size, raw = _decode_gray_frames(video)
    frame_count = len(raw) // size if size else 0
    fps = _probe_fps(video)
    held = 0
    cuts: list[dict[str, float]] = []
    previous: bytes | None = None
    for index in range(frame_count):
        frame = raw[index * size : (index + 1) * size]
        if previous is not None:
            diff = _frame_diff(previous, frame)
            if diff < _HOLD_DIFF:
                held += 1
            if diff > _CUT_DIFF:
                cut = {"frame": index, "diff": round(diff, 2)}
                if fps > 0:
                    cut["time_seconds"] = round(index / fps, 3)
                cuts.append(cut)
        previous = frame
    audio_target = audio or video
    scan_ok, silence = _silence_windows(audio_target)
    media_seconds = _probe_seconds(audio_target)
    long_gaps = _audio_gaps(silence, media_seconds) if scan_ok else []
    sync = verify_av_sync(video, audio)
    repeated_ratio = (held / max(1, frame_count - 1)) if frame_count else 0.0
    continuity_ok = not cuts if expect_continuous_pose else True
    return {
        "video_path": str(video),
        "frame_count": frame_count,
        "fps": round(fps, 3) if fps > 0 else None,
        "held_frame_transitions": held,
        "held_frame_ratio": round(repeated_ratio, 3),
        "abrupt_transitions": cuts,
        "audio_gaps": long_gaps,
        "silence_windows": silence,
        "audio_scan_ok": scan_ok,
        "sync": sync,
        "repeated_frames_ok": held == 0,
        "abrupt_transitions_ok": continuity_ok,
        "audio_gaps_ok": scan_ok and not long_gaps,
        "lip_sync_verified": False,
        "motion_reversal_checked": False,
        "motion_reversal_note": "Direction tracking needs a local vision runtime that is not installed.",
    }


def wav_seconds(path: str | Path) -> float:
    target = Path(path)
    with wave.open(str(target), "rb") as handle:
        rate = float(handle.getframerate() or 1)
        return handle.getnframes() / rate


_BILLABLE_PROVIDERS = {
    "kling",
    "kling-v3",
    "kling-lipsync",
    "fal",
    "fal_kling",
    "runway",
    "openai",
    "sync",
    "sync.so",
}
_NONCOMMERCIAL_PROVIDERS = {"wav2lip"}
_LOCAL_PROVIDERS = {"local", "local-continuous", "musetalk", "latentsync", "liveportrait"}


def detect_presenter_capabilities() -> dict[str, Any]:
    """Detect local runtimes only. Never installs packages or calls a paid provider."""
    modules = {
        name: importlib.util.find_spec(name) is not None
        for name in ("torch", "onnxruntime", "openvino", "cv2", "mediapipe")
    }
    cuda_available = False
    if modules["torch"]:
        try:
            import torch

            cuda_available = bool(torch.cuda.is_available())
        except Exception:
            cuda_available = False
    return {
        "modules": modules,
        "cuda_available": cuda_available,
        "intel_runtime_present": bool(modules["openvino"] or modules["onnxruntime"]),
        "local_generation_ready": False,
        "paid_provider_allowed": False,
        "paid_credits_consumed": 0,
    }


def narration_sync_plan(
    narration_path: str | Path,
    *,
    duration_seconds: int,
) -> dict[str, Any]:
    """Map speech and silence so a later generator can close the mouth in pauses."""
    plan = plan_continuous_presenter(
        duration_seconds,
        narration_seconds=wav_seconds(narration_path) if Path(narration_path).suffix.lower() == ".wav" else _probe_seconds(Path(narration_path)),
    )
    scan_ok, silence = _silence_windows(Path(narration_path))
    spoken = float(plan["narration_seconds"])
    mouth_closed = [
        row
        for row in silence
        if row["duration"] >= 0.25
    ]
    if plan["closing_hold_seconds"] > 0:
        mouth_closed.append(
            {
                "start": spoken,
                "end": float(plan["duration_seconds"]),
                "duration": plan["closing_hold_seconds"],
            }
        )
    return {
        "duration_seconds": plan["duration_seconds"],
        "narration_seconds": spoken,
        "closing_hold_seconds": plan["closing_hold_seconds"],
        "audio_scan_ok": scan_ok,
        "silence_windows": silence,
        "mouth_closed_windows": mouth_closed if scan_ok else [],
        "mouth_closed_during_silence": True,
        "lip_sync_verified": False,
    }


def request_continuous_performance(
    duration_seconds: int,
    *,
    narration_path: str | Path,
    provider: str = "local",
) -> dict[str, Any]:
    """Refuse unsupported presenter generation without contacting a paid provider."""
    selected = str(provider or "local").strip().lower()
    narration = Path(narration_path)
    spoken = wav_seconds(narration) if narration.suffix.lower() == ".wav" and narration.is_file() else _probe_seconds(narration)
    plan = plan_continuous_presenter(duration_seconds, narration_seconds=spoken)
    capabilities = detect_presenter_capabilities()
    sync = narration_sync_plan(narration, duration_seconds=duration_seconds) if narration.is_file() else None
    billable = selected in _BILLABLE_PROVIDERS
    noncommercial = selected in _NONCOMMERCIAL_PROVIDERS
    local = selected in _LOCAL_PROVIDERS
    if billable:
        reason = "Billable presenter providers stay disabled. No paid credit was used."
    elif noncommercial:
        reason = "This presenter model is not cleared for commercial use."
    elif not local:
        reason = "Unknown presenter provider. Generation was refused."
    elif selected == "latentsync":
        reason = "LatentSync inference requires CUDA. This runtime is not available."
    elif selected == "liveportrait":
        reason = "LivePortrait is not an audio-driven generator, and its bundled face models are not cleared for commercial use."
    elif selected == "musetalk":
        reason = "MuseTalk needs a continuous source performance, CUDA-class inference, and model weights that are not installed."
    else:
        reason = plan["blocked_reason"]
    return {
        "accepted": False,
        "generated": False,
        "provider": selected,
        "billable_provider": billable,
        "paid_credits_consumed": 0,
        "network_called": False,
        "plan": plan,
        "sync": sync,
        "capabilities": capabilities,
        "reason": reason,
    }


def existing_continuous_narration() -> dict[str, Any]:
    path = NARRATION_PATH
    if not path.is_file():
        return {"present": False, "path": str(path), "duration_seconds": 0.0}
    probed = _probe_seconds(path)
    measured = wav_seconds(path)
    return {
        "present": True,
        "path": str(path),
        "duration_seconds": round(measured, 3),
        "probed_seconds": round(probed, 3),
    }
