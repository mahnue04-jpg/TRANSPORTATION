"""Bounded long-form owner export. Never publishes or fills missing story/voices."""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.movie_encode import FPS, encode_imported_movie
from app.core.nova.creative_studio.movie_render import MovieRenderError
from app.core.nova.creative_studio.soundtrack import _ffmpeg

MAX_SECONDS = 1800
CHUNK_SECONDS = 60


def plan_chunks(plan: dict[str, Any], *, fps: int = FPS, chunk_seconds: int = CHUNK_SECONDS):
    """Preserve complete recorded lines and the source-scene audio clock."""
    if fps <= 0 or not 1 <= chunk_seconds <= 90 or plan.get("preset_substituted"):
        raise MovieRenderError("DURATION_INVALID", "Invalid long-form render configuration.")
    chunks, current = [], []
    frames = available = 0
    source = None
    scene_frames = 0
    limit = chunk_seconds * fps
    scenes = plan.get("scenes") or []
    for shot in scenes:
        seconds = float(shot.get("duration_seconds") or 0)
        if not math.isfinite(seconds) or seconds <= 0:
            raise MovieRenderError("DURATION_INVALID", "Every long-form shot needs a positive duration.")
        count = max(1, math.ceil(seconds * fps - 1e-9))
        if count > limit:
            raise MovieRenderError("SHOT_TOO_LONG", "Split long scenes into shots of at most 60 seconds; no dialogue or action will be silently truncated.")
        if frames + count > MAX_SECONDS * fps:
            raise MovieRenderError("DURATION_INVALID", "Owner long-form export is limited to 30 minutes.")
        key = shot.get("source_scene")
        if key is None or key != source:
            source, scene_frames = key, 0
        if current and available + count > limit:
            chunks.append(current)
            current, available = [], 0
        current.append({**shot, "_long_audio_offset": scene_frames / fps})
        scene_frames += count
        frames += count
        available += count
    if current:
        chunks.append(current)
    if not chunks:
        raise MovieRenderError("SCENE_REQUIRED", "An imported storyboard is required.")
    return chunks, frames


def encode_segmented_movie(plan: dict[str, Any], output: Path, *, width: int = 960,
                           height: int = 540, fps: int = FPS) -> dict[str, Any]:
    """Render one bounded batch at a time; atomically publish only a complete MP4."""
    chunks, frames = plan_chunks(plan, fps=fps)
    if output.exists():
        raise MovieRenderError("EXPORT_EXISTS", "Exports are immutable.")
    output.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".movie-long-", dir=output.parent))
    results = []
    elapsed = 0
    try:
        for index, chunk in enumerate(chunks):
            member = work / f"chunk-{index:04d}.mp4"
            # A full-dialogue batch must never report truncated success.
            result = encode_imported_movie(
                {**plan, "scenes": chunk, "full_dialogue_validation": True,
                 "_long_frame_offset": elapsed, "_long_audio_output": str(work / f"chunk-{index:04d}.wav")},
                member, width=width, height=height, fps=fps, max_seconds=CHUNK_SECONDS,
            )
            if result["truncated"] or result["scene_count"] != len(chunk):
                raise MovieRenderError("ENCODE_INCOMPLETE", "A batch did not contain all planned shots.")
            elapsed += result["frame_count"]
            results.append(result)
        if elapsed != frames:
            raise MovieRenderError("ENCODE_INCOMPLETE", "Rendered frame count differs from the planned movie.")
        manifest = work / "chunks.txt"
        manifest.write_text("".join(f"file 'chunk-{i:04d}.mp4'\nduration {r['frame_count']/fps:.9f}\n" for i,r in enumerate(results)), encoding="utf-8")
        audio_manifest = work / "audio.txt"
        audio_manifest.write_text("".join(f"file 'chunk-{i:04d}.wav'\n" for i in range(len(chunks))), encoding="utf-8")
        staged = work / "complete.mp4"
        # Video stream-copy avoids rendering twice. Join the PCM stems and encode
        # AAC once; explicit chunk durations preserve the global frame clock.
        # Frame verification refuses partial assembly.
        command = [_ffmpeg(), "-y", "-f", "concat", "-safe", "1", "-i", str(manifest),
                   "-f", "concat", "-safe", "1", "-i", str(audio_manifest),
                   "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                   "-af", "apad", "-t", f"{frames/fps:.9f}",
                   "-movflags", "+faststart", str(staged)]
        joined = subprocess.run(command, capture_output=True, text=True, timeout=300)
        if joined.returncode or not staged.is_file() or staged.stat().st_size < 1024:
            raise MovieRenderError("ENCODE_FAILED", "Long-form MP4 assembly failed.")
        probe = subprocess.run([_ffmpeg(), "-v", "error", "-i", str(staged),
                                "-map", "0:v:0", "-c", "copy", "-f", "framecrc", "-"],
                               capture_output=True, text=True, timeout=120)
        actual_frames = sum(1 for line in probe.stdout.splitlines() if line and not line.startswith("#"))
        if probe.returncode or actual_frames != frames:
            raise MovieRenderError("ENCODE_INCOMPLETE", "Assembled MP4 did not retain every planned video frame.")
        try:
            os.link(staged, output)
        except FileExistsError as exc:
            raise MovieRenderError("EXPORT_EXISTS", "Exports are immutable.") from exc
        return {**results[0], "output": str(output), "frame_count": frames,
                "duration_seconds": frames / fps, "scene_count": sum(r["scene_count"] for r in results),
                "planned_scene_count": len(plan["scenes"]), "character_count": max(r["character_count"] for r in results),
                "timed_dialogue_scenes": sum(r["timed_dialogue_scenes"] for r in results),
                "audio_timing": "waveform_activity" if any(r["timed_dialogue_scenes"] for r in results) else "no_dialogue",
                "chunk_count": len(chunks), "truncated": False, "release_stop": True,
                "production_allowed": False, "validation_only": True}
    except subprocess.TimeoutExpired as exc:
        raise MovieRenderError("VALIDATION_TIMEOUT", "Long-form assembly exceeded its bounded processing time.") from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)
