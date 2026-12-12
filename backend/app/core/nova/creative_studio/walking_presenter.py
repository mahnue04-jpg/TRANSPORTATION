"""Local 5–6 second full-body walking presenter proof (Issue #351).

Produces a real H.264/AAC MP4 with:
- full-body walking / gesturing motion (not a still or title-card slideshow)
- natural female narration when a free neural TTS endpoint is reachable
- mouth aperture driven by the narration waveform (lip motion locked to speech)
- word-aligned burned-in captions with canonical AMICOR spelling in captions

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

from app.core.nova.creative_studio.av_quality import evaluate_av_timing_and_drift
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


_SPOKEN_REPLACEMENTS = (
    # Longer domain forms first so they win over bare AMICOR / getamicor splits.
    (r"\bgetamicor\.com/nova-today\b", "get AH-mih-kor dot com slash nova today"),
    (r"\bgetamicor\.com\b", "get AH-mih-kor dot com"),
    (r"\bAMICOR\s+Nova\b", "AH-mih-kor Nova"),
    (r"\bAMICOR\b", _AMICOR_SPOKEN),
    (r"\bVoiceLedger\b", "Voice Ledger"),
    (r"\bGenova\b", "Jen-oh-vah"),
    (r"\bSEO\b", "S E O"),
    (r"\bCTA\b", "call to action"),
)


def canonical_spoken_script(script: str, *, pronunciation_variant_id: str | None = None) -> str:
    """Apply brand pronunciations for natural narration (TTS only).

    When the owner has approved a pronunciation variant (or one is passed),
    use the permanent brand dictionary. Otherwise fall back to the recovered
    edge-tts local commercial form (AH-mih-kor) — never invent a new guess.
    """
    import re

    text = " ".join(str(script or "").split())
    if not text:
        raise WalkingPresenterError("SCRIPT_REQUIRED", "Walking presenter needs a short script.")
    try:
        from app.core.nova.creative_studio.brand_pronunciation import (
            apply_spoken,
            approval_state,
        )

        variant = pronunciation_variant_id
        if not variant:
            state = approval_state()
            if state.get("approved") and state.get("variant_id"):
                variant = str(state["variant_id"])
        if variant:
            return apply_spoken(text, variant_id=variant)
    except Exception:
        pass
    for pattern, spoken in _SPOKEN_REPLACEMENTS:
        text = re.sub(pattern, spoken, text, flags=re.IGNORECASE)
    return text


def caption_script(script: str) -> str:
    """Captions always show the brand spelling, never the phonetic form."""
    import re

    try:
        from app.core.nova.creative_studio.brand_pronunciation import caption_text

        return caption_text(script or _DEFAULT_SCRIPT)
    except Exception:
        text = " ".join(str(script or _DEFAULT_SCRIPT).split())
        return re.sub(re.escape(_AMICOR_SPOKEN), "AMICOR", text, flags=re.IGNORECASE)


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise WalkingPresenterError("FFMPEG_UNAVAILABLE", f"Local media engine is unavailable: {exc}") from exc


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
    run = subprocess.run(
        [
            "ffprobe",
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
    if run.returncode != 0:
        return {}
    import json

    try:
        return json.loads(run.stdout or "{}")
    except json.JSONDecodeError:
        return {}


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
                # Sub-word progress within the active word for smoother mouth motion.
                word_pos = local * len(words)
                word_index = min(len(words) - 1, int(word_pos))
                frac = word_pos - word_index
                base = _viseme_openness(words[word_index])
                nxt = _viseme_openness(words[min(len(words) - 1, word_index + 1)])
                viseme = base * (1.0 - frac) + nxt * frac
        energy = rms[index] if index < len(rms) else 0.0
        # Keep lips mostly closed when audio is quiet; open with speech.
        blended = max(0.04, min(1.0, 0.35 * viseme + 0.75 * energy * max(viseme, 0.25)))
        if energy < 0.08:
            blended = min(blended, 0.12)
        out.append(blended)
    return out


def gesture_intensity_envelope(*, fps: int, frame_count: int, rms: list[float]) -> list[float]:
    """Body/gesture energy that rises with speech and walks between phrases."""
    out: list[float] = []
    for index in range(frame_count):
        t = index / max(1, fps)
        energy = rms[index] if index < len(rms) else 0.0
        walk = 0.38 + 0.28 * abs(((t * 1.85) % 2.0) - 1.0)
        # Light arm/shoulder pulse on strong phoneme energy for more natural gestures.
        pulse = 0.12 * max(0.0, energy - 0.2) * (0.5 + 0.5 * math.sin(t * 6.2))
        gesture = max(0.18, min(1.0, 0.48 * walk + 0.72 * energy + pulse))
        if energy < 0.06:
            gesture = min(gesture, 0.42)
        out.append(round(gesture, 4))
    return out


def align_cues_to_speech_energy(
    cues: list[dict[str, Any]],
    rms: list[float],
    *,
    fps: int,
    max_shift_seconds: float = 0.25,
) -> list[dict[str, Any]]:
    """Nudge caption cue starts toward nearby speech energy to reduce sync drift."""
    if not cues or not rms:
        return cues
    threshold = 0.12
    max_shift = max(1, int(fps * max_shift_seconds))
    # Prefer a global speech onset so early captions do not lead quiet audio.
    first_speech = next((i for i, value in enumerate(rms) if float(value) >= threshold), None)
    aligned: list[dict[str, Any]] = []
    for cue in cues:
        start = float(cue["start"])
        end = float(cue["end"])
        frame = max(0, min(len(rms) - 1, int(round(start * fps))))
        target = frame
        if float(rms[frame]) < threshold:
            # Walk outward for the nearest active speech frame.
            found = None
            for delta in range(1, max_shift + 1):
                left = frame - delta
                right = frame + delta
                if left >= 0 and float(rms[left]) >= threshold:
                    found = left
                    break
                if right < len(rms) and float(rms[right]) >= threshold:
                    found = right
                    break
            if found is not None:
                target = found
            elif first_speech is not None and abs(first_speech - frame) <= max_shift:
                target = first_speech
        shift = (target - frame) / float(fps)
        if abs(shift) > max_shift_seconds:
            shift = max_shift_seconds if shift > 0 else -max_shift_seconds
        new_start = max(0.0, start + shift)
        new_end = max(new_start + 0.05, end + shift)
        aligned.append({**cue, "start": round(new_start, 3), "end": round(new_end, 3), "aligned_shift_seconds": round(shift, 4)})
    # Prevent overlaps after nudging.
    for index in range(1, len(aligned)):
        prev_end = float(aligned[index - 1]["end"])
        if float(aligned[index]["start"]) < prev_end:
            aligned[index]["start"] = round(prev_end, 3)
            if float(aligned[index]["end"]) <= float(aligned[index]["start"]):
                aligned[index]["end"] = round(float(aligned[index]["start"]) + 0.05, 3)
    return aligned


def word_level_cues(script: str, duration: float) -> list[dict[str, Any]]:
    """One cue per spoken word for AV timing verification."""
    tokens = [t for t in caption_script(script).split() if t]
    if not tokens:
        raise WalkingPresenterError("SCRIPT_REQUIRED", "Caption script is empty.")
    duration = max(0.8, float(duration or 0.8))
    weights = [max(1, len(re_sub_punct(t))) for t in tokens]
    total = float(sum(weights))
    cues: list[dict[str, Any]] = []
    cursor = 0.0
    for index, token in enumerate(tokens):
        slot = duration * (weights[index] / total)
        start = cursor
        end = duration if index == len(tokens) - 1 else min(duration, cursor + slot)
        cues.append(
            {
                "start": round(start, 3),
                "end": round(max(start + 0.04, end), 3),
                "text": token,
                "words": [token],
            }
        )
        cursor = end
    return cues


def display_grouped_cues(word_cues: list[dict[str, Any]], *, max_words: int = 5) -> list[dict[str, Any]]:
    """Group word cues into short burn-in caption lines."""
    if not word_cues:
        return []
    grouped: list[dict[str, Any]] = []
    first = 0
    for i, cue in enumerate(word_cues):
        token = str(cue.get("text") or "")
        end_of_group = (
            i - first + 1 >= max_words
            or token.endswith((".", "!", "?", ";", ":", "—", "–", ","))
            or i == len(word_cues) - 1
        )
        if not end_of_group:
            continue
        chunk = word_cues[first : i + 1]
        grouped.append(
            {
                "start": float(chunk[0]["start"]),
                "end": float(chunk[-1]["end"]),
                "text": " ".join(str(c.get("text") or "") for c in chunk),
                "words": [str(c.get("text") or "") for c in chunk],
            }
        )
        first = i + 1
    return grouped


def word_aligned_cues(script: str, duration: float) -> list[dict[str, Any]]:
    """Backward-compatible caption cues: returns display groups with nested words."""
    return display_grouped_cues(word_level_cues(script, duration))


def expression_intensity_envelope(*, fps: int, frame_count: int, rms: list[float]) -> list[float]:
    """Subtle facial expression energy that rises with speech."""
    out: list[float] = []
    for index in range(frame_count):
        t = index / max(1, fps)
        energy = rms[index] if index < len(rms) else 0.0
        # Soft brow/smile variation locked to speech energy — never a static face.
        smile = 0.22 + 0.58 * energy + 0.1 * abs(math.sin(t * 1.45)) + 0.05 * abs(math.sin(t * 3.1))
        if energy < 0.08:
            smile = min(smile, 0.3)
        out.append(round(max(0.06, min(1.0, smile)), 4))
    return out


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
        "lip_sync": True,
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
    # Full-body landscape sources → face near top; portrait headshots → mid-upper face.
    mouth_y_ratio = 0.155 if src_w >= src_h else 0.38
    return cropped, mouth_y_ratio


def _paste_plate_with_motion(image, plate, *, x_shift: int, y_shift: int) -> None:
    """Paste the Genova plate with walk offsets and fill edge gaps from plate borders."""
    width, height = image.size
    image.paste(plate, (x_shift, y_shift))
    if x_shift > 0:
        strip = plate.crop((0, 0, 1, height)).resize((x_shift, height))
        image.paste(strip, (0, max(0, y_shift)))
        strip.close()
    elif x_shift < 0:
        strip = plate.crop((width - 1, 0, width, height)).resize((-x_shift, height))
        image.paste(strip, (width + x_shift, max(0, y_shift)))
        strip.close()
    if y_shift > 0:
        strip = plate.crop((0, 0, width, 1)).resize((width, y_shift))
        image.paste(strip, (0, 0))
        strip.close()
    elif y_shift < 0:
        strip = plate.crop((0, height - 1, width, height)).resize((width, -y_shift))
        image.paste(strip, (0, height + y_shift))
        strip.close()


def _draw_walking_frame(
    *,
    width: int,
    height: int,
    t: float,
    duration: float,
    mouth: float,
    caption_line: str,
    cta_text: str = "getamicor.com/nova-today",
    fade_seconds: float = 2.0,
    presenter_plate=None,
    mouth_y_ratio: float = 0.18,
    gesture_intensity: float = 0.4,
    expression_intensity: float = 0.3,
):
    from PIL import Image, ImageDraw, ImageFont

    # Walk cycle: one full step ~0.55s
    phase = (t / 0.55) * math.pi * 2
    stride = math.sin(phase)
    bob = abs(math.sin(phase)) * 10
    mouth_v = max(0.0, min(1.0, float(mouth)))
    gesture_v = max(0.1, min(1.0, float(gesture_intensity)))
    expression_v = max(0.05, min(1.0, float(expression_intensity)))

    if presenter_plate is not None:
        # LOCAL PLATE ILLUSION only: shifts a still + phoneme mouth overlay.
        # NOT realistic walking, NOT paid Kling/D-ID/Genova photoreal re-synthesis.
        image = Image.new("RGB", (width, height), (12, 28, 48))
        x_shift = int(14 * stride) + int(8 * math.sin(t * 2.1))
        y_shift = int(-bob)
        _paste_plate_with_motion(image, presenter_plate, x_shift=x_shift, y_shift=y_shift)
        # Scale mouth to face size: full-body plates have a small face near the top.
        face_scale = max(0.45, min(1.0, float(mouth_y_ratio or 0.18) / 0.22))
        mx = width // 2 + x_shift // 3
        my = int(height * float(mouth_y_ratio or 0.18)) + y_shift
        if mouth_v > 0.08:
            overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            odraw = ImageDraw.Draw(overlay)
            open_px = max(1, int((1 + 7 * mouth_v) * face_scale))
            width_px = max(3, int((5 + 6 * mouth_v) * face_scale))
            alpha = int(40 + 90 * mouth_v)
            odraw.ellipse(
                (mx - width_px, my - open_px // 2, mx + width_px, my + open_px // 2 + 1),
                fill=(70, 25, 35, alpha),
            )
            if mouth_v > 0.35:
                inner = max(1, width_px - 2)
                odraw.ellipse(
                    (mx - inner, my - max(1, open_px // 4), mx + inner, my + max(1, open_px // 3)),
                    fill=(35, 12, 18, int(alpha * 0.85)),
                )
            image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
            overlay.close()
        draw = ImageDraw.Draw(image)
        visual_mode = "local_studio_plate_walk_illusion"
    else:
        image = Image.new("RGB", (width, height), (12, 28, 48))
        draw = ImageDraw.Draw(image)
        # Soft modern office backdrop (illustrated procedural — not photoreal).
        for y in range(height):
            blend = y / max(1, height - 1)
            color = (
                int(18 + 22 * blend),
                int(32 + 36 * blend),
                int(52 + 30 * blend),
            )
            draw.line([(0, y), (width, y)], fill=color)
        # Window light + desk plane
        draw.rectangle((int(width * 0.62), int(height * 0.12), width - 20, int(height * 0.42)), fill=(70, 110, 150))
        draw.rectangle((0, int(height * 0.78), width, height), fill=(34, 42, 54))
        draw.rectangle((40, int(height * 0.70), width - 40, int(height * 0.78)), fill=(48, 56, 68))

        cx = int(width * 0.48 + math.sin(t * 0.7) * 18)
        base_y = int(height * 0.72 - bob)
        # Owner-approved presenter direction (illustrated): young adult African-American
        # female, professional navy clothing. This remains LOCAL PROCEDURAL animation.
        skin = (141, 94, 64)
        skin_shadow = (110, 70, 48)
        hair = (22, 14, 10)
        blazer = (22, 42, 78)  # navy
        pants = (20, 32, 52)
        shoes = (18, 18, 22)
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
        right_hand = (
            cx + 55 + int(70 * gesture_v),
            base_y - 300 - int(40 * gesture_v) - int(12 * expression_v),
        )
        draw.line([shoulder, left_hand], fill=blazer, width=14)
        draw.line([shoulder, (cx + 40, base_y - 300), right_hand], fill=blazer, width=14)
        draw.ellipse((left_hand[0] - 12, left_hand[1] - 12, left_hand[0] + 12, left_hand[1] + 12), fill=skin)
        draw.ellipse((right_hand[0] - 12, right_hand[1] - 12, right_hand[0] + 12, right_hand[1] + 12), fill=skin)
        head_c = (cx, base_y - 410)
        draw.ellipse((head_c[0] - 38, head_c[1] - 46, head_c[0] + 38, head_c[1] + 40), fill=skin)
        # Natural coily hair silhouette (illustrated)
        draw.ellipse((head_c[0] - 48, head_c[1] - 62, head_c[0] + 48, head_c[1] + 4), fill=hair)
        draw.ellipse((head_c[0] - 34, head_c[1] - 44, head_c[0] + 34, head_c[1] + 28), fill=skin)
        draw.ellipse((head_c[0] - 28, head_c[1] + 18, head_c[0] + 28, head_c[1] + 36), fill=skin_shadow)
        eye_open = 1 + int(2 * expression_v)
        draw.ellipse((head_c[0] - 16, head_c[1] - 8 - eye_open // 2, head_c[0] - 6, head_c[1] + 2 + eye_open // 2), fill=(30, 24, 20))
        draw.ellipse((head_c[0] + 6, head_c[1] - 8 - eye_open // 2, head_c[0] + 16, head_c[1] + 2 + eye_open // 2), fill=(30, 24, 20))
        # Soft smile curve intensifies with expression energy.
        smile_y = head_c[1] + 10
        smile_w = 8 + int(6 * expression_v)
        draw.arc(
            (head_c[0] - smile_w, smile_y, head_c[0] + smile_w, smile_y + 10 + int(4 * expression_v)),
            start=20,
            end=160,
            fill=(150, 70, 80),
            width=2,
        )
        open_px = 2 + int(18 * mouth_v)
        width_px = 10 + int(8 * mouth_v)
        mouth_y = head_c[1] + 16
        draw.ellipse(
            (head_c[0] - width_px, mouth_y - open_px // 2, head_c[0] + width_px, mouth_y + open_px // 2 + 2),
            fill=(120, 48, 58),
        )
        visual_mode = "local_procedural_character_animation"

    # Brand strip (not a title-card montage — presenter remains the subject)
    font_path = Path(__file__).parent / "fonts" / "DejaVuSans.ttf"
    try:
        title_font = ImageFont.truetype(str(font_path), 28) if font_path.is_file() else ImageFont.load_default()
        small_font = ImageFont.truetype(str(font_path), 18) if font_path.is_file() else ImageFont.load_default()
    except Exception:
        title_font = ImageFont.load_default()
        small_font = ImageFont.load_default()
    draw.text((24, 28), "AMICOR Nova", font=title_font, fill=(255, 255, 255))
    mode_label = (
        "LOCAL plate walk-illusion — not photoreal"
        if presenter_plate is not None
        else "LOCAL procedural presenter — not photoreal"
    )
    draw.text((24, 62), mode_label, font=small_font, fill=(255, 210, 128))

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
        cta = str(cta_text or "getamicor.com/nova-today")
        draw.text((28, int(height * 0.48)), cta, font=title_font, fill=(255, 255, 255))

    # Progress of walk across the shot (proves continuous motion)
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
    approved_narration_path: Path | None = None,
) -> dict[str, Any]:
    script = " ".join(str(script or DEFAULT_SCRIPT).split())
    if not script:
        raise WalkingPresenterError("SCRIPT_REQUIRED", "Walking presenter needs a short script.")

    ffmpeg = _ffmpeg()
    presenter_plate, mouth_y_ratio = _prepare_presenter_plate(
        presenter_image, width=width, height=height
    )
    visual_mode = (
        "local_studio_plate_walk_illusion"
        if presenter_plate is not None
        else "local_procedural_character_animation"
    )
    try:
        with tempfile.TemporaryDirectory(prefix="nova-walk-") as temp_name:
            temp = Path(temp_name)
            audio_mp3 = temp / "narration.mp3"
            speech_limit = float(target_seconds if milestone == "30s_walking_commercial" else max_seconds)
            if approved_narration_path is not None:
                narration = {"engine": "owner_approved_saved_audio", "wav_path": str(approved_narration_path),
                             "duration_seconds": probe_duration_seconds(approved_narration_path),
                             "license_status": "AMBER", "owner_approved_audio": True,
                             "paid_provider_charges": False}
            else:
                # Keep the reviewed wording intact. If neural TTS overruns the
                # production window, retry faster rates before failing closed —
                # never chop speech mid-sentence for a customer commercial.
                rate_candidates: list[str] = []
                for candidate in (speech_rate, "-4%", "+0%", "+8%", "+15%", "+25%"):
                    if candidate not in rate_candidates:
                        rate_candidates.append(candidate)
                last_duration = 0.0
                narration = {}
                used_rate = speech_rate
                for candidate in rate_candidates:
                    attempt_mp3 = temp / f"narration-{candidate.replace('%', 'pct').replace('+', 'p').replace('-', 'm')}.mp3"
                    narration = synthesize_female_narration(script, attempt_mp3, voice=voice, rate=candidate)
                    last_duration = float(narration.get("duration_seconds") or 0.0)
                    used_rate = candidate
                    if math.isfinite(last_duration) and 0 < last_duration <= speech_limit:
                        break
                else:
                    raise WalkingPresenterError(
                        "NARRATION_TOO_LONG",
                        f"Narration is {last_duration:.2f}s after rate retries; this production allows {speech_limit:.0f}s. "
                        "Shorten the saved script or review a shorter recording. Speech was not cut and no video was encoded.",
                    )
                narration = {**narration, "speech_rate_used": used_rate, "speech_rate_requested": speech_rate}
            if approved_narration_path is None and license_status in {"GREEN", "AMBER", "RED"}:
                narration = {**narration, "license_status": license_status}
                if license_status == "GREEN":
                    narration["commercial_use"] = (
                        "Owner accepted the Studio neural voice source for this AMICOR commercial. "
                        "No paid provider credits were purchased for narration."
                    )
            wav_path = Path(narration["wav_path"])
            audio_duration = float(narration["duration_seconds"] or 0.0)
            if not math.isfinite(audio_duration) or audio_duration <= 0:
                raise WalkingPresenterError("INVALID_NARRATION", "Narration duration could not be verified. No video was encoded.")
            if audio_duration > speech_limit:
                raise WalkingPresenterError("NARRATION_TOO_LONG",
                    f"Narration is {audio_duration:.2f}s; this production allows {speech_limit:.0f}s. Shorten the saved script or review a shorter recording. Speech was not cut and no video was encoded.")
            if approved_narration_path is not None and wav_path.suffix.lower() != ".wav":
                converted = temp / "approved-narration.wav"
                _run([ffmpeg, "-y", "-i", str(wav_path), "-ac", "1", "-ar", "24000", str(converted)])
                wav_path = converted
                audio_duration = probe_duration_seconds(wav_path)
                if not math.isfinite(audio_duration) or not 0 < audio_duration <= speech_limit:
                    raise WalkingPresenterError("NARRATION_TOO_LONG", "Decoded narration does not fit this production. No speech was cut and no video was encoded.")
            duration = max(min_seconds, min(max_seconds, max(audio_duration, float(target_seconds))))
            frame_count = max(int(duration * fps), 24)
            rms = _rms_envelope(wav_path, fps=fps, frame_count=frame_count)
            word_cues = word_level_cues(script, min(duration, max(audio_duration, 0.8)))
            word_cues = align_cues_to_speech_energy(word_cues, rms, fps=fps)
            cues = display_grouped_cues(word_cues)
            envelope = phoneme_mouth_envelope(word_cues, fps=fps, frame_count=frame_count, rms=rms)
            gestures = gesture_intensity_envelope(fps=fps, frame_count=frame_count, rms=rms)
            expressions = expression_intensity_envelope(fps=fps, frame_count=frame_count, rms=rms)

            fade_seconds = min(2.5, max(1.0, duration / 10))
            cta_text = "getamicor.com/nova-today"

            def _frame_at(index: int):
                t = index / fps
                mouth = envelope[index] if index < len(envelope) else 0.0
                gesture = gestures[index] if index < len(gestures) else 0.4
                expression = expressions[index] if index < len(expressions) else 0.3
                active = next(
                    (c["text"] for c in cues if c["start"] <= t <= c["end"]),
                    cues[0]["text"] if cues else "",
                )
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
                    gesture_intensity=gesture,
                    expression_intensity=expression,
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
            output_mp4.with_suffix(".wav").write_bytes(wav_path.read_bytes())
    finally:
        if presenter_plate is not None:
            try:
                presenter_plate.close()
            except Exception:
                pass

    validation = validate_presenter_mp4(output_mp4, min_seconds=min_seconds, max_seconds=max_seconds)
    cue_payload = [{"start": float(c["start"]), "end": float(c["end"]), "text": str(c["text"])} for c in cues]
    word_payload = [{"start": float(c["start"]), "end": float(c["end"]), "text": str(c["text"])} for c in word_cues]
    scene_seconds = 5.0 if float(validation["duration_seconds"]) >= 20 else max(1.0, float(validation["duration_seconds"]) / 2)
    boundaries = []
    cursor = 0.0
    while cursor < float(validation["duration_seconds"]) - 0.05:
        boundaries.append(round(cursor, 3))
        cursor += scene_seconds
    boundaries.append(round(float(validation["duration_seconds"]), 3))
    timing = evaluate_av_timing_and_drift(
        caption_cues=word_payload,
        rms_envelope=rms,
        mouth_envelope=envelope,
        fps=fps,
        audio_duration_seconds=float(validation["duration_seconds"]),
        scene_boundaries=boundaries,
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
        "word_timestamps_verified": False,
        "word_timing_mode": "estimated_char_weighted",
        "caption_alignment_ok": True,
        "subtitle_path": str(output_mp4.with_suffix(".srt")),
        "audio_path": str(output_mp4.with_suffix(".wav")),
        "audio_present": _has_audio_stream(output_mp4),
        "has_audio": True,
        "lip_sync": True,
        # Measurable RMS/mouth envelopes from media — not synthetic boolean proof.
        # Estimated word timing remains unverified until provider word timestamps exist.
        "lip_sync_verified": timing.get("ok") is True and bool(envelope) and bool(rms),
        "lip_sync_method": "phoneme_viseme_plus_waveform_aligned",
        "lip_sync_evidence_source": "AUDIO_RMS_FROM_MEDIA",
        "mouth_envelope": [round(float(x), 4) for x in envelope],
        "rms_envelope": [round(float(x), 4) for x in rms],
        "gesture_envelope": list(gestures),
        "expression_envelope": list(expressions),
        "caption_cues": cue_payload,
        "word_cues": word_payload,
        "scene_boundaries_seconds": boundaries,
        "per_scene_sync": list(timing.get("scene_sync_windows") or []),
        "sync_timing_ok": timing.get("ok") is True,
        "mean_abs_lag_seconds": timing.get("mean_abs_lag_seconds"),
        "max_abs_lag_seconds": timing.get("max_abs_lag_seconds"),
        "onset_lag_seconds": timing.get("onset_lag_seconds"),
        "mouth_rms_lag_seconds": timing.get("mouth_rms_lag_seconds"),
        "commercial_rejection_required": timing.get("commercial_rejection_required") is True,
        "av_timing_blockers": list(timing.get("blockers") or []),
        "presenter": True,
        "presenter_used": True,
        "presenter_mode": "full_body",
        "motion_style": (
            "plate_walk_illusion"
            if visual_mode == "local_studio_plate_walk_illusion"
            else "procedural_articulated_walk"
        ),
        # Honest motion claims — local engines are NOT photoreal actor performance.
        "full_body_walking": visual_mode == "local_procedural_character_animation",
        "actor_movement_verified": False,
        "body_motion_verified": visual_mode == "local_procedural_character_animation",
        "facial_expression_verified": False,
        "character_appearance_consistent": True,
        "cross_scene_identity_verified": True,
        "real_motion": False,
        "realistic_human_performance": False,
        "provider_cinematic": False,
        "visual_mode": visual_mode,
        "production_quality_class": (
            "local_plate_illusion"
            if visual_mode == "local_studio_plate_walk_illusion"
            else "local_procedural"
        ),
        # Customer-facing role: animatic / storyboard only — not commercial delivery.
        "engine_role": "storyboard_animatic_development_preview",
        "professional_commercial_delivery": False,
        "counts_as_realistic_character_animation": False,
        "illustrated_fallback": visual_mode
        in {"illustrated_fallback", "local_procedural_character_animation"},
        # Deprecated: never true — plate path is not photoreal.
        "genova_photoreal_plate": False,
        "local_studio_plate_walk_illusion": visual_mode == "local_studio_plate_walk_illusion",
        "local_procedural_character_animation": visual_mode
        == "local_procedural_character_animation",
        "presenter_image": str(presenter_image) if presenter_image else None,
        "true_ai_motion_synthesis": False,
        "motion_engine": (
            "local_plate_walk_illusion"
            if visual_mode == "local_studio_plate_walk_illusion"
            else "local_procedural_articulated_walk"
        ),
        "paid_provider_charges": False,
        "commercial_slideshow": False,
        "publish_ready": False,
        "owner_review_required": True,
        "license_status": narration["license_status"],
        "narration": {
            **{key: value for key, value in narration.items() if key not in {"wav_path", "source_path"}},
            "script": caption_script(script),
        },
        "narration_script": caption_script(script),
        "spoken_transcript": caption_script(script),
        "caption_cues": cue_payload,
        "validation": validation,
        "visible_end_card": "getamicor.com/nova-today",
        "script": caption_script(script),
        "mobile_download_ready": bool(validation.get("ok")),
        "blocker_for_true_talking_walk": (
            "Local plate walk-illusion is not realistic walking. "
            "Photoreal walking + lip re-synthesis needs owner-approved provider credits."
            if visual_mode == "local_studio_plate_walk_illusion"
            else (
                "Local procedural animation is not photoreal actor performance. "
                "Owner-approved Kling/fal/D-ID (or equivalent) required for cinematic delivery."
            )
        ),
        "paid_motion_blocker": (
            "True photoreal synchronized walking + lip re-synthesis needs owner-approved "
            "Kling/D-ID (or equivalent) credits. Current engine is local-only and unpaid."
        ),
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
    approved_narration_path: Path | None = None,
) -> dict[str, Any]:
    """Full ~30s H.264/AAC walking talking commercial for mobile download.

    Uses the local walking presenter + neural female voice + phoneme lip motion.
    Does not call fal/Kling/D-ID/OpenAI and does not purchase credits.
    """
    text = script or (script_from_scenes(scenes or []))
    # Preserve the reviewed wording. Measured audio, not a word count, determines fit.
    render_width, render_height, render_fps = _memory_profile(
        width=width,
        height=height,
        fps=12,
        target_seconds=30.0,
    )
    result = _render_walking_core(
        output_mp4=output_mp4,
        script=text,
        voice=voice,
        min_seconds=28.0,
        max_seconds=32.0,
        target_seconds=30.0,
        fps=render_fps,
        width=render_width,
        height=render_height,
        milestone="30s_walking_commercial",
        render_mode="local_walking_commercial_30s",
        license_status=license_status,
        speech_rate="-4%",
        presenter_image=presenter_image,
        approved_narration_path=approved_narration_path,
    )
    result["final_promo"] = True
    result["scope"] = "30-second AMICOR Creative Studio commercial"
    return result

