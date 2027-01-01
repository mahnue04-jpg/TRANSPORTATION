"""Connect Director storyboards to Movie Studio animation, dialogue, and rendering.

Director preview uses the articulated imported-character engine only when a
character-role image is present and the session is not a footage movie.
Product stills, presenter plates, and imported footage stay on the existing
Director movie path. Magical Forest Adventure records stay frozen.
Release STOP stays active.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.flags import RELEASE_STOP_ACTIVE
from app.core.nova.creative_studio.movie_encode import encode_imported_movie
from app.core.nova.creative_studio.movie_render import MovieRenderError, render_imported_frame
from app.core.nova.creative_studio.soundtrack import _ffmpeg


def director_movie_tools() -> dict[str, Any]:
    return {
        "storyboard": "session.plan.scenes",
        "dialogue": "session.plan dialogue and library narration",
        "animation": "movie_articulation.pose_character",
        "rendering": "movie_encode.encode_imported_movie",
        "quality_gate": "movie_quality.assert_encoded_output_acceptable",
        "release_stop": RELEASE_STOP_ACTIVE,
        "paid_provider_charges": False,
    }


def _library_images(session: dict[str, Any]) -> list[dict[str, Any]]:
    from app.core.nova.creative_studio.director_library import imported_bundle

    bundle = imported_bundle(session)
    path = bundle.get("character")
    if path is None or not Path(path).is_file():
        return []
    return [
        {
            "id": "dir-character-0",
            "name": "Character",
            "image_path": str(path),
            "source": "imported_character_library",
            "role": "main",
            "production_role": "main",
            "relative_height": 1.0,
            "rig": {},
        }
    ]


def session_has_imported_characters(session: dict[str, Any]) -> bool:
    """Use articulated Movie Studio rendering only for character-role stills."""
    try:
        from app.core.nova.creative_studio.director_library import imported_bundle

        bundle = imported_bundle(session)
        if bundle.get("footage") is not None:
            return False
        return bool(_library_images(session))
    except Exception:
        return False


def _wav_seconds(path: Path) -> float:
    probed = subprocess.run(
        [_ffmpeg(), "-i", str(path), "-f", "null", "-"],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    for line in (probed.stderr or "").splitlines():
        if "Duration:" in line:
            stamp = line.split("Duration:", 1)[1].split(",", 1)[0].strip()
            hours, minutes, seconds = stamp.split(":")
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    return 0.0


def _slice_audio(source: Path, dest: Path, start: float, seconds: float) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    sliced = subprocess.run(
        [
            _ffmpeg(), "-y", "-ss", f"{max(0.0, start):.3f}", "-t", f"{max(0.1, seconds):.3f}",
            "-i", str(source), "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(dest),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if sliced.returncode != 0 or not dest.is_file():
        raise MovieRenderError("AUDIO_DECODE_FAILED", "Director narration could not be sliced to the scene clock.")
    return dest


def _audible_slice(source: Path, dest: Path, start: float, seconds: float, narration_seconds: float) -> Path | None:
    """Return a scene slice only when that clock window still contains speech."""
    from app.core.nova.creative_studio.movie_quality import SILENCE_PEAK, SILENCE_RMS, wav_levels

    if start >= max(0.0, narration_seconds) - 0.02:
        return None
    sliced = _slice_audio(source, dest, start, seconds)
    levels = wav_levels(sliced)
    if levels["duration_seconds"] < 0.05 or levels["peak"] < SILENCE_PEAK or levels["rms"] < SILENCE_RMS:
        return None
    return sliced


def _fit_dialogue_to_scene(source: Path, dest: Path, seconds: float) -> Path:
    """Keep local speech inside the scene clock so lip-sync validation can run."""
    from app.core.nova.creative_studio.movie_quality import wav_levels

    duration = wav_levels(source)["duration_seconds"]
    limit = max(1.0 / 24.0, float(seconds))
    if duration <= limit:
        return source
    tempo = duration / limit
    filters = []
    remaining = tempo
    while remaining > 2.0 + 1e-6:
        filters.append("atempo=2.0")
        remaining /= 2.0
    filters.append(f"atempo={max(0.5, remaining):.4f}")
    filters.append(f"atrim=0:{limit:.3f}")
    fitted = subprocess.run(
        [
            _ffmpeg(), "-y", "-i", str(source), "-ac", "1", "-ar", "24000",
            "-af", ",".join(filters), "-c:a", "pcm_s16le", str(dest),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if fitted.returncode != 0 or not dest.is_file():
        raise MovieRenderError("DIALOGUE_TOO_LONG", "Local dialogue could not be fitted to the scene clock.")
    return dest


def _local_dialogue_wav(text: str, dest: Path, seconds: float) -> Path:
    """Speak a scene line with local espeak-ng. Do not attach a silent slice."""
    import shutil

    binary = shutil.which("espeak-ng") or shutil.which("espeak")
    spoken = str(text or "").strip()
    if not binary or not spoken:
        raise MovieRenderError("DIALOGUE_AUDIO_REQUIRED", "Assign an actual dialogue recording to every speaking scene before validation.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = dest.with_name(dest.stem + "-raw.wav")
    spoken_run = subprocess.run(
        [binary, "-w", str(raw), "-s", "145", "-v", "en-us", spoken[:1800]],
        check=False,
        capture_output=True,
        text=True,
        timeout=40,
    )
    if spoken_run.returncode != 0 or not raw.is_file() or raw.stat().st_size < 44:
        raise MovieRenderError("DIALOGUE_AUDIO_REQUIRED", "Local dialogue synthesis failed. Silent dialogue is rejected.")
    return _fit_dialogue_to_scene(raw, dest, seconds)


def build_director_movie_plan(session: dict[str, Any], work: Path | None = None) -> dict[str, Any]:
    from app.core.nova.creative_studio.director_library import imported_bundle
    from app.core.nova.creative_studio.director_media import write_score_wav

    cast = _library_images(session)
    if not cast:
        raise MovieRenderError("CAST_REQUIRED", "Director movie rendering needs an imported character image.")
    plan_scenes = list((session.get("plan") or {}).get("scenes") or [])
    bundle = imported_bundle(session)
    narration = bundle.get("narration")
    soundtrack = bundle.get("soundtrack")
    background = bundle.get("background")
    source = plan_scenes or [{"index": 1, "heading": "Director scene", "dialogue": "", "duration_seconds": 4}]
    total = sum(float(scene.get("duration_seconds") or 4) for scene in source)
    work_dir = Path(work) if work is not None else Path("/tmp/director-movie-bridge")
    work_dir.mkdir(parents=True, exist_ok=True)
    if soundtrack is None and narration is None:
        score = work_dir / "director-local-score.wav"
        write_score_wav(score, seconds=max(2.0, total), mood="bright", genre="cinematic")
        soundtrack = score
    narration_seconds = _wav_seconds(Path(narration)) if narration is not None else 0.0
    scenes = []
    cursor = 0.0
    for index, scene in enumerate(source, 1):
        dialogue = str(scene.get("dialogue") or "").strip()
        seconds = float(scene.get("duration_seconds") or 4)
        speaker = cast[0]
        dialogue_path = ""
        scene_soundtrack = str(soundtrack) if soundtrack else ""
        if narration is not None:
            narration_path = Path(narration)
            if dialogue and narration_seconds <= min(24.5, seconds + 0.05) and index == 1 and len(source) == 1:
                dialogue_path = str(narration_path)
            elif dialogue:
                sliced = _audible_slice(
                    narration_path,
                    work_dir / f"narration-scene-{index}.wav",
                    cursor,
                    seconds,
                    narration_seconds,
                )
                dialogue_path = str(sliced) if sliced is not None else str(
                    _local_dialogue_wav(dialogue, work_dir / f"dialogue-scene-{index}.wav", seconds)
                )
            elif not scene_soundtrack:
                sliced = _audible_slice(
                    narration_path,
                    work_dir / f"narration-bed-{index}.wav",
                    cursor,
                    seconds,
                    narration_seconds,
                )
                if sliced is not None:
                    scene_soundtrack = str(sliced)
                else:
                    score = work_dir / f"director-scene-score-{index}.wav"
                    write_score_wav(score, seconds=max(2.0, seconds), mood="bright", genre="cinematic")
                    scene_soundtrack = str(score)
        scenes.append(
            {
                "index": int(scene.get("index") or index),
                "heading": str(scene.get("heading") or f"Scene {index}"),
                "cast": cast,
                "speaker_id": speaker["id"] if dialogue and dialogue_path else "",
                "dialogue": dialogue if dialogue_path else "",
                "dialogue_path": dialogue_path,
                "soundtrack_path": scene_soundtrack,
                "environment_path": str(background) if background else "",
                "duration_seconds": seconds,
                "camera": str(scene.get("camera") or "static"),
                "transition": "fade",
                "movement": {"gesture": "walk" if index == 1 else "explain"},
                "interaction_enabled": False,
                "interaction": "",
            }
        )
        cursor += seconds
    return {"preset_substituted": False, "scenes": scenes, "director_tools": director_movie_tools()}


def render_director_imported_movie(session: dict[str, Any], work: Path, *, width: int = 960, height: int = 540) -> dict[str, Any]:
    plan = build_director_movie_plan(session, work)
    output = work / "director-articulated-movie.mp4"
    if output.exists():
        output.unlink()
    encoded = encode_imported_movie(plan, output, width=width, height=height, max_seconds=24)
    encoded["director_tools"] = director_movie_tools()
    encoded["render_mode"] = "articulated_imported_movie"
    return encoded


def preview_director_articulated_frame(session: dict[str, Any], *, frame_index: int = 0) -> Any:
    plan = build_director_movie_plan(session)
    return render_imported_frame(plan["scenes"][0], width=640, height=360, frame_index=frame_index, viseme="open")
