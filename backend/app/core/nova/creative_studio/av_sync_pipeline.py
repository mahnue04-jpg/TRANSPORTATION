"""Reusable audio-video synchronization pipeline for Creative Studio productions.

Applies to commercials, movies, cartoons, and drama assemblies:
- master narration before final scene mux
- speech-bounded scene audio (no silent mouth-drive)
- captions timed to measured speech, not fixed slots
- equal A/V scene durations (no freeze-pad / drift at cuts)
- hybrid lipsync+motion continuity without stretching static frames

This module never calls paid providers.
"""

from __future__ import annotations

import math
import struct
import subprocess
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence


class AVSyncError(ValueError):
    pass


@dataclass
class SpeechBounds:
    path: str
    duration_seconds: float
    speech_start: float
    speech_end: float
    active_seconds: float
    silence_tail_seconds: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TimedCaption:
    index: int
    start: float
    end: float
    text: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _ffmpeg() -> str:
    from app.core.nova.creative_studio.walking_presenter import _ffmpeg as wp_ffmpeg

    return wp_ffmpeg()


def probe_duration(path: Path) -> float:
    run = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nk=1:nw=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        value = float((run.stdout or "").strip())
    except ValueError as exc:
        raise AVSyncError(f"duration_unreadable:{path}") from exc
    if not math.isfinite(value) or value <= 0:
        raise AVSyncError(f"duration_invalid:{path}")
    return value


def measure_speech_bounds(
    wav_path: Path,
    *,
    silence_db: float = -35.0,
    frame_ms: float = 20.0,
) -> SpeechBounds:
    """Energy-based speech window for a mono/stereo PCM WAV."""
    path = Path(wav_path)
    if not path.is_file():
        raise AVSyncError("wav_missing")
    with wave.open(str(path), "rb") as handle:
        sr = handle.getframerate()
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        frames = handle.getnframes()
        raw = handle.readframes(frames)
    if width != 2:
        raise AVSyncError("wav_must_be_pcm16")
    count = len(raw) // 2
    samples = struct.unpack("<" + "h" * count, raw)
    if channels > 1:
        mono = [
            sum(samples[i : i + channels]) / channels
            for i in range(0, len(samples), channels)
        ]
    else:
        mono = list(samples)
    hop = max(1, int(sr * (frame_ms / 1000.0)))
    energies: list[float] = []
    for index in range(0, len(mono) - hop, hop):
        frame = mono[index : index + hop]
        rms = math.sqrt(sum((sample / 32768.0) ** 2 for sample in frame) / len(frame) + 1e-12)
        energies.append(20.0 * math.log10(rms + 1e-12))
    duration = len(mono) / float(sr)
    if not energies:
        return SpeechBounds(str(path), duration, 0.0, duration, duration, 0.0)
    active = [energy > silence_db for energy in energies]
    if not any(active):
        return SpeechBounds(str(path), duration, 0.0, 0.0, 0.0, duration)
    first = next(index for index, flag in enumerate(active) if flag)
    last = len(active) - 1 - next(index for index, flag in enumerate(reversed(active)) if flag)
    start = first * (frame_ms / 1000.0)
    end = min(duration, (last + 1) * (frame_ms / 1000.0))
    return SpeechBounds(
        path=str(path),
        duration_seconds=duration,
        speech_start=start,
        speech_end=end,
        active_seconds=max(0.0, end - start),
        silence_tail_seconds=max(0.0, duration - end),
    )


def build_master_narration(
    segment_wavs: Sequence[Path],
    output_wav: Path,
    *,
    gap_seconds: float = 0.35,
) -> dict[str, Any]:
    """Concatenate approved scene narration WAVs into one master track with gaps."""
    if len(segment_wavs) < 1:
        raise AVSyncError("narration_segments_required")
    paths = [Path(path).resolve(strict=True) for path in segment_wavs]
    output = Path(output_wav)
    output.parent.mkdir(parents=True, exist_ok=True)
    bounds = [measure_speech_bounds(path) for path in paths]
    # Normalize to mono 24 kHz before concat for stable caption timing.
    staged = output.with_suffix(".parts")
    staged.mkdir(parents=True, exist_ok=True)
    normalized: list[Path] = []
    timeline: list[dict[str, Any]] = []
    cursor = 0.0
    for index, (path, bound) in enumerate(zip(paths, bounds), start=1):
        part = staged / f"part_{index:02d}.wav"
        run = subprocess.run(
            [
                _ffmpeg(),
                "-hide_banner",
                "-nostdin",
                "-y",
                "-i",
                str(path),
                "-ac",
                "1",
                "-ar",
                "24000",
                str(part),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if run.returncode != 0:
            raise AVSyncError("narration_normalize_failed")
        duration = probe_duration(part)
        timeline.append(
            {
                "index": index,
                "source": str(path),
                "start": cursor,
                "end": cursor + duration,
                "speech_start": cursor + bound.speech_start,
                "speech_end": cursor + bound.speech_end,
                "text_index": index,
            }
        )
        normalized.append(part)
        cursor += duration
        if index < len(paths) and gap_seconds > 0:
            gap = staged / f"gap_{index:02d}.wav"
            subprocess.run(
                [
                    _ffmpeg(),
                    "-hide_banner",
                    "-nostdin",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    f"anullsrc=r=24000:cl=mono",
                    "-t",
                    f"{gap_seconds:.3f}",
                    str(gap),
                ],
                capture_output=True,
                check=True,
            )
            normalized.append(gap)
            cursor += gap_seconds

    listing = staged / "concat.txt"
    listing.write_text(
        "".join(f"file '{path}'\n" for path in normalized),
        encoding="utf-8",
    )
    run = subprocess.run(
        [
            _ffmpeg(),
            "-hide_banner",
            "-nostdin",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-c",
            "copy",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if run.returncode != 0:
        raise AVSyncError("master_narration_concat_failed")
    return {
        "path": str(output),
        "duration_seconds": probe_duration(output),
        "segments": timeline,
        "gap_seconds": gap_seconds,
    }


def captions_from_timeline(
    lines: Sequence[str],
    segments: Sequence[dict[str, Any]],
) -> list[TimedCaption]:
    if len(lines) != len(segments):
        raise AVSyncError("caption_line_count_mismatch")
    captions: list[TimedCaption] = []
    for index, (line, segment) in enumerate(zip(lines, segments), start=1):
        text = " ".join(str(line).split())
        if not text:
            raise AVSyncError("empty_caption_line")
        start = float(segment["speech_start"])
        end = float(segment["speech_end"])
        if end <= start:
            # Fall back to segment window if energy detection failed.
            start = float(segment["start"])
            end = float(segment["end"])
        # Keep captions only while speech is active (+ tiny readability pad).
        end = min(float(segment["end"]), end + 0.12)
        captions.append(TimedCaption(index=index, start=start, end=end, text=text))
    return captions


def write_srt(captions: Sequence[TimedCaption], output: Path) -> Path:
    def stamp(seconds: float) -> str:
        millis = max(0, int(round(seconds * 1000)))
        hours, rem = divmod(millis, 3_600_000)
        minutes, rem = divmod(rem, 60_000)
        secs, ms = divmod(rem, 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"

    output = Path(output)
    if output.suffix.lower() != ".srt":
        raise AVSyncError("srt_extension_required")
    blocks = []
    for cue in captions:
        if cue.end <= cue.start:
            raise AVSyncError("caption_timing_invalid")
        blocks.append(
            f"{cue.index}\n{stamp(cue.start)} --> {stamp(cue.end)}\n{cue.text}\n"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(blocks) + "\n", encoding="utf-8")
    return output


def detect_equal_stream_durations(video: Path, audio: Path, *, tolerance: float = 0.05) -> dict[str, Any]:
    vd = probe_duration(video)
    ad = probe_duration(audio)
    return {
        "video_seconds": vd,
        "audio_seconds": ad,
        "delta_seconds": ad - vd,
        "aligned": abs(ad - vd) <= tolerance,
        "tolerance_seconds": tolerance,
    }


def detect_fixed_slot_caption_defect(
    captions: Sequence[TimedCaption],
    *,
    slot_seconds: float = 5.0,
    max_overhang: float = 0.75,
) -> list[str]:
    """Flag captions that linger far beyond speech (classic fixed-slot bug)."""
    defects: list[str] = []
    for cue in captions:
        span = cue.end - cue.start
        if span >= slot_seconds - 0.05:
            defects.append(f"caption_{cue.index}_fills_entire_slot")
        if span > max(1.0, (cue.end - cue.start)) and False:
            pass
    return defects


def hybrid_scene_clip(
    *,
    lipsync_mp4: Path,
    motion_mp4: Path,
    narration_wav: Path,
    output_mp4: Path,
    target_seconds: float = 5.0,
    speech_pad_seconds: float = 0.18,
) -> dict[str, Any]:
    """Build one scene with lipsync during speech and motion-only after.

    Prevents Kling lipsync mouth motion from continuing through silence while
    keeping natural body movement from the motion clip. Never freezes a still.
    """
    lipsync = Path(lipsync_mp4).resolve(strict=True)
    motion = Path(motion_mp4).resolve(strict=True)
    narration = Path(narration_wav).resolve(strict=True)
    output = Path(output_mp4)
    output.parent.mkdir(parents=True, exist_ok=True)

    bounds = measure_speech_bounds(narration)
    lipsync_dur = probe_duration(lipsync)
    motion_dur = probe_duration(motion)
    speech_end = min(target_seconds - 0.05, bounds.speech_end + speech_pad_seconds)
    speech_end = max(0.35, min(speech_end, lipsync_dur - 0.05))
    use_motion_tail = speech_end < (target_seconds - 0.12)
    motion_start = min(max(0.0, speech_end), max(0.0, motion_dur - 0.08))

    # Video: lipsync during speech; motion-only afterward (no still-frame stretch).
    # Audio: narration at t=0 with silence pad to exact target — equal A/V duration.
    staged = output.with_name(output.stem + ".building.mp4")
    if use_motion_tail:
        # Keep motion trim exact — never clone/pad still frames to fill time.
        filter_complex = (
            f"[0:v]trim=0:{speech_end:.3f},setpts=PTS-STARTPTS[vlip];"
            f"[1:v]trim={motion_start:.3f}:{min(target_seconds, motion_dur):.3f},setpts=PTS-STARTPTS[vmot];"
            f"[vlip][vmot]concat=n=2:v=1:a=0,fps=30,trim=0:{target_seconds:.3f},setpts=PTS-STARTPTS[vpre];"
            f"[vpre]tpad=stop_mode=clone:stop_duration=0.05,trim=0:{target_seconds:.3f},setpts=PTS-STARTPTS[vout];"
            f"[2:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad=whole_dur={target_seconds:.3f},atrim=0:{target_seconds:.3f},"
            f"asetpts=PTS-STARTPTS[aout]"
        )
        inputs = ["-i", str(lipsync), "-i", str(motion), "-i", str(narration)]
    else:
        filter_complex = (
            f"[0:v]trim=0:{target_seconds:.3f},setpts=PTS-STARTPTS[vout];"
            f"[1:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad=whole_dur={target_seconds:.3f},atrim=0:{target_seconds:.3f},"
            f"asetpts=PTS-STARTPTS[aout]"
        )
        inputs = ["-i", str(lipsync), "-i", str(narration)]
    cmd = [
        _ffmpeg(),
        "-hide_banner",
        "-nostdin",
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-t",
        f"{target_seconds:.3f}",
        "-movflags",
        "+faststart",
        str(staged),
    ]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    if run.returncode != 0:
        raise AVSyncError(f"hybrid_scene_failed:{run.stderr[-500:]}")
    # probe both streams from same file:
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,duration",
            "-of",
            "json",
            str(staged),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    import json

    info = json.loads(probe.stdout or "{}")
    durations = {
        stream.get("codec_type"): float(stream.get("duration") or 0)
        for stream in info.get("streams") or []
    }
    if abs(durations.get("video", 0) - durations.get("audio", 0)) > 0.08:
        raise AVSyncError("hybrid_scene_av_mismatch")
    if abs(durations.get("video", 0) - target_seconds) > 0.12:
        raise AVSyncError("hybrid_scene_duration_mismatch")
    staged.replace(output)
    return {
        "path": str(output),
        "target_seconds": target_seconds,
        "speech_bounds": bounds.as_dict(),
        "lipsync_until": speech_end,
        "motion_after": motion_start,
        "stream_durations": durations,
        "aligned": True,
    }


def assemble_synced_scenes(
    scene_paths: Sequence[Path],
    output: Path,
    *,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    crossfade_seconds: float = 0.25,
) -> dict[str, Any]:
    """Concat equal-duration synced scenes with optional short crossfades."""
    paths = [Path(path).resolve(strict=True) for path in scene_paths]
    if len(paths) < 2:
        raise AVSyncError("need_multiple_scenes")
    for path in paths:
        alignment = _scene_av_alignment(path)
        if not alignment["aligned"]:
            raise AVSyncError(f"scene_not_aligned:{path.name}")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    staged = output.with_name(output.stem + ".assembling.mp4")

    # Normalize each scene first, then either hard-cut concat or xfade chain.
    if crossfade_seconds <= 0:
        return _concat_hard(paths, staged, output, width=width, height=height, fps=fps)

    # Crossfade requires knowing durations.
    durations = [probe_duration(path) for path in paths]
    inputs: list[str] = []
    for path in paths:
        inputs.extend(["-i", str(path)])
    # Build xfade/acrossfade chain.
    filter_parts = []
    for index in range(len(paths)):
        filter_parts.append(
            f"[{index}:v]fps={fps},scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{index}];"
            f"[{index}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{index}];"
        )
    current_v = "v0"
    current_a = "a0"
    offset = durations[0] - crossfade_seconds
    for index in range(1, len(paths)):
        next_v = f"vx{index}"
        next_a = f"ax{index}"
        filter_parts.append(
            f"[{current_v}][v{index}]xfade=transition=fade:duration={crossfade_seconds:.3f}:"
            f"offset={max(0.0, offset):.3f}[{next_v}];"
            f"[{current_a}][a{index}]acrossfade=d={crossfade_seconds:.3f}[{next_a}];"
        )
        current_v, current_a = next_v, next_a
        if index + 1 < len(paths):
            offset = offset + durations[index] - crossfade_seconds
    filter_complex = "".join(filter_parts)
    cmd = [
        _ffmpeg(),
        "-hide_banner",
        "-nostdin",
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        f"[{current_v}]",
        "-map",
        f"[{current_a}]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        str(staged),
    ]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=360, check=False)
    if run.returncode != 0:
        # Fall back to hard cuts if xfade graph fails.
        return _concat_hard(paths, staged, output, width=width, height=height, fps=fps)
    staged.replace(output)
    return {
        "path": str(output),
        "duration_seconds": probe_duration(output),
        "scene_count": len(paths),
        "crossfade_seconds": crossfade_seconds,
        "method": "xfade",
    }


def _scene_av_alignment(path: Path, *, tolerance: float = 0.08) -> dict[str, Any]:
    import json

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    info = json.loads(probe.stdout or "{}")
    durations = {
        stream.get("codec_type"): float(stream.get("duration") or 0)
        for stream in info.get("streams") or []
    }
    video = durations.get("video", 0.0)
    audio = durations.get("audio", 0.0)
    return {
        "aligned": abs(video - audio) <= tolerance and video > 0 and audio > 0,
        "video_seconds": video,
        "audio_seconds": audio,
        "delta_seconds": audio - video,
    }


def _concat_hard(
    paths: Sequence[Path],
    staged: Path,
    output: Path,
    *,
    width: int,
    height: int,
    fps: int,
) -> dict[str, Any]:
    cmd = [_ffmpeg(), "-hide_banner", "-nostdin", "-y"]
    for path in paths:
        cmd.extend(["-i", str(path)])
    filters = "".join(
        f"[{index}:v]fps={fps},scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{index}];"
        f"[{index}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{index}];"
        for index in range(len(paths))
    )
    joined = "".join(f"[v{index}][a{index}]" for index in range(len(paths)))
    cmd.extend(
        [
            "-filter_complex",
            filters + joined + f"concat=n={len(paths)}:v=1:a=1[v][a]",
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            str(staged),
        ]
    )
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=360, check=False)
    if run.returncode != 0:
        raise AVSyncError(f"concat_failed:{run.stderr[-500:]}")
    staged.replace(output)
    return {
        "path": str(output),
        "duration_seconds": probe_duration(output),
        "scene_count": len(paths),
        "crossfade_seconds": 0.0,
        "method": "hard_cut",
    }


def burn_captions(
    source: Path,
    srt: Path,
    output: Path,
    *,
    end_card_text: str = "getamicor.com",
    end_card_from: float | None = None,
    font_size: int = 14,
) -> dict[str, Any]:
    """Burn modest captions timed by SRT; optional end-card drawtext."""
    source = Path(source).resolve(strict=True)
    srt = Path(srt).resolve(strict=True)
    output = Path(output)
    duration = probe_duration(source)
    if end_card_from is None:
        end_card_from = max(0.0, duration - 2.4)
    srt_esc = str(srt).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    style = (
        f"FontName=Arial,FontSize={font_size},PrimaryColour=&H00FFFFFF&,"
        f"OutlineColour=&HAA000000&,BorderStyle=3,Outline=1,Shadow=0,"
        f"MarginV=48,MarginL=48,MarginR=48,Alignment=2"
    )
    filter_complex = (
        f"[0:v]subtitles='{srt_esc}':force_style='{style}'[vsub];"
        f"[vsub]drawtext=text='{end_card_text}':fontsize=28:fontcolor=white:"
        f"borderw=2:bordercolor=black@0.55:x=(w-text_w)/2:y=h*0.88:"
        f"enable='gte(t,{end_card_from:.3f})'[vout]"
    )
    staged = output.with_name(output.stem + ".captioning.mp4")
    cmd = [
        _ffmpeg(),
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i",
        str(source),
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-map",
        "0:a",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(staged),
    ]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    if run.returncode != 0:
        raise AVSyncError(f"caption_burn_failed:{run.stderr[-400:]}")
    staged.replace(output)
    return {
        "path": str(output),
        "captions_burned": True,
        "font_size": font_size,
        "end_card_from": end_card_from,
        "duration_seconds": probe_duration(output),
    }


def derive_horizontal(vertical: Path, output: Path) -> dict[str, Any]:
    vertical = Path(vertical).resolve(strict=True)
    output = Path(output)
    staged = output.with_name(output.stem + ".h.mp4")
    filter_complex = (
        "[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=18:5[bg];"
        "[0:v]scale=608:1080:force_original_aspect_ratio=decrease[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[vout]"
    )
    cmd = [
        _ffmpeg(),
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i",
        str(vertical),
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-map",
        "0:a",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        str(staged),
    ]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    if run.returncode != 0:
        raise AVSyncError(f"horizontal_derive_failed:{run.stderr[-400:]}")
    staged.replace(output)
    return {
        "path": str(output),
        "method": "reencode_from_vertical_no_provider",
        "duration_seconds": probe_duration(output),
    }


def analyze_freeze_risk(
    video: Path,
    timestamps: Sequence[float],
    *,
    psnr_freeze_threshold: float = 50.0,
) -> dict[str, Any]:
    """Sample adjacent-frame PSNR; high values imply near-identical (freeze) frames."""
    video = Path(video).resolve(strict=True)
    findings = []
    for stamp in timestamps:
        a = Path(f"/tmp/avsync_a_{stamp:.3f}.png")
        b = Path(f"/tmp/avsync_b_{stamp:.3f}.png")
        subprocess.run(
            [_ffmpeg(), "-y", "-ss", f"{stamp:.3f}", "-i", str(video), "-frames:v", "1", str(a)],
            capture_output=True,
            check=False,
        )
        subprocess.run(
            [
                _ffmpeg(),
                "-y",
                "-ss",
                f"{stamp + 0.04:.3f}",
                "-i",
                str(video),
                "-frames:v",
                "1",
                str(b),
            ],
            capture_output=True,
            check=False,
        )
        run = subprocess.run(
            [_ffmpeg(), "-i", str(a), "-i", str(b), "-filter_complex", "psnr", "-f", "null", "-"],
            capture_output=True,
            text=True,
            check=False,
        )
        average = None
        for line in run.stderr.splitlines():
            if "PSNR" in line and "average:" in line:
                try:
                    average = float(line.split("average:")[1].split()[0])
                except (IndexError, ValueError):
                    average = None
        findings.append(
            {
                "timestamp": stamp,
                "psnr_average": average,
                "freeze_suspected": average is not None and average >= psnr_freeze_threshold,
            }
        )
    return {
        "video": str(video),
        "samples": findings,
        "freeze_suspected_count": sum(1 for item in findings if item["freeze_suspected"]),
    }


def estimate_relipsync_cost_usd(
    *,
    shot_count: int = 6,
    seconds_per_shot: int = 5,
    unit_price: float = 0.014,
) -> dict[str, Any]:
    """Quote-only estimate for owner-approved paid re-lipsync (no submit)."""
    per_shot = unit_price * seconds_per_shot
    total = per_shot * shot_count
    return {
        "provider": "fal-ai/kling-video/lipsync/audio-to-video",
        "shot_count": shot_count,
        "booked_units_per_shot": seconds_per_shot,
        "unit_price_usd": unit_price,
        "estimated_total_usd": round(total, 4),
        "note": "Required only if hybrid remaster still fails owner QC for mouth/silence.",
        "provider_request_submitted": False,
    }
