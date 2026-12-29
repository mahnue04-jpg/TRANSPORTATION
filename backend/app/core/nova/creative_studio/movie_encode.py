"""Owner-only local Movie Studio encoding from imported Character Library frames.

This path sequences scenes, applies transitions and camera motion, mixes local
audio, and writes an MP4. It does not lift Release STOP, publish, or substitute
preset characters.
"""

from __future__ import annotations

import array
import math
import os
import shutil
import sys
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

from PIL import Image

from app.core.nova.creative_studio.movie_render import (
    MovieRenderError,
    mix_scene_audio,
    release_sprite_cache,
    render_imported_frame,
)
from app.core.nova.creative_studio.soundtrack import SoundtrackError, _ffmpeg

FPS = 12
VISEMES = ("rest", "closed", "narrow", "open", "round", "wide")


def voice_activity_visemes(source: Path, work: Path, *, frames: int, fps: int) -> list[str]:
    """Derive approximate mouth activity from the assigned utterance's PCM.

    This follows the actual audio clock, not letters in a script. The coarse
    RMS/zero-crossing shapes are not phoneme alignment or photoreal lip sync.
    Fail closed on unreadable, silent or audibly truncated dialogue.
    """
    decoded = work / "voice-analysis.wav"
    result = subprocess.run(
        [_ffmpeg(), "-y", "-i", str(source), "-t", "25", "-ac", "1",
         "-ar", "24000", "-c:a", "pcm_s16le", str(decoded)],
        check=False, capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0 or not decoded.is_file():
        raise MovieRenderError("DIALOGUE_DECODE_FAILED", "Assigned dialogue audio could not be decoded.")
    with wave.open(str(decoded), "rb") as handle:
        rate = handle.getframerate()
        samples = array.array("h")
        samples.frombytes(handle.readframes(handle.getnframes()))
        if sys.byteorder != "little":
            samples.byteswap()
    if len(samples) >= 25 * rate:
        raise MovieRenderError("DIALOGUE_TOO_LONG", "Use a scene-specific utterance shorter than 25 seconds for bounded validation.")
    windows = []
    for frame in range(max(frames, math.ceil(len(samples) * fps / rate))):
        piece = samples[int(frame * rate / fps):int((frame + 1) * rate / fps)]
        if not piece:
            windows.append((0.0, 0.0))
            continue
        mean = sum(piece) / len(piece)
        rms = math.sqrt(sum((sample - mean) ** 2 for sample in piece) / len(piece))
        crossing = sum((piece[i-1] - mean < 0) != (piece[i] - mean < 0)
                       for i in range(1, len(piece))) / max(1, len(piece) - 1)
        windows.append((rms, crossing))
    peak = max((value for value, _ in windows), default=0.0)
    if peak < 70:
        raise MovieRenderError("DIALOGUE_SILENT", "The assigned dialogue does not contain audible speech activity.")
    gate = max(65.0, peak * 0.045)
    # One extra analysis window covers a partial trailing frame. Speech that
    # fits the declared scene duration must not fail because rounding shortened it.
    if any(value > gate for value, _ in windows[frames + 1:]):
        raise MovieRenderError("DIALOGUE_TOO_LONG", "Assigned dialogue extends beyond the scene; increase its duration or supply the matching utterance.")
    shapes = []
    for rms, crossing in windows[:frames]:
        if rms < gate:
            shapes.append("rest")
        elif crossing > 0.20:
            shapes.append("narrow")
        elif rms / peak > 0.70:
            shapes.append("open")
        elif rms / peak > 0.35:
            shapes.append("round")
        else:
            shapes.append("closed")
    return shapes

def _silent_wav(path: Path, seconds: float) -> Path:
    rate = 24000
    frames = max(1, int(round(rate * max(seconds, 1.0 / rate))))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * frames)
    return path


def _fit_wav(source: Path, dest: Path, seconds: float, start: float = 0.0) -> Path:
    """Normalize scene audio to mono 24 kHz and the rendered scene duration."""
    length = max(seconds, 1.0 / 24000)
    fitted = subprocess.run(
        [
            _ffmpeg(),
            "-y",
            "-i",
            str(source),
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "pcm_s16le",
            "-af",
            f"apad,atrim={start:.6f}:{start + length:.6f},asetpts=PTS-STARTPTS",
            str(dest),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if fitted.returncode != 0 or not dest.is_file():
        raise MovieRenderError("AUDIO_FIT_FAILED", "Scene audio could not be matched to the rendered duration.")
    return dest


def _scene_audio(scene: dict[str, Any], work: Path, seconds: float, start: float = 0.0) -> Path:
    """Mix one shot. start is how far into its storyboard scene the shot begins."""
    raw = work / f"scene-{scene.get('index') or 0}-raw.wav"
    output = work / f"scene-{scene.get('index') or 0}.wav"
    dialogue = Path(str(scene.get("dialogue_path") or ""))
    soundtrack = Path(str(scene.get("soundtrack_path") or ""))
    sfx = Path(str(scene.get("sfx_path") or ""))
    if (str(scene.get("dialogue") or "").strip() or scene.get("voice_id")) and not dialogue.is_file():
        raise MovieRenderError("DIALOGUE_AUDIO_REQUIRED", "Assign an actual dialogue recording to every speaking scene before validation.")
    for identity_key, path, label in (("soundtrack_id", soundtrack, "soundtrack"), ("sfx_id", sfx, "sound effect")):
        if scene.get(identity_key) and not path.is_file():
            raise MovieRenderError("ASSIGNED_AUDIO_MISSING", f"The assigned {label} file is missing.")
    # Normalize and pad each stem before mixing so an utterance's shorter
    # duration cannot truncate a later scene sound effect.
    dialogue_wav = _fit_wav(dialogue, work / f"voice-{scene.get('index') or 0}.wav", seconds) if dialogue.is_file() else None
    soundtrack_path = _fit_wav(soundtrack, work / f"bed-{scene.get('index') or 0}.wav", seconds, start) if soundtrack.is_file() else None
    sfx_path = _fit_wav(sfx, work / f"effect-{scene.get('index') or 0}.wav", seconds, start) if sfx.is_file() else None
    if dialogue_wav or soundtrack_path:
        mix_scene_audio(
            dialogue_wav=dialogue_wav,
            soundtrack_path=soundtrack_path,
            sfx_path=sfx_path,
            output_wav=raw,
        )
    elif sfx_path:
        silent = _silent_wav(work / f"scene-{scene.get('index') or 0}-silence.wav", seconds)
        mix_scene_audio(
            dialogue_wav=silent,
            soundtrack_path=None,
            sfx_path=sfx_path,
            output_wav=raw,
        )
    else:
        _silent_wav(raw, seconds)
    return _fit_wav(raw, output, seconds)


def encode_imported_movie(
    plan: dict[str, Any],
    output: Path,
    *,
    width: int = 960,
    height: int = 540,
    fps: int = FPS,
    max_seconds: float = 24.0,
) -> dict[str, Any]:
    """Encode a local validation MP4 from an imported-character render plan."""
    scenes = list(plan.get("scenes") or [])
    if not scenes:
        raise MovieRenderError("SCENE_REQUIRED", "Import and assign a storyboard scene before encoding.")
    if plan.get("preset_substituted"):
        raise MovieRenderError("PRESET_REFUSED", "Movie Studio encodes imported Character Library assets only.")
    if fps <= 0 or not math.isfinite(max_seconds) or max_seconds <= 0:
        raise MovieRenderError("DURATION_INVALID", "Validation duration and frame rate must be positive.")
    full_dialogue = plan.get("full_dialogue_validation") is True
    frame_limit = int(math.floor(min(max_seconds, 90.0 if full_dialogue else 24.0) * fps + 1e-9))
    if frame_limit < 1:
        raise MovieRenderError("DURATION_INVALID", "Validation duration is shorter than one video frame.")
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise MovieRenderError("EXPORT_EXISTS", "Validation exports are immutable; use a new output path.")
    work = Path(tempfile.mkdtemp(prefix="movie-studio-encode-"))
    staged = None
    frame_dir = work / "frames"
    frame_dir.mkdir()
    try:
        frame_index = 0
        previous_tail: Image.Image | None = None
        audio_parts: list[Path] = []
        encoded_seconds = 0.0
        audio_scene: Any = None
        scene_start = 0.0
        drawn = 0
        timed_dialogue_scenes = 0
        truncated = False
        for scene in scenes:
            remaining = frame_limit - frame_index
            if remaining <= 0:
                truncated = True
                break
            seconds = float(scene.get("duration_seconds") or 4)
            if not math.isfinite(seconds) or seconds <= 0:
                raise MovieRenderError("DURATION_INVALID", "Each validation scene needs a positive duration.")
            segments = scene.get("segments") if isinstance(scene.get("segments"), list) else []
            segment_count = max(1, len(segments))
            intended_frames = max(1, int(math.ceil(seconds * fps - 1e-9)))
            if intended_frames < segment_count:
                raise MovieRenderError("SEGMENT_DURATION_REQUIRED", "Increase scene duration or reduce the cast; all cast segments cannot fit within the validation limit.")
            if remaining < segment_count:
                if frame_index > 0:
                    truncated = True
                    break
                raise MovieRenderError("SEGMENT_DURATION_REQUIRED", "Increase scene duration or reduce the cast; all cast segments cannot fit within the validation limit.")
            count = min(intended_frames, remaining)
            if count < segment_count:
                raise MovieRenderError("SEGMENT_DURATION_REQUIRED", "Increase scene duration or reduce the cast; all cast segments cannot fit within the validation limit.")
            truncated = truncated or count < intended_frames
            seconds = count / float(fps)
            voice = Path(str(scene.get("dialogue_path") or ""))
            dialogue = str(scene.get("dialogue") or "").strip()
            speaker = str(scene.get("speaker_id") or "")
            declared_speakers = list(scene.get("dialogue_speaker_ids") or [])
            if declared_speakers and (not speaker or any(value != speaker for value in declared_speakers)):
                raise MovieRenderError("DIALOGUE_SPEAKER_MISMATCH", "Assign every line to its visible speaker; split multi-speaker dialogue into separately timed scenes.")
            if dialogue or declared_speakers or scene.get("voice_id") or voice.is_file():
                if scene.get("voice_speaker_matches") is False:
                    raise MovieRenderError("DIALOGUE_VOICE_MISMATCH", "The voice recording belongs to a different Character Library entry.")
                if not voice.is_file():
                    raise MovieRenderError("DIALOGUE_AUDIO_REQUIRED", "Assign an actual dialogue recording to every speaking scene before validation.")
                offscreen = full_dialogue and scene.get("offscreen_dialogue") is True and not speaker and not declared_speakers
                if not offscreen and (not speaker or not any(str(row.get("id") or "") == speaker for row in scene.get("cast") or [])):
                    raise MovieRenderError("DIALOGUE_SPEAKER_REQUIRED", "Assign the dialogue recording to its speaker in the scene.")
                if not offscreen and segments and len(segments) > 1 and any(speaker not in segment for segment in segments):
                    raise MovieRenderError("DIALOGUE_SEGMENT_REQUIRED", "A speaking character must remain visible throughout the timed dialogue scene.")
                try:
                    visemes = voice_activity_visemes(voice, work, frames=count, fps=fps)
                except MovieRenderError as exc:
                    if exc.code != "DIALOGUE_TOO_LONG" or count >= intended_frames:
                        raise
                    voice_activity_visemes(voice, work, frames=intended_frames, fps=fps)
                    if frame_index > 0:
                        truncated = True
                        break
                    raise
                timed_dialogue_scenes += 1
            else:
                visemes = ["rest"] * count
            # Validate and prepare audio before committing any rendered frames.
            # Lines of one scene share its soundtrack and effect, so those continue instead of restarting.
            source_scene = scene.get("source_scene")
            if source_scene is None or source_scene != audio_scene:
                audio_scene, scene_start = source_scene, encoded_seconds
            audio_part = _scene_audio(scene, work, seconds, float(scene.get("_long_audio_offset", encoded_seconds - scene_start)))
            drawn_ids: set[str] = set()
            transition = str(scene.get("transition") or "fade").strip().lower()
            fading = previous_tail is not None and transition in {"fade", "dissolve", "crossfade"}
            fade = min(4, count) if fading else 0
            fade_from = previous_tail
            for local in range(count):
                segment_index = min(segment_count - 1, int(local * segment_count / count))
                viseme = visemes[local]
                frame = render_imported_frame(
                    scene,
                    width=width,
                    height=height,
                    frame_index=int(plan.get("_long_frame_offset", 0)) + frame_index + local,
                    viseme=viseme,
                    blink=(int(plan.get("_long_frame_offset", 0)) + frame_index + local) % 28 == 0,
                    segment_index=segment_index,
                    scene_progress=local / max(1, count - 1),
                    fps=fps,
                )
                if local < fade:
                    frame = Image.blend(fade_from, frame, (local + 1) / float(fade + 1))
                # Written as drawn: a long scene held in memory can exhaust a small server.
                frame.save(frame_dir / f"frame-{frame_index + local:04d}.png", compress_level=1)
                previous_tail = frame
                if segments:
                    drawn_ids.update(str(value) for value in segments[segment_index])
                else:
                    drawn_ids.update(str(row.get("id") or "") for row in scene.get("cast") or [])
            drawn = max(drawn, len([value for value in drawn_ids if value]))
            frame_index += count
            audio_parts.append(audio_part)
            encoded_seconds += count / float(fps)

        if full_dialogue and (truncated or len(audio_parts) != len(scenes)):
            raise MovieRenderError("DIALOGUE_LIMIT", "Full dialogue validation did not fit; no partial movie was saved.")
        if frame_index <= 0:
            raise MovieRenderError("ENCODE_FAILED", "No imported frames were rendered.")
        audio = work / "mix.wav"
        if len(audio_parts) == 1:
            shutil.copyfile(audio_parts[0], audio)
        else:
            concat = work / "audio.txt"
            concat.write_text("".join(f"file '{part}'\n" for part in audio_parts), encoding="utf-8")
            joined = subprocess.run(
                [
                    _ffmpeg(),
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(concat),
                    "-ac",
                    "1",
                    "-ar",
                    "24000",
                    "-c:a",
                    "pcm_s16le",
                    str(audio),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if joined.returncode != 0 or not audio.is_file():
                raise MovieRenderError("AUDIO_CONCAT_FAILED", "Scene audio could not be sequenced.")
        # Long-form assembly consumes PCM directly rather than joining AAC priming gaps.
        # This path is supplied only by the internal segmented encoder.
        if plan.get("_long_audio_output"):
            _fit_wav(audio, Path(plan["_long_audio_output"]), encoded_seconds)
        # Stage on the output filesystem, then publish without overwriting.
        with tempfile.NamedTemporaryFile(prefix=".movie-validation-", suffix=".mp4", dir=output.parent, delete=False) as handle:
            staged = Path(handle.name)
        command = [
            _ffmpeg(),
            "-y",
            "-framerate",
            str(fps),
            "-i",
            str(frame_dir / "frame-%04d.png"),
            "-i",
            str(audio),
            "-filter_complex",
            "[1:a]apad[a]",
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-t",
            f"{encoded_seconds:.3f}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(staged),
        ]
        rendered = subprocess.run(command, check=False, capture_output=True, text=True, timeout=180)
        if rendered.returncode != 0 or not staged.is_file() or staged.stat().st_size < 1024:
            raise MovieRenderError("ENCODE_FAILED", "Imported movie could not be encoded.")
        try:
            os.link(staged, output)
        except FileExistsError as exc:
            raise MovieRenderError("EXPORT_EXISTS", "Validation exports are immutable; use a new output path.") from exc
        return {
            "output": str(output),
            "fps": fps,
            "frame_count": frame_index,
            "scene_count": len(audio_parts),
            "duration_seconds": encoded_seconds,
            "character_count": drawn,
            "timed_dialogue_scenes": timed_dialogue_scenes,
            "audio_timing": "waveform_activity" if timed_dialogue_scenes else "no_dialogue",
            "phoneme_aligned_lip_sync": False,
            "truncated": truncated,
            "planned_scene_count": len(scenes),
            "preset_substituted": False,
            "paid_provider_charges": False,
            "release_stop": True,
            "production_allowed": False,
            "validation_only": True,
            "photoreal_image_to_video": False,
            "photoreal_lip_sync": False,
        }
    except SoundtrackError as exc:
        raise MovieRenderError("AUDIO_MIX_FAILED", "Assigned audio could not be mixed.") from exc
    except subprocess.TimeoutExpired as exc:
        raise MovieRenderError("VALIDATION_TIMEOUT", "Local validation exceeded its processing time limit.") from exc
    finally:
        release_sprite_cache()
        if staged is not None:
            staged.unlink(missing_ok=True)
        shutil.rmtree(work, ignore_errors=True)

