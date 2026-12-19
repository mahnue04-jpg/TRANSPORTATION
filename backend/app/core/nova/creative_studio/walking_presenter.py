"""Local presenter preview assemble (Issue #351 / #700).

Produces a real H.264/AAC MP4 with:
- a stable Genova still plate (no whole-image walk translation or edge stretch), or
  an explicitly labeled illustrated stick-figure preview when no plate exists
- natural female narration when a free neural TTS endpoint is reachable
- word-aligned burned-in captions with canonical AMICOR spelling in captions

Does NOT synthesize genuine photoreal full-body walking, facial performance, or
lip re-synthesis. Artificial mouth overlays and plate-walk illusions are removed.
Metadata must not certify preview output as true AI motion.

Does not call fal, Kling, D-ID, Runway, or OpenAI. Does not purchase credits.
Paid provider activation remains owner-gated elsewhere in Creative Studio.
"""

from __future__ import annotations

import asyncio
import math
import struct
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.media_runtime import MIB, SERVER_RESERVE, memory_budget, run_encoder
from app.core.nova.creative_studio.presenter_media import srt_text

# Light local encodes only — keep headroom low enough for Render starter RAM.
# Live 512 MiB hosts often sit near ~64 MiB free; require less than that to start.
_WALK_ENCODER_HEADROOM = 48 * MIB
# Mid-encode kill floor for walking only (shared SERVER_RESERVE=96 is too strict on 512 MiB).
_WALK_ENCODE_RESERVE = 32 * MIB
_WALK_CHUNK_SECONDS = 4.0

# Spoken form for TTS; captions keep the brand spelling AMICOR.
AMICOR_SPOKEN = "AH-mih-kor"
DEFAULT_SCRIPT = (
    "Meet AMICOR Nova — your AI workspace for everyday business work."
)
DEFAULT_VOICE = "en-US-JennyNeural"
TARGET_SECONDS = 5.5
FPS = 24
WIDTH = 720
HEIGHT = 1280

# Back-compat aliases used by early call sites / tests.
_AMICOR_SPOKEN = AMICOR_SPOKEN
_DEFAULT_SCRIPT = DEFAULT_SCRIPT
_DEFAULT_VOICE = DEFAULT_VOICE
_TARGET_SECONDS = TARGET_SECONDS
_FPS = FPS
_WIDTH = WIDTH
_HEIGHT = HEIGHT


class WalkingPresenterError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def canonical_spoken_script(script: str) -> str:
    """Replace AMICOR / getamicor.com with owner-approved pronunciation for TTS only."""
    import re

    text = " ".join(str(script or "").split())
    if not text:
        raise WalkingPresenterError("SCRIPT_REQUIRED", "Walking presenter needs a short script.")
    # Speak the public domain clearly before brand-token substitution.
    text = re.sub(
        r"\bgetamicor\.com\b",
        "get AH-mih-kor dot com",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\bgetamicor\b",
        "get AH-mih-kor",
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\bAMICOR\b", _AMICOR_SPOKEN, text, flags=re.IGNORECASE)


def caption_script(script: str) -> str:
    """Captions always show the brand spelling, never the phonetic form."""
    import re

    text = " ".join(str(script or _DEFAULT_SCRIPT).split())
    text = re.sub(r"\bget AH-mih-kor dot com\b", "getamicor.com", text, flags=re.IGNORECASE)
    text = re.sub(r"\bget AH-mih-kor\b", "getamicor", text, flags=re.IGNORECASE)
    return re.sub(re.escape(_AMICOR_SPOKEN), "AMICOR", text, flags=re.IGNORECASE)


def _ffmpeg() -> str:
    """Prefer imageio-ffmpeg when bundled; otherwise use system ffmpeg/ffprobe PATH."""
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe:
            return str(exe)
    except Exception:
        pass
    import shutil

    system = shutil.which("ffmpeg")
    if system:
        return system
    raise WalkingPresenterError(
        "FFMPEG_UNAVAILABLE",
        "Local media engine is unavailable: neither imageio-ffmpeg nor system ffmpeg is installed.",
    )


def _run(cmd: list[str], *, timeout: int = 180) -> None:
    """Run ffmpeg behind the shared memory gate (walking commercials stay local)."""
    run = run_encoder(
        cmd,
        timeout=timeout,
        required_headroom=_WALK_ENCODER_HEADROOM,
        kill_reserve=_WALK_ENCODE_RESERVE,
    )
    if run.returncode != 0:
        detail = (run.stderr or run.stdout or "").strip()
        if not detail:
            detail = "ffmpeg failed"
        if (
            "insufficient server memory headroom" in detail.lower()
            or "protect the server from its memory limit" in detail.lower()
        ):
            detail = (
                f"{detail} Walking encode is memory-gated for the 512 MiB host. "
                "Retry when the service is quiet, or raise the Render instance RAM."
            )
        raise WalkingPresenterError("FFMPEG_FAILED", detail[:500])


def _memory_profile(*, width: int, height: int, fps: int, target_seconds: float) -> tuple[int, int, int]:
    """Shrink resolution/fps on small Render cgroups so libx264 can finish."""
    budget = memory_budget()
    if not budget:
        return width, height, fps
    _used, limit = budget
    free = limit - _used
    # Typical Render starter is 512 MiB. Prefer a light phone-vertical profile.
    if limit <= 640 * MIB or free < 180 * MIB:
        if target_seconds >= 20:
            return 270, 480, 6
        return 360, 640, 8
    if free < 140 * MIB:
        return 540, 960, 10
    return width, height, fps


def _encode_frames_pipe(
    *,
    ffmpeg: str,
    frames,
    fps: int,
    duration: float,
    output_mp4: Path,
    kill_reserve: int = _WALK_ENCODE_RESERVE,
) -> None:
    """Stream JPEG frames into ffmpeg (image2pipe) to avoid holding a full frame directory."""
    import gc
    import io
    import subprocess

    budget = memory_budget()
    if budget and budget[1] - budget[0] < _WALK_ENCODER_HEADROOM:
        free_mib = max(0, (budget[1] - budget[0]) // MIB)
        raise WalkingPresenterError(
            "FFMPEG_FAILED",
            (
                "Nova paused video rendering: insufficient server memory headroom. No encoder was started. "
                f"Free memory about {free_mib} MiB; walking encode needs ~{_WALK_ENCODER_HEADROOM // MIB} MiB free."
            ),
        )

    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "image2pipe",
        "-framerate",
        str(fps),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-threads",
        "1",
        "-pix_fmt",
        "yuv420p",
        "-g",
        "12",
        "-bf",
        "0",
        "-t",
        f"{duration:.3f}",
        "-an",
        str(output_mp4),
    ]
    child = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert child.stdin is not None
    stopped_for_memory = False
    stderr = b""
    stdout = b""
    try:
        for frame in frames:
            buf = io.BytesIO()
            frame.save(buf, format="JPEG", quality=70, optimize=True)
            child.stdin.write(buf.getvalue())
            # Drop the PIL image ASAP.
            frame.close()
            budget = memory_budget()
            if budget and budget[1] - budget[0] < kill_reserve:
                stopped_for_memory = True
                break
        try:
            child.stdin.close()
        except Exception:
            pass
        # Do not call communicate() after closing stdin — it tries to flush a closed pipe.
        stdout = child.stdout.read() if child.stdout else b""
        stderr = child.stderr.read() if child.stderr else b""
        child.wait(timeout=180)
    except Exception:
        child.kill()
        try:
            child.wait(timeout=10)
        except Exception:
            pass
        raise
    finally:
        gc.collect()
    if stopped_for_memory:
        child.kill()
        try:
            child.wait(timeout=10)
        except Exception:
            pass
        raise WalkingPresenterError(
            "FFMPEG_FAILED",
            "Nova stopped video rendering to protect the server from its memory limit. The render did not complete.",
        )
    if child.returncode != 0:
        detail = (stderr or stdout or b"").decode("utf-8", errors="replace").strip().splitlines()
        raise WalkingPresenterError("FFMPEG_FAILED", (detail[-1] if detail else "ffmpeg failed")[:500])


def _encode_walking_silent_chunked(
    *,
    ffmpeg: str,
    temp: Path,
    frame_builder,
    frame_count: int,
    fps: int,
    duration: float,
    output_mp4: Path,
) -> None:
    """Encode short silent chunks then concat — keeps peak RAM low on 512 MiB hosts."""
    import gc

    chunk_frames = max(8, int(_WALK_CHUNK_SECONDS * fps))
    parts: list[Path] = []
    index = 0
    part_no = 0
    while index < frame_count:
        end = min(frame_count, index + chunk_frames)
        part_path = temp / f"walk-part-{part_no:03d}.mp4"
        part_duration = (end - index) / float(fps)

        def _chunk_frames(start=index, stop=end):
            for frame_i in range(start, stop):
                yield frame_builder(frame_i)

        _encode_frames_pipe(
            ffmpeg=ffmpeg,
            frames=_chunk_frames(),
            fps=fps,
            duration=part_duration,
            output_mp4=part_path,
            kill_reserve=_WALK_ENCODE_RESERVE,
        )
        parts.append(part_path)
        index = end
        part_no += 1
        gc.collect()

    if len(parts) == 1:
        output_mp4.write_bytes(parts[0].read_bytes())
        return

    manifest = temp / "walk-parts.txt"
    manifest.write_text(
        "".join(f"file '{part.resolve().as_posix()}'\n" for part in parts),
        encoding="utf-8",
    )
    # concat demuxer + stream copy is cheap compared with a single long encode.
    _run(
        [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(manifest),
            "-c",
            "copy",
            "-t",
            f"{duration:.3f}",
            "-an",
            str(output_mp4),
        ]
    )


def _wrap_caption(text: str, *, width: int = 28) -> list[str]:
    words = str(text or "").split()
    if not words:
        return []
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        trial = (" ".join(current + [word])).strip()
        if current and len(trial) > width:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))
    return lines[:3]


def probe_duration_seconds(path: Path) -> float:
    run = subprocess.run(
        [_ffmpeg(), "-hide_banner", "-i", str(path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    text = (run.stderr or "") + (run.stdout or "")
    marker = "Duration:"
    if marker not in text:
        return 0.0
    stamp = text.split(marker, 1)[1].split(",", 1)[0].strip()
    hours, minutes, seconds = stamp.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _has_audio_stream(path: Path) -> bool:
    run = subprocess.run(
        [_ffmpeg(), "-hide_banner", "-i", str(path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    text = (run.stderr or "") + (run.stdout or "")
    return "Audio:" in text


def _ffprobe_json(path: Path) -> dict[str, Any]:
    """Read stream metadata. Use ffprobe when installed, otherwise bundled ffmpeg."""
    import json
    import re
    import shutil

    probe = shutil.which("ffprobe")
    if probe:
        try:
            run = subprocess.run(
                [
                    probe,
                    "-v",
                    "quiet",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(path),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if run.returncode == 0:
                return json.loads(run.stdout or "{}")
        except (OSError, json.JSONDecodeError, subprocess.TimeoutExpired):
            pass
    run = subprocess.run(
        [_ffmpeg(), "-hide_banner", "-i", str(path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    text = (run.stderr or "") + (run.stdout or "")
    streams: list[dict[str, Any]] = []
    video = re.search(
        r"Stream #\d+:\d+(?:\[[^\]]*\])?(?:\([^)]*\))?: Video: (\w+).*?,\s*(\d+)x(\d+)",
        text,
    )
    if video:
        streams.append(
            {
                "codec_type": "video",
                "codec_name": video.group(1),
                "width": int(video.group(2)),
                "height": int(video.group(3)),
            }
        )
    audio = re.search(
        r"Stream #\d+:\d+(?:\[[^\]]*\])?(?:\([^)]*\))?: Audio: (\w+)",
        text,
    )
    if audio:
        streams.append({"codec_type": "audio", "codec_name": audio.group(1)})
    return {
        "streams": streams,
        "format": {"duration": str(probe_duration_seconds(path))},
    }


def validate_presenter_mp4(
    path: Path,
    *,
    min_seconds: float = 4.5,
    max_seconds: float = 6.5,
) -> dict[str, Any]:
    """Automated acceptance probe for walking presenter / commercial MP4s."""
    info = _ffprobe_json(path)
    streams = list(info.get("streams") or [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float((info.get("format") or {}).get("duration") or probe_duration_seconds(path) or 0.0)
    checks = {
        "file_exists": path.is_file() and path.stat().st_size > 1000,
        "duration_in_range": min_seconds <= duration <= max_seconds,
        "video_h264": bool(video and str(video.get("codec_name") or "").lower() in {"h264", "avc1"}),
        "audio_aac": bool(audio and str(audio.get("codec_name") or "").lower() in {"aac", "mp4a"}),
        "has_video": video is not None,
        "has_audio": audio is not None,
    }
    return {
        "ok": all(checks.values()),
        "checks": checks,
        "duration_seconds": round(duration, 3),
        "width": int(video.get("width") or 0) if video else 0,
        "height": int(video.get("height") or 0) if video else 0,
        "video_codec": (video or {}).get("codec_name"),
        "audio_codec": (audio or {}).get("codec_name"),
        "size_bytes": path.stat().st_size if path.is_file() else 0,
    }


def script_from_scenes(scenes: list[dict[str, Any]]) -> str:
    parts = [
        str(scene.get("voiceover_text") or scene.get("subtitle_text") or "").strip()
        for scene in scenes
        if str(scene.get("voiceover_text") or scene.get("subtitle_text") or "").strip()
    ]
    text = " ".join(parts)
    if not text:
        raise WalkingPresenterError("STORYBOARD_REQUIRED", "Generate the storyboard before the 30s walking commercial.")
    return " ".join(text.split())


def choose_walking_commercial_script(
    *,
    script: str | None = None,
    scenes: list[dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """Prefer an explicit presenter script over storyboard voiceover concatenation."""
    explicit = " ".join(str(script or "").split())
    if explicit:
        return explicit, "presenter_script"
    return script_from_scenes(scenes or []), "storyboard"


LEGACY_STORYBOARD_MARKERS = (
    "ai operations workspace",
    "busywork piles up",
    "steals focus from real work",
    "autonomous operations agent",
    "nova operations agent",
)


def normalize_script_for_compare(text: str | None) -> str:
    import re

    value = " ".join(str(text or "").split()).casefold()
    value = re.sub(r"\bah-mih-kor\b", "amicor", value)
    value = re.sub(r"[^\w\s]", " ", value)
    return " ".join(value.split())


def spoken_matches_selected_script(
    spoken: str | None,
    selected: str | None,
    *,
    allow_duration_pad: bool = True,
) -> bool:
    selected_n = normalize_script_for_compare(selected)
    spoken_n = normalize_script_for_compare(spoken)
    if not selected_n or not spoken_n:
        return False
    aligned = (
        spoken_n == selected_n
        or spoken_n.startswith(selected_n)
        or selected_n in spoken_n
        or (allow_duration_pad and selected_n.split()[:12] == spoken_n.split()[:12])
    )
    if not aligned:
        return False
    for marker in LEGACY_STORYBOARD_MARKERS:
        if marker in spoken_n and marker not in selected_n:
            return False
    return True


def reject_legacy_override(spoken: str | None, selected: str | None) -> str | None:
    if not selected:
        return None
    if spoken_matches_selected_script(spoken, selected):
        return None
    spoken_n = normalize_script_for_compare(spoken)
    for marker in LEGACY_STORYBOARD_MARKERS:
        if marker in spoken_n and marker not in normalize_script_for_compare(selected):
            return "LEGACY_STORYBOARD_OVERRIDE"
    return "NARRATION_MISMATCH"


def _viseme_openness(token: str) -> float:
    """Map a spoken token to a rough mouth openness (0 closed → 1 open)."""
    raw = re_sub_punct(token).casefold()
    if not raw:
        return 0.05
    if raw[0] in {"p", "b", "m"}:
        return 0.08
    if raw[0] in {"f", "v"}:
        return 0.22
    if any(ch in raw for ch in "aeiou"):
        if any(ch in raw for ch in "oâu"):
            return 0.78
        return 0.92
    if raw[0] in {"w", "q"}:
        return 0.45
    return 0.35


def phoneme_mouth_envelope(cues: list[dict[str, Any]], *, fps: int, frame_count: int, rms: list[float]) -> list[float]:
    """Blend word/viseme targets with RMS energy so lips track speech, not a slideshow."""
    out: list[float] = []
    for index in range(frame_count):
        t = index / max(1, fps)
        active = next((c for c in cues if c["start"] <= t <= c["end"]), None)
        viseme = 0.05
        if active:
            words = list(active.get("words") or active.get("text", "").split())
            if words:
                span = max(0.05, float(active["end"]) - float(active["start"]))
                local = (t - float(active["start"])) / span
                word_index = min(len(words) - 1, int(local * len(words)))
                viseme = _viseme_openness(words[word_index])
        energy = rms[index] if index < len(rms) else 0.0
        # Keep lips mostly closed when audio is quiet; open with speech.
        blended = max(0.04, min(1.0, 0.35 * viseme + 0.75 * energy * max(viseme, 0.25)))
        if energy < 0.08:
            blended = min(blended, 0.12)
        out.append(blended)
    return out


def word_aligned_cues(script: str, duration: float) -> list[dict[str, Any]]:
    """Exact script words timed across the measured narration duration."""
    tokens = [t for t in caption_script(script).split() if t]
    if not tokens:
        raise WalkingPresenterError("SCRIPT_REQUIRED", "Caption script is empty.")
    duration = max(0.8, float(duration or 0.8))
    weights = [max(1, len(re_sub_punct(t))) for t in tokens]
    total = float(sum(weights))
    cues: list[dict[str, Any]] = []
    cursor = 0.0
    first = 0
    for i, token in enumerate(tokens):
        end_of_group = (
            i - first >= 5
            or token.endswith((".", "!", "?", ";", ":", "—", "–", ","))
            or i == len(tokens) - 1
        )
        if not end_of_group:
            continue
        group = tokens[first : i + 1]
        group_weight = float(sum(weights[first : i + 1]))
        slot = duration * (group_weight / total)
        start = cursor
        end = duration if i == len(tokens) - 1 else min(duration, cursor + slot)
        cues.append(
            {
                "start": round(start, 3),
                "end": round(max(start + 0.05, end), 3),
                "text": " ".join(group),
                "words": group,
            }
        )
        cursor = end
        first = i + 1
    return cues


def re_sub_punct(token: str) -> str:
    import re

    return re.sub(r"[^\w]", "", token)


def synthesize_female_narration(
    script: str,
    dest: Path,
    *,
    voice: str = DEFAULT_VOICE,
    rate: str = "+0%",
) -> dict[str, Any]:
    """Natural female neural TTS via free edge-tts (no API key, no credit purchase).

    Network required. Failure is explicit — silence is never labeled as narration.
    """
    spoken = canonical_spoken_script(script)
    dest.parent.mkdir(parents=True, exist_ok=True)

    async def _synthesize() -> None:
        try:
            import edge_tts
        except ImportError as exc:
            raise WalkingPresenterError(
                "NEURAL_VOICE_UNAVAILABLE",
                "edge-tts is not installed. Natural female narration cannot run in this environment.",
            ) from exc
        communicate = edge_tts.Communicate(spoken, voice, rate=rate)
        await communicate.save(str(dest))

    try:
        asyncio.run(_synthesize())
    except WalkingPresenterError:
        raise
    except Exception as exc:
        raise WalkingPresenterError(
            "NEURAL_VOICE_FAILED",
            f"Natural female narration failed without purchasing credits: {exc}"[:400],
        ) from exc

    if not dest.is_file() or dest.stat().st_size < 200:
        raise WalkingPresenterError("NEURAL_VOICE_FAILED", "Narration file was empty after synthesis.")

    # Normalize to WAV for amplitude lip-sync analysis.
    wav = dest.with_suffix(".wav") if dest.suffix.lower() != ".wav" else dest
    if dest.suffix.lower() != ".wav":
        _run(
            [
                _ffmpeg(),
                "-y",
                "-i",
                str(dest),
                "-ac",
                "1",
                "-ar",
                "24000",
                str(wav),
            ]
        )
    duration = probe_duration_seconds(wav if wav.is_file() else dest)
    return {
        "engine": "edge-tts",
        "voice": voice,
        "spoken_script": spoken,
        "caption_script": caption_script(script),
        "duration_seconds": round(duration, 3),
        "wav_path": str(wav),
        "source_path": str(dest),
        "paid_provider_charges": False,
        "license_status": "AMBER",
        "commercial_use": (
            "Narration used free Microsoft Edge neural TTS for proof generation. "
            "No credits were purchased. Commercial redistribution clearance stays AMBER "
            "until the owner approves the voice source for public ads."
        ),
        "natural_female_voice": True,
        "lip_sync": False,
        "lip_sync_method": "none_preview_only",
        "rate": rate,
    }


def _rms_envelope(wav_path: Path, *, fps: int, frame_count: int) -> list[float]:
    with wave.open(str(wav_path), "rb") as handle:
        channels = handle.getnchannels()
        sample_width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
    if sample_width != 2:
        # Convert non-16-bit WAV through ffmpeg.
        converted = wav_path.with_name(wav_path.stem + "-pcm16.wav")
        _run([_ffmpeg(), "-y", "-i", str(wav_path), "-ac", "1", "-ar", "24000", "-sample_fmt", "s16", str(converted)])
        return _rms_envelope(converted, fps=fps, frame_count=frame_count)

    count = len(frames) // (sample_width * channels)
    samples = struct.unpack("<" + "h" * (count * channels), frames[: count * channels * sample_width])
    if channels > 1:
        mono = [(samples[i] + samples[i + 1]) / 2.0 for i in range(0, len(samples) - 1, channels)]
    else:
        mono = list(samples)
    envelope: list[float] = []
    window = max(1, int(rate / fps))
    peak = 1.0
    for i in range(frame_count):
        start = i * window
        chunk = mono[start : start + window] or [0.0]
        rms = math.sqrt(sum(v * v for v in chunk) / len(chunk))
        envelope.append(rms)
        peak = max(peak, rms)
    return [min(1.0, value / peak) for value in envelope]


def _prepare_presenter_plate(presenter_image: Path | None, *, width: int, height: int):
    """Load/resize Genova photoreal still once for the whole render (memory-safe).

    Returns (plate_image, mouth_y_ratio) or (None, None).
    Landscape full-body Genova stills place the face near the top of a 9:16 crop;
    portrait headshots keep the mouth lower.
    """
    if presenter_image is None:
        return None, None
    path = Path(presenter_image)
    if not path.is_file():
        return None, None
    from PIL import Image

    plate = Image.open(path).convert("RGB")
    src_w, src_h = plate.size
    # Cover the vertical frame while keeping the presenter centered.
    scale = max(width / max(1, src_w), height / max(1, src_h))
    resized = plate.resize((max(1, int(src_w * scale)), max(1, int(src_h * scale))), Image.Resampling.BILINEAR)
    left = max(0, (resized.size[0] - width) // 2)
    top = max(0, (resized.size[1] - height) // 2)
    cropped = resized.crop((left, top, left + width, top + height))
    plate.close()
    resized.close()
    # Full-body landscape Genova stills place the mouth ~14–16% down the 9:16 crop
    # (face near top after cover-crop). Portrait headshots keep the mouth lower.
    mouth_y_ratio = 0.148 if src_w >= src_h else 0.38
    return cropped, mouth_y_ratio


def _paste_static_plate(image, plate) -> None:
    """Paste the Genova plate at identity (no translation, no edge stretch)."""
    image.paste(plate, (0, 0))


def _apply_studio_lighting(image) -> None:
    """Constant key/fill grade. Does not move, stretch, or replace the presenter."""
    from PIL import Image, ImageDraw, ImageEnhance

    width, height = image.size
    overlay = Image.new("RGB", (width, height), (12, 24, 40))
    draw = ImageDraw.Draw(overlay)
    draw.ellipse((int(width * 0.02), int(height * 0.01), int(width * 0.58), int(height * 0.42)), fill=(78, 112, 146))
    draw.ellipse((int(width * 0.46), int(height * 0.02), int(width * 0.98), int(height * 0.36)), fill=(28, 52, 78))
    lit = Image.blend(image, overlay, 0.16)
    image.paste(lit)
    graded = ImageEnhance.Contrast(image).enhance(1.04)
    image.paste(graded)
    overlay.close()
    lit.close()
    graded.close()


def _draw_walking_frame(
    *,
    width: int,
    height: int,
    t: float,
    duration: float,
    mouth: float,
    caption_line: str,
    cta_text: str = "getamicor.com",
    fade_seconds: float = 2.0,
    presenter_plate=None,
    mouth_y_ratio: float = 0.18,
):
    """Compose one preview frame.

    Photoreal Genova plates stay fully static: no whole-image walk illusion, no
    edge stretch, and no artificial mouth overlays. Illustrated fallback keeps a
    stick-figure walk that is labeled as non-photoreal preview only.
    """
    from PIL import Image, ImageDraw, ImageFont

    # Illustrated walk cycle only (never applied to photoreal plates).
    phase = (t / 0.55) * math.pi * 2
    stride = math.sin(phase)
    bob = abs(math.sin(phase)) * 10
    _ = mouth  # reserved: genuine facial/lip synthesis requires paid providers
    _ = mouth_y_ratio

    if presenter_plate is not None:
        # Static photoreal plate preview — identity paste only (Issue #700).
        image = Image.new("RGB", (width, height), (12, 28, 48))
        _paste_static_plate(image, presenter_plate)
        _apply_studio_lighting(image)
        draw = ImageDraw.Draw(image)
        visual_mode = "genova_photoreal_plate"
        preview_label = "STATIC PLATE PREVIEW — not genuine walking"
    else:
        image = Image.new("RGB", (width, height), (12, 28, 48))
        draw = ImageDraw.Draw(image)
        # Soft studio backdrop with a stable key light, fill, and floor texture.
        for y in range(height):
            blend = y / max(1, height - 1)
            color = (
                int(18 + 22 * blend),
                int(34 + 28 * blend),
                int(52 + 24 * blend),
            )
            draw.line([(0, y), (width, y)], fill=color)
        draw.ellipse((width * 0.08, height * 0.02, width * 0.62, height * 0.38), fill=(46, 78, 108))
        draw.ellipse((width * 0.42, height * 0.04, width * 0.98, height * 0.34), fill=(24, 48, 72))
        floor_top = int(height * 0.78)
        draw.rectangle((0, floor_top, width, height), fill=(18, 36, 54))
        tile = max(16, width // 18)
        row = 0
        for y in range(floor_top, height, max(10, tile // 2)):
            offset = 0 if row % 2 == 0 else tile // 2
            for x in range(-tile, width + tile, tile):
                shade = 34 if ((x // tile) + row) % 2 == 0 else 16
                draw.rectangle((x + offset, y, x + offset + tile - 2, y + max(8, tile // 2) - 2), fill=(shade, 52, 72))
            row += 1

        cx = int(width * 0.48 + math.sin(t * 0.7) * 18)
        base_y = int(height * 0.72 - bob)
        skin = (198, 142, 104)
        hair = (28, 18, 14)
        blazer = (28, 78, 132)
        pants = (24, 36, 58)
        shoes = (20, 20, 24)
        shirt = (236, 242, 248)

        hip = (cx, base_y - 210)
        left_knee = (cx - 18 + int(42 * stride), base_y - 110)
        right_knee = (cx + 18 - int(42 * stride), base_y - 110)
        left_foot = (left_knee[0] - 8 + int(28 * stride), base_y - 8)
        right_foot = (right_knee[0] + 8 - int(28 * stride), base_y - 8)
        draw.line([hip, left_knee, left_foot], fill=pants, width=18)
        draw.line([hip, right_knee, right_foot], fill=pants, width=18)
        draw.ellipse((left_foot[0] - 16, left_foot[1] - 8, left_foot[0] + 22, left_foot[1] + 10), fill=shoes)
        draw.ellipse((right_foot[0] - 16, right_foot[1] - 8, right_foot[0] + 22, right_foot[1] + 10), fill=shoes)
        draw.rounded_rectangle((cx - 48, base_y - 360, cx + 48, base_y - 210), radius=28, fill=blazer)
        draw.rectangle((cx - 18, base_y - 340, cx + 18, base_y - 250), fill=shirt)
        shoulder = (cx, base_y - 340)
        left_hand = (cx - 70 - int(20 * stride), base_y - 250 + int(18 * math.cos(phase)))
        gesture = 0.35 + 0.25 * math.sin(t * 2.2)
        right_hand = (cx + 55 + int(70 * gesture), base_y - 300 - int(40 * gesture))
        draw.line([shoulder, left_hand], fill=blazer, width=14)
        draw.line([shoulder, (cx + 40, base_y - 300), right_hand], fill=blazer, width=14)
        draw.ellipse((left_hand[0] - 12, left_hand[1] - 12, left_hand[0] + 12, left_hand[1] + 12), fill=skin)
        draw.ellipse((right_hand[0] - 12, right_hand[1] - 12, right_hand[0] + 12, right_hand[1] + 12), fill=skin)
        head_c = (cx, base_y - 410)
        draw.ellipse((head_c[0] - 38, head_c[1] - 46, head_c[0] + 38, head_c[1] + 40), fill=skin)
        draw.ellipse((head_c[0] - 42, head_c[1] - 58, head_c[0] + 42, head_c[1] - 8), fill=hair)
        draw.ellipse((head_c[0] - 16, head_c[1] - 8, head_c[0] - 6, head_c[1] + 2), fill=(30, 24, 20))
        draw.ellipse((head_c[0] + 6, head_c[1] - 8, head_c[0] + 16, head_c[1] + 2), fill=(30, 24, 20))
        # Neutral closed mouth — illustrated preview is not facial lip synthesis.
        draw.ellipse(
            (head_c[0] - 10, head_c[1] + 14, head_c[0] + 10, head_c[1] + 20),
            fill=(120, 48, 58),
        )
        visual_mode = "illustrated_fallback"
        preview_label = "ILLUSTRATED PREVIEW — not photoreal motion"

    # Brand strip + honest capability label
    font_path = Path(__file__).parent / "fonts" / "DejaVuSans.ttf"
    try:
        title_font = ImageFont.truetype(str(font_path), 28) if font_path.is_file() else ImageFont.load_default()
        small_font = ImageFont.truetype(str(font_path), 18) if font_path.is_file() else ImageFont.load_default()
    except Exception:
        title_font = ImageFont.load_default()
        small_font = ImageFont.load_default()
    draw.text((24, 28), "AMICOR Creative Studio", font=title_font, fill=(255, 255, 255))
    draw.text((24, 62), preview_label, font=small_font, fill=(255, 210, 128))

    # Burn captions in-frame so we do not need a second memory-heavy ASS re-encode on Render.
    caption_lines = _wrap_caption(caption_line, width=28)
    if caption_lines:
        box_top = height - 160 - (24 * len(caption_lines))
        draw.rounded_rectangle(
            (16, box_top, width - 16, height - 40),
            radius=12,
            fill=(8, 18, 32),
        )
        y = box_top + 12
        for line in caption_lines:
            draw.text((28, y), line, font=small_font, fill=(255, 255, 255))
            y += 24

    # Soft CTA end card in the final seconds (replaces ASS fade burn-in).
    fade = max(1.0, float(fade_seconds or 2.0))
    if duration > 0 and t >= max(0.0, duration - fade):
        strength = min(1.0, (t - (duration - fade)) / fade)
        shade = int(12 + 40 * strength)
        draw.rectangle((0, int(height * 0.42), width, int(height * 0.62)), fill=(shade, shade + 8, shade + 18))
        cta = str(cta_text or "getamicor.com")
        draw.text((28, int(height * 0.48)), cta, font=title_font, fill=(255, 255, 255))

    # Timeline progress for narration/export review only — not a claim of body motion.
    progress = min(1.0, t / max(0.1, duration))
    draw.rectangle((24, height - 28, 24 + int((width - 48) * progress), height - 18), fill=(64, 168, 214))
    image.info["visual_mode"] = visual_mode
    return image


def _render_walking_core(
    *,
    output_mp4: Path,
    script: str,
    voice: str,
    min_seconds: float,
    max_seconds: float,
    target_seconds: float,
    fps: int,
    width: int,
    height: int,
    milestone: str,
    render_mode: str,
    license_status: str | None = None,
    speech_rate: str = "+0%",
    presenter_image: Path | None = None,
    preserve_full_script: bool = False,
    script_source: str = "storyboard",
) -> dict[str, Any]:
    original_script = " ".join(str(script or DEFAULT_SCRIPT).split())
    script = original_script
    script_was_trimmed = False
    if not script:
        raise WalkingPresenterError("SCRIPT_REQUIRED", "Walking presenter needs a short script.")

    ffmpeg = _ffmpeg()
    presenter_plate, mouth_y_ratio = _prepare_presenter_plate(
        presenter_image, width=width, height=height
    )
    visual_mode = "genova_photoreal_plate" if presenter_plate is not None else "illustrated_fallback"
    try:
        with tempfile.TemporaryDirectory(prefix="nova-walk-") as temp_name:
            temp = Path(temp_name)
            audio_mp3 = temp / "narration.mp3"
            # Prefer the commercial target timeline (e.g. 30s). Pad short narration with
            # silence through the CTA; never inflate past max_seconds when TTS runs long.
            duration = max(float(min_seconds), min(float(max_seconds), float(target_seconds)))
            cta_reserve = min(2.5, max(1.0, duration / 10))
            speech_budget = max(4.0, duration - cta_reserve)

            rate_candidates = [speech_rate]
            for candidate in ("+0%", "+5%", "+10%", "+15%", "+20%"):
                if candidate not in rate_candidates:
                    rate_candidates.append(candidate)

            narration = None
            wav_path = None
            audio_duration = 0.0
            working_script = script
            for rate in rate_candidates:
                attempt_mp3 = audio_mp3 if rate == speech_rate else temp / f"narration-{rate.replace('%', 'p').replace('+', 'plus').replace('-', 'minus')}.mp3"
                attempt = synthesize_female_narration(working_script, attempt_mp3, voice=voice, rate=rate)
                attempt_dur = float(attempt["duration_seconds"] or 0.0)
                narration = attempt
                wav_path = Path(attempt["wav_path"])
                audio_duration = attempt_dur
                if attempt_dur <= speech_budget:
                    break
            # Last resort: trim words until speech fits the CTA window at the fastest rate.
            # Selected/approved presenter scripts must not be silently truncated — fail instead.
            if preserve_full_script and audio_duration > speech_budget:
                raise WalkingPresenterError(
                    "SCRIPT_TOO_LONG",
                    (
                        "Selected presenter script still exceeds the commercial speech window after "
                        "rate adjustment. Shorten the approved script slightly, or choose a longer "
                        "duration band. Narration was not truncated."
                    ),
                )
            min_trim_words = 24 if duration >= 20.0 else max(3, int(speech_budget))
            while audio_duration > speech_budget and len(working_script.split()) > min_trim_words:
                words = working_script.split()
                if duration >= 20.0:
                    next_count = max(min_trim_words, len(words) - 8)
                else:
                    est = int(len(words) * (speech_budget / max(audio_duration, 0.1)))
                    next_count = max(min_trim_words, min(len(words) - 2, est))
                trimmed = " ".join(words[:next_count]).rstrip(" ,;:-—–")
                if trimmed and trimmed[-1] not in ".!?":
                    trimmed += "."
                if not trimmed or trimmed == working_script:
                    break
                working_script = trimmed
                attempt = synthesize_female_narration(
                    working_script, temp / "narration-trim.mp3", voice=voice, rate=rate_candidates[-1]
                )
                narration = attempt
                wav_path = Path(attempt["wav_path"])
                audio_duration = float(attempt["duration_seconds"] or 0.0)
            script = working_script
            script_was_trimmed = script != original_script
            if license_status in {"GREEN", "AMBER", "RED"}:
                narration = {**narration, "license_status": license_status}
                if license_status == "GREEN":
                    narration["commercial_use"] = (
                        "Owner accepted the Studio neural voice source for this AMICOR commercial. "
                        "No paid provider credits were purchased for narration."
                    )
            if audio_duration > duration and float(target_seconds) < 28.0:
                duration = max(float(min_seconds), min(float(max_seconds), audio_duration))
            frame_count = max(int(duration * fps), 24)
            rms = _rms_envelope(wav_path, fps=fps, frame_count=frame_count)
            cues = word_aligned_cues(script, min(duration, max(audio_duration, 0.8)))
            envelope = phoneme_mouth_envelope(cues, fps=fps, frame_count=frame_count, rms=rms)

            fade_seconds = min(2.5, max(1.0, duration / 10))
            cta_text = "getamicor.com"

            def _frame_at(index: int):
                t = index / fps
                mouth = envelope[index] if index < len(envelope) else 0.0
                # After the last cue, keep the final caption (or blank) — never loop to cue[0].
                active = next(
                    (c["text"] for c in cues if c["start"] <= t <= c["end"]),
                    "",
                )
                if not active and cues and t > float(cues[-1].get("end") or 0):
                    active = ""
                elif not active and cues and t < float(cues[0].get("start") or 0):
                    active = str(cues[0].get("text") or "")
                return _draw_walking_frame(
                    width=width,
                    height=height,
                    t=t,
                    duration=duration,
                    mouth=mouth,
                    caption_line=active,
                    cta_text=cta_text,
                    fade_seconds=fade_seconds,
                    presenter_plate=presenter_plate,
                    mouth_y_ratio=mouth_y_ratio or 0.18,
                )

            silent = temp / "silent.mp4"
            # Chunked encode keeps peak RAM under Render starter limits for ~30s spots.
            _encode_walking_silent_chunked(
                ffmpeg=ffmpeg,
                temp=temp,
                frame_builder=_frame_at,
                frame_count=frame_count,
                fps=fps,
                duration=duration,
                output_mp4=silent,
            )
            muxed = temp / "muxed.mp4"
            _run(
                [
                    ffmpeg, "-y", "-i", str(silent), "-i", str(wav_path),
                    "-filter_complex", f"[1:a]apad,atrim=0:{duration:.3f}[a]",
                    "-map", "0:v:0", "-map", "[a]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "96k",
                    "-ac", "1", "-ar", "24000",
                    "-t", f"{duration:.3f}", "-movflags", "+faststart", str(muxed),
                ]
            )
            # Captions + CTA are already burned into frames — skip ASS re-encode (was 192 MiB gated).
            output_mp4.parent.mkdir(parents=True, exist_ok=True)
            output_mp4.write_bytes(muxed.read_bytes())
            cue_payload = [{"start": c["start"], "end": c["end"], "text": c["text"]} for c in cues]
            output_mp4.with_suffix(".srt").write_text(srt_text(cue_payload), encoding="utf-8")
            # Sidecar WAV must match the muxed timeline (apad through CTA end card),
            # not the raw TTS clip — otherwise verify/export see a false early cutoff.
            padded_wav = output_mp4.with_suffix(".wav")
            _run(
                [
                    ffmpeg,
                    "-y",
                    "-i",
                    str(muxed),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "24000",
                    str(padded_wav),
                ]
            )
    finally:
        if presenter_plate is not None:
            try:
                presenter_plate.close()
            except Exception:
                pass

    validation = validate_presenter_mp4(output_mp4, min_seconds=min_seconds, max_seconds=max_seconds)
    from app.core.nova.creative_studio.pipeline_verify import verify_av_sync

    spoken = str((narration or {}).get("spoken_script") or canonical_spoken_script(script) or "")
    raw_narration_seconds = float((narration or {}).get("duration_seconds") or 0.0)
    pipeline = verify_av_sync(
        output_mp4,
        output_mp4.with_suffix(".wav"),
        spoken_script=spoken,
        caption_cues=cues,
        raw_narration_seconds=raw_narration_seconds,
    )
    # Ship gate: incomplete speech, AMICOR phonetic miss, caption miss, or A/V skew >0.35s
    # cannot mark the walking commercial as validated-ready.
    pipeline_ok = bool(
        pipeline.get("sync_ok")
        and pipeline.get("speech_complete")
        and pipeline.get("pronunciation_amicor_ok")
        and pipeline.get("captions_ok")
    )
    if isinstance(validation, dict):
        validation = {
            **validation,
            "pipeline_verify": pipeline,
            "pipeline_ok": pipeline_ok,
            "ok": bool(validation.get("ok")) and pipeline_ok,
        }
    plate_preview = visual_mode == "genova_photoreal_plate"
    motion_engine = (
        "static_presenter_plate_preview" if plate_preview else "illustrated_stick_figure_preview"
    )
    paid_motion_blocker = (
        "Genuine photoreal full-body walking, facial expression, and lip re-synthesis require "
        "owner-approved paid Kling (fal) and/or D-ID (or equivalent) credits with live flags "
        "enabled. Authorized zero-spend engines only produce static plate or illustrated "
        "previews with free edge-tts narration — not true AI motion synthesis."
    )
    return {
        "render_mode": render_mode,
        "milestone": milestone,
        "duration_seconds": validation["duration_seconds"],
        "planned_seconds": round(duration, 3),
        "width": width,
        "height": height,
        "fps": fps,
        "captions_burned_in": True,
        "word_aligned_captions": True,
        "presenter_identity": "genova_illustrated_preview" if presenter_plate is None else "genova_static_plate",
        "presenter_identity_stable": True,
        "lighting": "studio_key_fill",
        "floor_texture": presenter_plate is None,
        "voice_sync_ok": bool((pipeline or {}).get("sync_ok")),
        "caption_sync_ok": bool((pipeline or {}).get("captions_ok")),
        "subtitle_path": str(output_mp4.with_suffix(".srt")),
        "audio_path": str(output_mp4.with_suffix(".wav")),
        "audio_present": _has_audio_stream(output_mp4),
        # Honest motion / lip claims (Issue #700): previews are not certified motion.
        "lip_sync": False,
        "lip_sync_method": "none_preview_only",
        "body_lipsync": False,
        "presenter": True,
        "presenter_mode": "full_body_still" if plate_preview else "illustrated_full_body",
        "motion_style": "static_still_with_narration" if plate_preview else "illustrated_walk_preview",
        "full_body_walking": False,
        "genuine_motion_certified": False,
        "preview_only": True,
        "static_plate_preview": plate_preview,
        "visual_mode": visual_mode,
        "illustrated_fallback": visual_mode == "illustrated_fallback",
        "genova_photoreal_plate": plate_preview,
        "presenter_image": str(presenter_image) if presenter_image else None,
        "true_ai_motion_synthesis": False,
        "motion_engine": motion_engine,
        "paid_provider_charges": False,
        "commercial_slideshow": False,
        "publish_ready": False,
        "owner_review_required": True,
        "license_status": narration["license_status"],
        "narration": narration,
        "caption_cues": cues,
        "validation": validation,
        "pipeline_verify": pipeline,
        "pipeline_ok": pipeline_ok,
        "visible_end_card": "getamicor.com",
        "script": caption_script(script),
        "selected_script": caption_script(original_script),
        "script_source": script_source,
        "script_trimmed": bool(script_was_trimmed),
        "speech_complete": bool(pipeline.get("speech_complete")) and not bool(pipeline.get("speech_truncated")),
        "mobile_download_ready": bool(validation.get("ok")),
        "acceptance_gate_genuine_walking": "FAIL",
        "blocker_for_true_talking_walk": (
            paid_motion_blocker
            if plate_preview
            else "Genova presenter still missing from media store; illustrated preview is not photoreal motion."
        ),
        "paid_motion_blocker": paid_motion_blocker,
    }


def render_walking_presenter(
    *,
    output_mp4: Path,
    script: str = DEFAULT_SCRIPT,
    voice: str = DEFAULT_VOICE,
    target_seconds: float = TARGET_SECONDS,
    width: int = WIDTH,
    height: int = HEIGHT,
    license_status: str | None = None,
    presenter_image: Path | None = None,
) -> dict[str, Any]:
    """Render the Issue #351 five-second walking presenter milestone."""
    render_width, render_height, render_fps = _memory_profile(
        width=width,
        height=height,
        fps=FPS,
        target_seconds=float(target_seconds),
    )
    return _render_walking_core(
        output_mp4=output_mp4,
        script=script,
        voice=voice,
        min_seconds=4.5,
        max_seconds=6.5,
        target_seconds=target_seconds,
        fps=render_fps,
        width=render_width,
        height=render_height,
        milestone="5s_walking_presenter",
        render_mode="local_walking_presenter_lipsync",
        license_status=license_status,
        presenter_image=presenter_image,
    )


_WALKING_DURATION_BANDS: dict[int, dict[str, Any]] = {
    15: {
        "min_seconds": 13.0,
        "max_seconds": 17.0,
        "target_seconds": 15.0,
        "min_words": 18,
        "max_words": 32,
        "speech_rate": "+0%",
        "pad": "Visit getamicor.com slash nova-today to explore AMICOR Nova today.",
    },
    30: {
        "min_seconds": 28.0,
        "max_seconds": 32.0,
        "target_seconds": 30.0,
        "min_words": 40,
        "max_words": 70,
        "speech_rate": "-4%",
        "pad": (
            "AMICOR Nova prepares research, follow-ups, and drafts you can review first. "
            "Visit getamicor.com slash nova-today to explore AMICOR Nova today."
        ),
    },
    60: {
        "min_seconds": 58.0,
        "max_seconds": 62.0,
        "target_seconds": 60.0,
        "min_words": 90,
        "max_words": 140,
        "speech_rate": "-8%",
        "pad": (
            "AMICOR Nova prepares research, follow-ups, and drafts you can review first. "
            "Keep owner approval in place before outreach or publishing. "
            "Review every step with confidence while Genova presents AMICOR Nova clearly. "
            "Visit getamicor.com slash nova-today to explore AMICOR Nova today."
        ),
    },
}


def render_walking_commercial(
    *,
    output_mp4: Path,
    duration_seconds: int = 30,
    scenes: list[dict[str, Any]] | None = None,
    script: str | None = None,
    voice: str = DEFAULT_VOICE,
    width: int = WIDTH,
    height: int = HEIGHT,
    license_status: str | None = None,
    presenter_image: Path | None = None,
    preserve_full_script: bool | None = None,
) -> dict[str, Any]:
    """Free local H.264/AAC walking talking commercial for 15 / 30 / 60 seconds.

    Uses Genova plate (when available) + edge-tts + phoneme lip motion.
    Does not call fal/Kling/D-ID/OpenAI and does not purchase credits.
    Explicit presenter scripts win over storyboard voiceover concatenation.
    """
    try:
        seconds = int(duration_seconds)
    except (TypeError, ValueError) as exc:
        raise WalkingPresenterError("DURATION_INVALID", "Duration must be 15, 30, or 60 seconds.") from exc
    band = _WALKING_DURATION_BANDS.get(seconds)
    if band is None:
        raise WalkingPresenterError("DURATION_INVALID", "Duration must be 15, 30, or 60 seconds.")

    text, script_source = choose_walking_commercial_script(script=script, scenes=scenes)
    keep_full = bool(preserve_full_script) if preserve_full_script is not None else script_source == "presenter_script"
    words = text.split()
    if len(words) < int(band["min_words"]):
        text = f"{text} {band['pad']}".strip()
        words = text.split()
        # For 60s, allow a second pad pass if still short.
        if seconds == 60 and len(words) < int(band["min_words"]):
            text = f"{text} {band['pad']}".strip()
            words = text.split()
    # Never hard-cut an explicitly selected presenter script to fit a word budget.
    if script_source != "presenter_script" and len(words) > int(band["max_words"]):
        text = " ".join(words[: int(band["max_words"])])

    target = float(band["target_seconds"])
    render_width, render_height, render_fps = _memory_profile(
        width=width,
        height=height,
        fps=12 if target >= 20 else 12,
        target_seconds=target,
    )
    result = _render_walking_core(
        output_mp4=output_mp4,
        script=text,
        voice=voice,
        min_seconds=float(band["min_seconds"]),
        max_seconds=float(band["max_seconds"]),
        target_seconds=target,
        fps=render_fps,
        width=render_width,
        height=render_height,
        milestone=f"{seconds}s_walking_commercial",
        render_mode=f"local_walking_commercial_{seconds}s",
        license_status=license_status,
        speech_rate=str(band["speech_rate"]),
        presenter_image=presenter_image,
        preserve_full_script=keep_full,
        script_source=script_source,
    )
    result["final_promo"] = True
    result["scope"] = f"{seconds}-second AMICOR Creative Studio commercial"
    result["duration_target"] = seconds
    result["script_source"] = script_source
    return result


def render_walking_commercial_30s(
    *,
    output_mp4: Path,
    scenes: list[dict[str, Any]] | None = None,
    script: str | None = None,
    voice: str = DEFAULT_VOICE,
    width: int = WIDTH,
    height: int = HEIGHT,
    license_status: str | None = None,
    presenter_image: Path | None = None,
) -> dict[str, Any]:
    """Back-compat wrapper for the 30s free walking commercial."""
    return render_walking_commercial(
        output_mp4=output_mp4,
        duration_seconds=30,
        scenes=scenes,
        script=script,
        voice=voice,
        width=width,
        height=height,
        license_status=license_status,
        presenter_image=presenter_image,
    )
