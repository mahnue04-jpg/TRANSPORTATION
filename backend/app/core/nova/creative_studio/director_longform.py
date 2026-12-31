"""Generic long-form adapter for isolated synthetic fixtures.

Segmented encode, per-chapter checkpoint, codec normalize, ordered join,
checksums, resume without redoing successful work. Never touches Magical
Forest Adventure. A planned 30-minute timeline is not itself an MP4.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.director_media import (
    DirectorMediaError,
    SEAM_REPAIR_VERSION,
    concat_videos,
    repair_chapter_open_seams,
    sha256_file,
    write_srt,
)
from app.core.nova.creative_studio.director_motion import (
    assemble_talking_clip,
    attributed_dialogue,
    timed_speech_cues,
)
from app.core.nova.creative_studio.director_protect import assert_fixture_is_original, assert_not_protected

CAPTION_SCHEMA = "spoken_attributed_v1"
CHAPTER_PALETTES = (
    ((34, 74, 92), (120, 84, 48)),
    ((48, 92, 74), (92, 64, 40)),
    ((72, 48, 88), (40, 56, 80)),
    ((88, 60, 40), (40, 72, 88)),
    ((40, 60, 48), (88, 72, 40)),
    ((56, 40, 72), (72, 88, 48)),
)


def _character_fingerprint(characters: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    rows = []
    for row in characters or []:
        item = row or {}
        color = item.get("color")
        if isinstance(color, tuple):
            color = list(color)
        rows.append({"name": str(item.get("name") or ""), "color": color})
    return rows


def longform_manifest_path(work: Path) -> Path:
    return work / "longform-manifest.json"


def load_manifest(work: Path) -> dict[str, Any]:
    path = longform_manifest_path(work)
    if not path.is_file():
        return {
            "schema": "amicor_director_longform_v1",
            "chapters": [],
            "joined": None,
            "status": "planned",
        }
    return json.loads(path.read_text(encoding="utf-8"))


def save_manifest(work: Path, manifest: dict[str, Any]) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    path = longform_manifest_path(work)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)
    return path


def chapter_spoken_cues(
    spec: dict[str, Any],
    seconds: float,
    characters: list[dict[str, Any]] | None,
) -> tuple[list[str], list[tuple[float, float, str]]]:
    """SRT, burned captions, and local speech share the same attributed lines."""
    cast = list(characters or [{"name": "Wren Solace", "color": (200, 148, 84)}])
    names = [str(row.get("name") or "").strip() for row in cast if str(row.get("name") or "").strip()]
    first = names[0] if names else "Wren Solace"
    second = names[1] if len(names) > 1 else first
    first_given = first.split()[0]
    second_given = second.split()[0]
    dialogue = attributed_dialogue(
        [
            f"{first}: {spec['heading']}. {first_given} traces the lantern map.",
            f"{second}: {second_given} counts the next harbor mark aloud.",
        ],
        cast,
    )
    timed = timed_speech_cues([], dialogue, seconds, characters=cast)
    return dialogue, timed


def plan_chapters(
    *,
    title: str,
    total_seconds: float,
    chapter_count: int = 6,
    width: int = 960,
    height: int = 540,
) -> list[dict[str, Any]]:
    assert_fixture_is_original(title)
    assert_not_protected(title=title, operation="longform_plan")
    count = max(1, int(chapter_count))
    each = float(total_seconds) / count
    chapters = []
    for index in range(count):
        chapters.append(
            {
                "index": index + 1,
                "id": f"chapter-{index + 1:02d}",
                "heading": f"Chapter {index + 1}",
                "title": f"{title} — Chapter {index + 1}",
                "duration_seconds": each,
                "width": width,
                "height": height,
                "status": "planned",
            }
        )
    return chapters


def render_or_resume_longform(
    work: Path,
    *,
    title: str,
    total_seconds: float,
    chapter_count: int = 6,
    width: int = 960,
    height: int = 540,
    characters: list[dict[str, Any]] | None = None,
    resume: bool = True,
    imported_still: Path | None = None,
    imported_audio: Path | None = None,
    imported_footage: Path | None = None,
    imported_narration: Path | None = None,
    imported_background: Path | None = None,
    imported_characters: list[Path] | None = None,
    character_rig: Path | None = None,
    quality_class: str = "draft_placeholder",
) -> dict[str, Any]:
    assert_fixture_is_original(title, json_safe(characters))
    assert_not_protected(title=title, extra_text=json_safe(characters), operation="longform_render")
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    plan_key = {
        "title": title,
        "total_seconds": round(float(total_seconds), 3),
        "chapter_count": int(chapter_count),
        "width": int(width),
        "height": int(height),
        "characters": _character_fingerprint(characters),
        "caption_schema": CAPTION_SCHEMA,
    }
    manifest = load_manifest(work) if resume else {
        "schema": "amicor_director_longform_v1",
        "chapters": [],
        "joined": None,
        "status": "planned",
    }
    same_plan = bool(resume and manifest.get("plan_key") == plan_key)
    if not same_plan:
        manifest["joined"] = None
        manifest["chapters"] = []
        manifest["plan_key"] = plan_key
        manifest["status"] = "planned"
        if resume:
            save_manifest(work, manifest)
    planned = plan_chapters(
        title=title,
        total_seconds=total_seconds,
        chapter_count=chapter_count,
        width=width,
        height=height,
    )
    existing = {row.get("id"): row for row in manifest.get("chapters") or []} if same_plan else {}
    chapters_out: list[dict[str, Any]] = []
    for spec in planned:
        previous = existing.get(spec["id"]) or {}
        chapter_dir = work / spec["id"]
        video_path = chapter_dir / f"{spec['id']}.mp4"
        if (
            same_plan
            and previous.get("status") == "verified"
            and video_path.is_file()
            and previous.get("sha256") == sha256_file(video_path)
            and abs(float(previous.get("duration_seconds") or 0) - float(spec["duration_seconds"])) <= 0.05
            and previous.get("title") == spec["title"]
            and previous.get("plan_key") == plan_key
        ):
            chapters_out.append(previous)
            continue
        chapter_dir.mkdir(parents=True, exist_ok=True)
        palette = CHAPTER_PALETTES[(spec["index"] - 1) % len(CHAPTER_PALETTES)]
        seconds = float(spec["duration_seconds"])
        cast = characters or [{"name": "Wren Solace", "color": (200, 148, 84)}]
        dialogue, timed = chapter_spoken_cues(spec, seconds, cast)
        write_srt(chapter_dir / f"{spec['id']}.srt", timed)
        if video_path.exists():
            video_path.unlink()
        encoded = assemble_talking_clip(
            work=chapter_dir / "encode",
            output=video_path,
            seconds=seconds,
            width=width,
            height=height,
            palette=palette,
            title=spec["title"],
            characters=cast,
            captions=timed,
            dialogue=dialogue,
            mood="warm" if spec["index"] % 2 else "bright",
            genre="cinematic",
            imported_still=imported_still,
            imported_audio=imported_audio,
            imported_footage=imported_footage,
            imported_narration=imported_narration,
            imported_background=imported_background,
            imported_characters=imported_characters,
            character_rig=character_rig,
            quality_class=quality_class,
        )
        if abs(float(encoded.get("duration_seconds") or 0) - spec["duration_seconds"]) > 2.0:
            raise DirectorMediaError(
                "SEGMENT_DURATION",
                f"{spec['id']} duration {encoded.get('duration_seconds')} was outside ±2s of {spec['duration_seconds']}.",
            )
        if not encoded.get("video") or not encoded.get("audio"):
            raise DirectorMediaError("SEGMENT_STREAMS", f"{spec['id']} is missing a video or audio stream.")
        verified = {
            **spec,
            "status": "verified",
            "path": str(video_path),
            "sha256": encoded["sha256"],
            "size_bytes": encoded["size_bytes"],
            "probe": encoded,
            "plan_key": plan_key,
        }
        chapters_out.append(verified)
        manifest["plan_key"] = plan_key
        manifest["chapters"] = chapters_out
        manifest["status"] = "rendering"
        save_manifest(work, manifest)

    joined_path = work / "longform-joined.mp4"
    joined_row = manifest.get("joined") or {}
    if (
        same_plan
        and joined_row.get("plan_key") == plan_key
        and Path(str(joined_row.get("path") or "")).is_file()
    ):
        joined_file = Path(joined_row["path"])
        joined_duration = float(joined_row.get("duration_seconds") or 0)
        checksum_ok = joined_row.get("sha256") == sha256_file(joined_file)
        repaired = int(joined_row.get("seam_repair") or 0) == SEAM_REPAIR_VERSION
        if checksum_ok and repaired and abs(joined_duration - float(total_seconds)) <= 2.0:
            return {"ok": True, "resumed": True, "manifest": manifest, "output": joined_row}
        joined_path = work / "longform-joined-resume.mp4"
    parts = [Path(row["path"]) for row in chapters_out]
    imported_join = imported_footage is not None or imported_still is not None
    joiner = repair_chapter_open_seams if len(parts) > 1 and not imported_join else concat_videos
    joined = joiner(parts, joined_path, work=work / "join", replace=True)
    duration = float(joined.get("duration_seconds") or 0.0)
    if abs(duration - float(total_seconds)) > 2.0:
        raise DirectorMediaError(
            "JOIN_DURATION",
            f"Joined duration {duration} was outside ±2s of planned {total_seconds}.",
        )
    manifest["plan_key"] = plan_key
    manifest["chapters"] = chapters_out
    manifest["joined"] = {
        "path": str(joined_path),
        "sha256": joined["sha256"],
        "size_bytes": joined["size_bytes"],
        "duration_seconds": duration,
        "probe": joined,
        "plan_key": plan_key,
        "seam_repair": SEAM_REPAIR_VERSION,
        "render_mode": (
            "imported_footage_composite"
            if imported_footage is not None
            else "imported_still_composite"
            if imported_still is not None
            else "segmented_puppet_keyframe_chapters"
        ),
        "genuine_photoreal_motion": False,
        "lip_sync": False,
    }
    manifest["status"] = "joined"
    save_manifest(work, manifest)
    return {"ok": True, "resumed": False, "manifest": manifest, "output": manifest["joined"]}


def cancel_longform(work: Path) -> dict[str, Any]:
    manifest = load_manifest(work)
    if not manifest:
        manifest = {"status": "cancelled", "chapters": []}
    manifest["status"] = "cancelled"
    save_manifest(work, manifest)
    return manifest


def json_safe(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value)
