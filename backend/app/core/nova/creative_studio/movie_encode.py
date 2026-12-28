"""Owner-only local Movie Studio encoding from imported Character Library frames.

This path sequences scenes, applies transitions and camera motion, mixes local
audio, and writes an MP4. It does not lift Release STOP, publish, or substitute
preset characters.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

from PIL import Image

from app.core.nova.creative_studio.movie_render import MovieRenderError, mix_scene_audio, render_imported_frame
from app.core.nova.creative_studio.soundtrack import _ffmpeg

FPS = 12
VISEMES = ("rest", "closed", "narrow", "open", "round", "wide")


def viseme_for_frame(dialogue: str, frame_index: int, *, speaking: bool) -> str:
    if not speaking or not str(dialogue or "").strip():
        return "rest"
    letters = [char.lower() for char in dialogue if char.isalpha()]
    if not letters:
        return "rest"
    letter = letters[frame_index % len(letters)]
    if letter in {"a", "e"}:
        return "open"
    if letter in {"o", "u"}:
        return "round"
    if letter in {"m", "b", "p"}:
        return "closed"
    if letter in {"f", "v"}:
        return "narrow"
    return "wide" if frame_index % 3 == 0 else "narrow"


def _silent_wav(path: Path, seconds: float) -> Path:
    rate = 24000
    frames = max(1, int(round(rate * max(seconds, 1.0 / rate))))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * frames)
    return path


def _fit_wav(source: Path, dest: Path, seconds: float) -> Path:
    """Normalize scene audio to mono 24 kHz and the rendered scene duration."""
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
            f"apad,atrim=0:{max(seconds, 1.0 / 24000):.6f}",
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


def _scene_audio(scene: dict[str, Any], work: Path, seconds: float) -> Path:
    raw = work / f"scene-{scene.get('index') or 0}-raw.wav"
    output = work / f"scene-{scene.get('index') or 0}.wav"
    dialogue = Path(str(scene.get("dialogue_path") or ""))
    soundtrack = Path(str(scene.get("soundtrack_path") or ""))
    sfx = Path(str(scene.get("sfx_path") or ""))
    dialogue_wav = dialogue if dialogue.is_file() else None
    soundtrack_path = soundtrack if soundtrack.is_file() else None
    sfx_path = sfx if sfx.is_file() else None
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
    output.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="movie-studio-encode-"))
    frame_dir = work / "frames"
    frame_dir.mkdir()
    try:
        frame_index = 0
        previous_tail: Image.Image | None = None
        audio_parts: list[Path] = []
        encoded_seconds = 0.0
        drawn = 0
        for scene in scenes:
            if encoded_seconds >= max_seconds:
                break
            remaining = max_seconds - encoded_seconds
            seconds = min(float(scene.get("duration_seconds") or 4), remaining)
            if seconds <= 0:
                break
            segments = scene.get("segments") if isinstance(scene.get("segments"), list) else []
            segment_count = max(1, len(segments))
            count = max(segment_count, int(round(seconds * fps)))
            max_frames = max(1, int(remaining * fps))
            if max_frames < segment_count:
                count = segment_count
            else:
                count = min(count, max_frames)
            seconds = count / float(fps)
            dialogue = str(scene.get("dialogue") or "")
            speaker = str(scene.get("speaker_id") or "")
            scene_frames: list[Image.Image] = []
            drawn_ids: set[str] = set()
            for local in range(count):
                segment_index = min(segment_count - 1, int(local * segment_count / count))
                viseme = viseme_for_frame(dialogue, local, speaking=bool(speaker or dialogue))
                frame = render_imported_frame(
                    scene,
                    width=width,
                    height=height,
                    frame_index=frame_index + local,
                    viseme=viseme,
                    blink=(frame_index + local) % 28 == 0,
                    segment_index=segment_index,
                )
                scene_frames.append(frame)
                if segments:
                    drawn_ids.update(str(value) for value in segments[segment_index])
                else:
                    drawn_ids.update(str(row.get("id") or "") for row in scene.get("cast") or [])
            drawn = max(drawn, len([value for value in drawn_ids if value]))
            transition = str(scene.get("transition") or "fade").strip().lower()
            if previous_tail is not None and transition in {"fade", "dissolve", "crossfade"}:
                fade = min(4, len(scene_frames))
                for offset in range(fade):
                    progress = (offset + 1) / float(fade + 1)
                    scene_frames[offset] = Image.blend(previous_tail, scene_frames[offset], progress)
            for frame in scene_frames:
                frame.save(frame_dir / f"frame-{frame_index:04d}.png")
                frame_index += 1
            previous_tail = scene_frames[-1]
            audio_parts.append(_scene_audio(scene, work, len(scene_frames) / float(fps)))
            encoded_seconds += len(scene_frames) / float(fps)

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
            str(output),
        ]
        rendered = subprocess.run(command, check=False, capture_output=True, text=True, timeout=180)
        if rendered.returncode != 0 or not output.is_file() or output.stat().st_size < 1024:
            raise MovieRenderError("ENCODE_FAILED", "Imported movie could not be encoded.")
        return {
            "output": str(output),
            "fps": fps,
            "frame_count": frame_index,
            "scene_count": len(audio_parts),
            "duration_seconds": encoded_seconds,
            "character_count": drawn,
            "preset_substituted": False,
            "paid_provider_charges": False,
            "release_stop": True,
            "production_allowed": False,
            "validation_only": True,
            "photoreal_image_to_video": False,
            "photoreal_lip_sync": False,
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)
