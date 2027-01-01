"""Connect Director storyboards to Movie Studio animation, dialogue, and rendering.

Director preview uses the articulated imported-character engine whenever original
character images are in the session library. Magical Forest Adventure records
stay frozen; this bridge does not clone, rewrite, or publish that project.
Release STOP stays active.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.flags import RELEASE_STOP_ACTIVE
from app.core.nova.creative_studio.movie_encode import encode_imported_movie
from app.core.nova.creative_studio.movie_render import MovieRenderError, render_imported_frame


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
    rows = []
    for index, role in enumerate(("character", "presenter", "product")):
        path = bundle.get(role)
        if path is None or not Path(path).is_file():
            continue
        rows.append(
            {
                "id": f"dir-{role}-{index}",
                "name": str(role).title(),
                "image_path": str(path),
                "source": "imported_character_library",
                "role": "main" if index == 0 else "supporting",
                "production_role": "main" if index == 0 else "supporting",
                "relative_height": 1.0,
                "rig": {},
            }
        )
    extras = bundle.get("characters") if isinstance(bundle.get("characters"), list) else []
    for index, path in enumerate(extras):
        if path is None or not Path(path).is_file():
            continue
        rows.append(
            {
                "id": f"dir-extra-{index}",
                "name": f"Cast {index + 1}",
                "image_path": str(path),
                "source": "imported_character_library",
                "role": "supporting",
                "production_role": "supporting",
                "relative_height": 1.0,
                "rig": {},
            }
        )
    return rows


def session_has_imported_characters(session: dict[str, Any]) -> bool:
    try:
        return len(_library_images(session)) >= 1
    except Exception:
        return False


def build_director_movie_plan(session: dict[str, Any]) -> dict[str, Any]:
    from app.core.nova.creative_studio.director_library import imported_bundle

    cast = _library_images(session)
    if not cast:
        raise MovieRenderError("CAST_REQUIRED", "Director movie rendering needs imported character images.")
    plan_scenes = list((session.get("plan") or {}).get("scenes") or [])
    bundle = imported_bundle(session)
    narration = bundle.get("narration")
    soundtrack = bundle.get("soundtrack")
    background = bundle.get("background")
    scenes = []
    source = plan_scenes or [{"index": 1, "heading": "Director scene", "dialogue": "", "duration_seconds": 4}]
    for index, scene in enumerate(source, 1):
        dialogue = str(scene.get("dialogue") or scene.get("description") or "").strip()
        speaker = cast[index % len(cast) - 1]
        scenes.append(
            {
                "index": int(scene.get("index") or index),
                "heading": str(scene.get("heading") or f"Scene {index}"),
                "cast": cast,
                "speaker_id": speaker["id"] if dialogue else "",
                "dialogue": dialogue,
                "dialogue_path": str(narration) if narration and dialogue else "",
                "soundtrack_path": str(soundtrack) if soundtrack else "",
                "environment_path": str(background) if background else "",
                "duration_seconds": float(scene.get("duration_seconds") or 4),
                "camera": str(scene.get("camera") or "static"),
                "transition": "fade",
                "movement": {"gesture": "walk" if index == 1 else "explain"},
                "interaction_enabled": len(cast) >= 2,
                "interaction": "characters turn toward the speaker",
            }
        )
    return {"preset_substituted": False, "scenes": scenes, "director_tools": director_movie_tools()}


def render_director_imported_movie(session: dict[str, Any], work: Path, *, width: int = 960, height: int = 540) -> dict[str, Any]:
    plan = build_director_movie_plan(session)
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
