"""Unified Movie Studio renderer for imported Character Library assets.

This path draws owner-imported images, rigs, environments, and audio. It does
not substitute preset cartoon characters, invent missing artwork, or start a
production render while Release STOP is active. It is not photoreal
image-to-video and not photoreal lip sync.
"""

from __future__ import annotations

import array
import json
import math
import subprocess
import sys
import wave
from contextlib import ExitStack
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageChops, ImageDraw, ImageOps

from app.core.nova.creative_studio.movie_capacity import (
    ARCHITECTURAL_CHARACTER_CEILING,
    ROLE_BANDS,
    ROLE_ORDER,
    normalize_production_kind,
    normalize_role,
    resource_budget,
    segment_cast,
)
from app.core.nova.creative_studio.movie_studio import names_match
from app.core.nova.creative_studio.soundtrack import _ffmpeg
from app.core.nova.creative_studio.talking_cartoon import PRESET_CHARACTERS

PathResolver = Callable[[str], Path | None]

PRESET_NAMES = {str(row["name"]).casefold() for row in PRESET_CHARACTERS.values()}
PRESET_IDS = {key.casefold() for key in PRESET_CHARACTERS}


class MovieRenderError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _number(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in {float("inf"), float("-inf")}:
        return default
    return number


def _rig_for(package: dict[str, Any], character: dict[str, Any]) -> dict[str, Any]:
    rig_id = str(character.get("rig_id") or "")
    for row in package.get("rigs") or []:
        if str(row.get("id") or "") == rig_id or names_match(str(row.get("name") or ""), str(character.get("name") or "")):
            manifest = row.get("manifest")
            return dict(manifest) if isinstance(manifest, dict) else {}
    return {}


def _named(rows: list[dict[str, Any]], item_id: str) -> dict[str, Any] | None:
    for row in rows:
        if str(row.get("id") or "") == item_id:
            return row
    return None


def _resolved(url: str, resolve_path: PathResolver | None) -> str:
    if not url or resolve_path is None:
        return ""
    path = resolve_path(url)
    if path is None or not path.is_file():
        return ""
    return str(path)


def _resolved_rig_parts(rig: dict[str, Any], resolve_path: PathResolver | None) -> list[dict[str, Any]]:
    """Resolve rig part images through the project media resolver only."""
    resolved: list[dict[str, Any]] = []
    for part in rig.get("parts") or []:
        if not isinstance(part, dict):
            continue
        item = dict(part)
        reference = str(part.get("image_url") or part.get("url") or part.get("image_path") or "")
        item["image_path"] = _resolved(reference, resolve_path)
        item["resolved"] = bool(item["image_path"])
        resolved.append(item)
    return resolved


def character_identity(package: dict[str, Any], character: dict[str, Any], resolve_path: PathResolver | None = None) -> dict[str, Any]:
    """Return the stable imported identity used by every scene."""
    name = str(character.get("name") or "").strip()
    rig = _rig_for(package, character)
    height = _number(character.get("relative_height"), _number(rig.get("relative_height"), 1.0))
    role = normalize_role(character.get("role") or rig.get("role") or "main")
    clothing = str(character.get("clothing") or rig.get("clothing") or rig.get("wardrobe") or "")
    if height <= 0:
        height = 1.0
    image_url = str(character.get("image_url") or "")
    face = rig.get("face") if isinstance(rig.get("face"), dict) else {}
    parts = _resolved_rig_parts(rig, resolve_path)
    if parts:
        rig = {**rig, "parts": parts}
    joints = rig.get("joints") if isinstance(rig.get("joints"), (dict, list)) else {}
    return {
        "id": str(character.get("id") or ""),
        "name": name,
        "image_asset_id": str(character.get("image_asset_id") or ""),
        "image_url": image_url,
        "image_path": _resolved(image_url, resolve_path),
        "relative_height": height,
        "role": role,
        "clothing": clothing,
        "appearance_asset_id": str(character.get("image_asset_id") or ""),
        "rig_id": str(character.get("rig_id") or ""),
        "voice_id": str(character.get("voice_id") or ""),
        "source": "imported_character_library",
        "substitute": False,
        "preset": False,
        "articulated": True,
        "facial_animation": True,
        "lip_sync": True,
        "rig": rig,
    }


def build_render_plan(
    package: dict[str, Any],
    *,
    resolve_path: PathResolver | None = None,
) -> dict[str, Any]:
    """Bind imported identities and files into a renderer plan. Does not render."""
    identities = {
        str(row.get("id") or ""): character_identity(package, row, resolve_path)
        for row in package.get("characters") or []
        if str(row.get("id") or "")
    }
    blockers: list[str] = []
    scenes: list[dict[str, Any]] = []
    for scene in package.get("scenes") or []:
        ids = [str(value) for value in (scene.get("character_ids") or []) if str(value)]
        if scene.get("character_id") and str(scene.get("character_id")) not in ids:
            ids.insert(0, str(scene.get("character_id")))
        budget = resource_budget(len(ids))
        if len(ids) > ARCHITECTURAL_CHARACTER_CEILING:
            blockers.append(f"Scene {scene.get('index')} assigns more than {ARCHITECTURAL_CHARACTER_CEILING} characters.")
        cast = []
        for slot, character_id in enumerate(ids[:ARCHITECTURAL_CHARACTER_CEILING]):
            identity = identities.get(character_id)
            if identity is None:
                blockers.append(f"Scene {scene.get('index')} references a character that is not in the Character Library.")
                continue
            if identity["name"].casefold() in PRESET_NAMES and not identity["image_asset_id"]:
                blockers.append(f"{identity['name']} has no imported artwork. A preset character was not substituted.")
            if not identity["image_asset_id"]:
                blockers.append(f"{identity['name']} has no imported Character Library image.")
            if resolve_path is not None and identity["image_url"] and not identity["image_path"]:
                blockers.append(f"{identity['name']} imported image file is missing.")
            cast.append({**identity, "slot": slot, "production_role": identity.get("role") or "main"})
        environment = _named(list(package.get("environments") or []), str(scene.get("environment_id") or ""))
        movement = _named(list(package.get("movements") or []), str(scene.get("movement_id") or ""))
        soundtrack = _named(list(package.get("soundtracks") or []), str(scene.get("soundtrack_id") or ""))
        sfx = _named(list(package.get("sfx") or []), str(scene.get("sfx_id") or ""))
        speaker = identities.get(str(scene.get("speaker_id") or ""))
        voice = _named(list(package.get("voices") or []), str(scene.get("voice_id") or ""))
        dialogue_speakers = [
            str(row.get("character_id") or "")
            for row in package.get("dialogue") or []
            if str(row.get("scene") or "") == str(scene.get("index") or "") and str(row.get("line") or "").strip()
        ]
        speaking = bool(str(scene.get("dialogue") or "").strip() or dialogue_speakers)
        if voice is None and not scene.get("voice_id") and speaking:
            voice = _named(list(package.get("voices") or []), str((speaker or {}).get("voice_id") or ""))
        env_url = str((environment or {}).get("image_url") or "")
        env_path = _resolved(env_url, resolve_path)
        foreground_url = str((environment or {}).get("foreground_url") or "")
        foreground_path = _resolved(foreground_url, resolve_path)
        if foreground_url and resolve_path is not None and not foreground_path:
            blockers.append(f"Scene {scene.get('index')} assigned foreground image is missing.")
        if str(scene.get("environment_id") or "") and resolve_path is not None and not env_path:
            blockers.append(f"Scene {scene.get('index')} assigned environment image is missing.")
        scenes.append(
            {
                "index": scene.get("index"),
                "heading": scene.get("heading") or "",
                "cast": cast,
                "character_ids": [row["id"] for row in cast],
                "character_names": [row["name"] for row in cast],
                "image_asset_ids": [row["image_asset_id"] for row in cast],
                "speaker_id": str(scene.get("speaker_id") or ""),
                "dialogue": str(scene.get("dialogue") or ""),
                "dialogue_speaker_ids": dialogue_speakers,
                "voice_speaker_matches": (
                    bool(speaker and voice and names_match(str(voice.get("name") or ""), str(speaker.get("name") or "")))
                    if voice else None
                ),
                "interaction": str(scene.get("interaction") or ""),
                "interaction_enabled": len(cast) >= 2 and bool(str(scene.get("interaction") or "").strip()),
                "environment_id": str(scene.get("environment_id") or ""),
                "environment_name": str((environment or {}).get("name") or ""),
                "environment_url": env_url,
                "environment_path": env_path,
                "foreground_url": foreground_url,
                "foreground_path": foreground_path,
                "movement": dict((movement or {}).get("manifest") or {}),
                "movement_name": str((movement or {}).get("name") or scene.get("movement") or ""),
                "camera": str(scene.get("camera") or ((movement or {}).get("manifest") or {}).get("camera") or "pan"),
                "duration_seconds": max(0.1, _number(scene.get("duration_seconds") or scene.get("duration"), 4.0)),
                "transition": str(scene.get("transition") or "fade"),
                "soundtrack_id": str(scene.get("soundtrack_id") or ""),
                "soundtrack_url": str((soundtrack or {}).get("url") or ""),
                "soundtrack_path": _resolved(str((soundtrack or {}).get("url") or ""), resolve_path),
                "sfx_id": str(scene.get("sfx_id") or ""),
                "sfx_url": str((sfx or {}).get("url") or ""),
                "sfx_path": _resolved(str((sfx or {}).get("url") or ""), resolve_path),
                "voice_id": str((voice or {}).get("id") or scene.get("voice_id") or ""),
                "dialogue_path": _resolved(str((voice or {}).get("url") or ""), resolve_path),
                "preset_substituted": False,
                "detail": budget["detail"],
                "segments": _segments_for_scene([row["id"] for row in cast], int(budget["safe_character_count"]), str(scene.get("speaker_id") or ""), speaking),
                "resource_budget": budget,
                "production_kind": normalize_production_kind(package.get("production_kind")),
                "needs_segmentation": bool(budget.get("needs_segmentation")),
            }
        )
    ready = (
        bool(scenes)
        and not blockers
        and all(scene["cast"] and all(row["image_asset_id"] for row in scene["cast"]) for scene in scenes)
        and all(not scene.get("environment_id") or scene.get("environment_path") or resolve_path is None for scene in scenes)
    )
    return {
        "engine": "creative_studio_v3_unified",
        "capacity": ARCHITECTURAL_CHARACTER_CEILING,
        "production_kind": normalize_production_kind(package.get("production_kind")),
        "resource_budget": resource_budget(max((len(scene.get("cast") or []) for scene in scenes), default=0)),
        "identities": list(identities.values()),
        "scenes": scenes,
        "dialogue": list(package.get("dialogue") or []),
        "ready": ready,
        "blockers": blockers,
        "preset_substituted": False,
        "render_started": False,
        "photoreal_image_to_video": False,
        "photoreal_lip_sync": False,
    }


def _open_rgba(path: str) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("RGBA")


def _source_sprite(character: dict[str, Any]) -> Image.Image:
    """Load the original artwork or isolate an explicitly selected pose.

    Crop and optional polygon coordinates are normalized. The polygon is local
    to the crop, not the reference sheet. Never guess a character's identity,
    remove a guessed background, or rewrite the owner's original asset.
    """
    sprite = _open_rgba(str(character["image_path"]))
    rig = character.get("rig") or {}
    crop = rig.get("source_crop")
    outline = rig.get("source_outline")
    if crop is None and outline is None:
        return sprite

    def invalid(message: str) -> MovieRenderError:
        return MovieRenderError("SPRITE_SELECTION_INVALID", f"{character.get('name') or 'Character'}: {message}")

    if not character.get("image_asset_id") or rig.get("source_image_asset_id") != character.get("image_asset_id"):
        raise invalid("Select the pose again for the current reference image.")
    if not isinstance(crop, dict):
        raise invalid("Provide a source_crop object with left, top, right and bottom.")
    bounds = [_number(crop.get(key), -1.0) for key in ("left", "top", "right", "bottom")]
    left, top, right, bottom = bounds
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise invalid("Crop bounds must be ordered normalized coordinates in [0, 1].")
    box = (math.floor(left * sprite.width), math.floor(top * sprite.height),
           math.ceil(right * sprite.width), math.ceil(bottom * sprite.height))
    if box[2] - box[0] < 2 or box[3] - box[1] < 2:
        raise invalid("Crop is too small.")
    sprite = sprite.crop(box)
    if outline is not None:
        if not isinstance(outline, list) or not 3 <= len(outline) <= 512:
            raise invalid("Outline must contain 3 to 512 normalized coordinate pairs.")
        points = []
        for item in outline:
            if not isinstance(item, list) or len(item) != 2:
                raise invalid("Outline points must be [x, y] pairs.")
            x, y = (_number(value, -1.0) for value in item)
            if not (0 <= x <= 1 and 0 <= y <= 1):
                raise invalid("Outline coordinates must be in [0, 1].")
            points.append((round(x * (sprite.width - 1)), round(y * (sprite.height - 1))))
        if len(set(points)) < 3:
            raise invalid("Outline has fewer than three distinct pixels.")
        mask = Image.new("L", sprite.size, 0)
        ImageDraw.Draw(mask).polygon(points, fill=255)
        sprite.putalpha(ImageChops.multiply(sprite.getchannel("A"), mask))
    # Discard RGB from fully transparent pixels: neighboring poses and sheet
    # labels must not survive as hidden color before rotation or resizing.
    # Keep partially transparent source pixels and their original RGB intact.
    transparent = sprite.getchannel("A").point([255] + [0] * 255)
    sprite.paste((0, 0, 0, 0), mask=transparent)
    if not sprite.getchannel("A").getbbox():
        raise invalid("Selected pose is empty.")
    return sprite


def _limit_height(image: Image.Image, scale: float) -> Image.Image:
    if scale >= 1:
        return image
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    return image.resize(size, Image.Resampling.LANCZOS)


@lru_cache(maxsize=16)
def _cached_sprite(path: str, modified: int, asset_id: str, name: str, selection: str, limit: int) -> tuple[Image.Image, float]:
    sprite = _source_sprite({"image_path": path, "image_asset_id": asset_id, "name": name, "rig": json.loads(selection)})
    scale = min(1.0, limit / sprite.height)
    return _limit_height(sprite, scale), scale


@lru_cache(maxsize=32)
def _cached_part(path: str, modified: int, scale: float) -> Image.Image:
    return _limit_height(_open_rgba(path), scale)


def release_sprite_cache() -> None:
    _cached_sprite.cache_clear()
    _cached_part.cache_clear()


def _working_sprite(character: dict[str, Any], frame_height: int) -> tuple[Image.Image, float]:
    """Artwork near its drawn size, plus the scale applied. Callers must not modify the image.

    Full-size artwork was decoded and rotated again for every frame, which made
    longer validation movies impractical.
    """
    path = str(character["image_path"])
    rig = character.get("rig") or {}
    selection = {key: rig[key] for key in ("source_crop", "source_outline", "source_image_asset_id") if key in rig}
    return _cached_sprite(
        path,
        Path(path).stat().st_mtime_ns,
        str(character.get("image_asset_id") or ""),
        str(character.get("name") or ""),
        json.dumps(selection, sort_keys=True),
        max(64, frame_height),
    )


def _fit_height(image: Image.Image, target_height: int) -> Image.Image:
    target_height = max(1, int(target_height))
    ratio = target_height / max(1, image.height)
    width = max(1, int(image.width * ratio))
    return image.resize((width, target_height), Image.Resampling.LANCZOS)


def _region_box(region: Any, width: int, height: int) -> tuple[int, int, int, int] | None:
    if not isinstance(region, dict):
        return None
    x = _number(region.get("x"), -1)
    y = _number(region.get("y"), -1)
    if x < 0 or y < 0:
        return None
    box_w = max(2, int(_number(region.get("w"), 0.08) * width))
    box_h = max(2, int(_number(region.get("h"), 0.04) * height))
    left = int(x * width) - box_w // 2
    top = int(y * height) - box_h // 2
    return left, top, left + box_w, top + box_h


def _apply_face(sprite: Image.Image, rig: dict[str, Any], *, viseme: str, blink: bool, expression: str = "neutral") -> Image.Image:
    from app.core.nova.creative_studio.movie_articulation import apply_face

    face = rig.get("face") if isinstance(rig.get("face"), dict) else {}
    return apply_face(sprite, viseme=viseme, blink=blink, expression=expression, face=face)


def _paste_rgba(canvas: Image.Image, piece: Image.Image, left: int, top: int) -> None:
    if left >= 0 and top >= 0 and left + piece.width <= canvas.width and top + piece.height <= canvas.height:
        canvas.alpha_composite(piece, (left, top))
        return
    cropped_left = max(0, -left)
    cropped_top = max(0, -top)
    cropped_right = min(piece.width, canvas.width - left)
    cropped_bottom = min(piece.height, canvas.height - top)
    if cropped_right <= cropped_left or cropped_bottom <= cropped_top:
        return
    canvas.alpha_composite(piece.crop((cropped_left, cropped_top, cropped_right, cropped_bottom)), (max(0, left), max(0, top)))


def _rotate_around_pivot(piece: Image.Image, angle: float, pivot: tuple[int, int]) -> tuple[Image.Image, tuple[int, int]]:
    if not angle:
        return piece, pivot
    px, py = pivot
    radius = int(math.hypot(max(px, piece.width - px), max(py, piece.height - py))) + 2
    canvas = Image.new("RGBA", (radius * 2, radius * 2), (0, 0, 0, 0))
    canvas.alpha_composite(piece, (radius - px, radius - py))
    return canvas.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False), (radius, radius)


def _articulate(
    sprite: Image.Image,
    rig: dict[str, Any],
    *,
    gesture: str,
    phase: float,
    speaking: bool,
    scale: float = 1.0,
    viseme: str = "rest",
    blink: bool = False,
    facing: float = 0.0,
    turn: float = 0.0,
    expression: str = "neutral",
) -> tuple[Image.Image, dict[str, Any]]:
    from app.core.nova.creative_studio.movie_articulation import pose_character

    parts = rig.get("parts") if isinstance(rig.get("parts"), list) else []
    assembled = sprite
    if parts:
        # Overlay owner parts on the original layout, then articulate the combined figure.
        complete = rig.get("parts_complete") is True and all(
            isinstance(part, dict) and part.get("resolved") and Path(str(part.get("image_path") or "")).is_file()
            for part in parts
        )
        canvas = Image.new("RGBA", sprite.size, (0, 0, 0, 0)) if complete else sprite.copy()
        for part in parts:
            if not isinstance(part, dict):
                continue
            path = str(part.get("image_path") or "")
            if not part.get("resolved") or not path or not Path(path).is_file():
                continue
            piece = _cached_part(path, Path(path).stat().st_mtime_ns, scale)
            pivot_x = int(_number(part.get("pivot_x"), 0.5) * canvas.width)
            pivot_y = int(_number(part.get("pivot_y"), 0.5) * canvas.height)
            local_pivot = (
                int(_number(part.get("pivot_x"), 0.5) * piece.width),
                int(_number(part.get("pivot_y"), 0.5) * piece.height),
            )
            angle = 0.0
            if gesture in {"wave", "point", "explain"} and str(part.get("name") or "") in {"left_arm", "right_arm", "arm"}:
                angle = (18 if speaking else 6) * math.sin(phase)
            elif gesture == "walk" and str(part.get("name") or "") in {"left_leg", "right_leg", "leg"}:
                angle = 12 * math.sin(phase + (math.pi if str(part.get("name") or "") == "right_leg" else 0))
            rotated, pivot_in_piece = _rotate_around_pivot(piece, angle, local_pivot)
            _paste_rgba(canvas, rotated, pivot_x - pivot_in_piece[0], pivot_y - pivot_in_piece[1])
        if canvas.getbbox():
            assembled = canvas
    posed, report = pose_character(
        assembled,
        gesture=gesture,
        phase=phase,
        speaking=speaking,
        viseme=viseme,
        blink=blink,
        expression=expression,
        facing=facing,
        turn=turn,
        face=rig.get("face") if isinstance(rig.get("face"), dict) else {},
    )
    if parts:
        report["owner_rig_parts"] = True
    return posed, report


def _camera_crop(
    frame: Image.Image,
    camera: str,
    frame_index: int,
    width: int,
    height: int,
    *,
    cast_bounds: list[tuple[int, int, int, int]] | None = None,
) -> Image.Image:
    """Move the camera without cropping any visible cast bounding box."""
    move = str(camera or "pan").strip().lower()
    if move in {"", "static", "hold"}:
        return frame.resize((width, height), Image.Resampling.LANCZOS) if frame.size != (width, height) else frame
    if frame.size != (width, height):
        frame = frame.resize((width, height), Image.Resampling.LANCZOS)
    zooming = move in {"push", "push_in", "zoom"}
    scale = 1.08 if zooming else 1.06
    travel = (math.sin(frame_index / 18.0) + 1) / 2
    if zooming:
        travel = min(1.0, frame_index / 48.0)
        scale = 1.0 + (scale - 1.0) * travel

    bounds = [
        (max(0, l - 2), max(0, t - 2), min(width, r + 2), min(height, b + 2))
        for l, t, r, b in (cast_bounds or [])
        if r > l and b > t
    ]
    if bounds:
        left_bound = min(b[0] for b in bounds)
        top_bound = min(b[1] for b in bounds)
        right_bound = max(b[2] for b in bounds)
        bottom_bound = max(b[3] for b in bounds)
        scale = min(scale, width / max(1, right_bound - left_bound),
                    height / max(1, bottom_bound - top_bound))
    # Round outward so a boundary pixel is never lost to the zoom.
    crop_w = min(width, math.ceil(width / scale))
    crop_h = min(height, math.ceil(height / scale))
    free_x, free_y = width - crop_w, height - crop_h
    fraction = 0.5 if zooming else (1 - travel if move == "pan_left" else travel)
    left, top = int(free_x * fraction), free_y // 2
    if bounds:
        left = max(max(0, right_bound - crop_w), min(left, min(free_x, left_bound)))
        top = max(max(0, bottom_bound - crop_h), min(top, min(free_y, top_bound)))
    return frame.crop((left, top, left + crop_w, top + crop_h)).resize(
        (width, height), Image.Resampling.LANCZOS
    )


def _segments_for_scene(character_ids: list[str], safe_count: int, speaker_id: str, speaking: bool) -> list[list[str]]:
    """Keep a speaking character visible in every cast segment."""
    segments = segment_cast(character_ids, safe_count)
    if not speaking or not speaker_id or speaker_id not in character_ids or len(segments) <= 1 or safe_count <= 1:
        return segments
    others = [character_id for character_id in character_ids if character_id != speaker_id]
    room = safe_count - 1
    return [[speaker_id, *others[index : index + room]] for index in range(0, len(others), room)]


def _active_cast(plan_scene: dict[str, Any], segment_index: int = 0) -> list[dict[str, Any]]:
    cast = list(plan_scene.get("cast") or [])
    segments = plan_scene.get("segments") if isinstance(plan_scene.get("segments"), list) else []
    if len(segments) <= 1:
        return cast
    chosen = segments[max(0, min(segment_index, len(segments) - 1))]
    allowed = {str(value) for value in chosen}
    return [row for row in cast if str(row.get("id") or "") in allowed]


def _fit_group_height(members: list[dict[str, Any]], fit_h: int) -> None:
    """Shrink a role group together so relative heights stay intact."""
    tallest = max((int(item["sprite"].height) for item in members), default=0)
    if tallest <= fit_h or tallest <= 0:
        return
    scale = fit_h / float(tallest)
    for item in members:
        item["sprite"] = _fit_height(item["sprite"], max(16, int(item["sprite"].height * scale)))


def _grid_row_y(band_top: int, band_height: int, sprite_height: int, row: int, grid_rows: int, bob: int = 0) -> int:
    """Place each wrapped row on its own vertical slot inside the role band."""
    if grid_rows <= 1:
        return band_top + band_height - sprite_height + bob
    usable = max(0, band_height - sprite_height)
    step = usable / float(grid_rows - 1) if usable else max(8, sprite_height // 3)
    return band_top + int(row * step) + bob


def _role_target_height(role: str, detail: str, height: int, relative_height: float, count: int) -> int:
    scale = {"full": 0.58, "medium": 0.42, "crowd": 0.28}[detail if detail in {"full", "medium", "crowd"} else "medium"]
    if role == "main":
        scale = max(scale, 0.46) + 0.08
    elif role == "supporting":
        scale = max(scale * 0.92, 0.34)
    elif role in {"dancer", "performer"}:
        scale = max(scale * 0.88, 0.30)
    elif role in {"crowd", "background"}:
        scale = 0.22 if count <= 50 else (0.14 if count <= 120 else 0.08)
    return max(16, int(height * scale * relative_height))


def render_imported_frame(
    plan_scene: dict[str, Any],
    *,
    width: int = 1280,
    height: int = 720,
    frame_index: int = 0,
    viseme: str = "rest",
    blink: bool = False,
    segment_index: int = 0,
    scene_progress: float = 0.0,
    fps: int = 12,
) -> Image.Image:
    """Composite one frame from imported assets. Missing art fails closed."""
    cast = _active_cast(plan_scene, segment_index)
    if not cast:
        raise MovieRenderError("CAST_REQUIRED", "A Movie Studio frame needs imported Character Library assets.")
    if len(cast) > ARCHITECTURAL_CHARACTER_CEILING:
        raise MovieRenderError("CAST_INVALID", f"Use one to {ARCHITECTURAL_CHARACTER_CEILING} imported characters.")
    canvas = Image.new("RGBA", (width, height), (18, 22, 30, 255))
    env_path = str(plan_scene.get("environment_path") or "")
    if env_path and Path(env_path).is_file():
        background = ImageOps.fit(_open_rgba(env_path), (width, height), method=Image.Resampling.LANCZOS)
        canvas.alpha_composite(background)
    elif plan_scene.get("environment_id"):
        raise MovieRenderError("ENVIRONMENT_MISSING", "The assigned environment image is missing. No preset background was substituted.")

    movement = plan_scene.get("movement") if isinstance(plan_scene.get("movement"), dict) else {}
    gesture = str(movement.get("gesture") or plan_scene.get("movement_name") or "present").strip().lower()
    actor_motion = movement.get("actors") if isinstance(movement.get("actors"), dict) else {}
    progress = max(0.0, min(1.0, _number(scene_progress, 0.0)))
    progress = progress * progress * (3.0 - 2.0 * progress)  # eased paths avoid abrupt jumps
    speaker_id = str(plan_scene.get("speaker_id") or "")
    interact = bool(plan_scene.get("interaction_enabled"))
    articulation_reports: list[dict[str, Any]] = []
    speaker_slot = next((index for index, row in enumerate(cast) if str(row.get("id") or "") == speaker_id), 0)
    detail = str(plan_scene.get("detail") or resource_budget(len(cast))["detail"])
    choreography = str(movement.get("choreography") or movement.get("dance") or "").strip().lower()
    tempo = _number(movement.get("tempo"), 0.0)
    production_kind = normalize_production_kind(plan_scene.get("production_kind"))
    dance_requested = choreography in {"dance", "choreography", "synchronized"} or gesture == "dance" or production_kind == "music_video"
    ordered = sorted(
        enumerate(cast),
        key=lambda item: (ROLE_ORDER.get(normalize_role(item[1].get("production_role") or item[1].get("role")), 5), item[0]),
    )
    prepared: list[dict[str, Any]] = []
    for draw_index, (index, character) in enumerate(ordered):
        if character.get("substitute") or character.get("preset") or str(character.get("source") or "") != "imported_character_library":
            raise MovieRenderError("PRESET_REFUSED", "Movie Studio renders imported Character Library assets only.")
        image_path = str(character.get("image_path") or "")
        if not image_path or not Path(image_path).is_file():
            raise MovieRenderError(
                "ARTWORK_MISSING",
                f"{character.get('name') or 'Character'} has no imported image. No substitute character was drawn.",
            )
        role = normalize_role(character.get("production_role") or character.get("role"))
        speaking = bool(speaker_id) and str(character.get("id") or "") == speaker_id
        actor = actor_motion.get(str(character.get("id") or "")) or actor_motion.get(str(character.get("name") or "")) or {}
        actor = actor if isinstance(actor, dict) else {}
        actor_gesture = str(actor.get("gesture") or (gesture if speaking or gesture == "walk" else "listen")).strip().lower()
        def motion_offset(axis: str) -> float:
            start = max(-0.25, min(0.25, _number(actor.get(f"start_{axis}"), 0.0)))
            end = max(-0.25, min(0.25, _number(actor.get(f"end_{axis}"), start)))
            return start + (end - start) * progress
        shared_dance = role in {"dancer", "performer"} and dance_requested
        if shared_dance:
            beat = tempo if tempo > 0 else 96.0
            phase = frame_index / float(max(1, fps)) * beat / 60.0 * math.tau
        elif role in {"crowd", "background"}:
            phase = frame_index / 5.0 + index * 0.9
        else:
            phase = frame_index / 3.5 + index * 1.7
        if shared_dance:
            phase += (index % 4) * 0.18
        sprite, sprite_scale = _working_sprite(character, height)
        motion = "wave" if shared_dance else actor_gesture
        if interact and not speaking:
            motion = "listen" if motion not in {"walk", "wave", "point"} else motion
        facing = 0.0
        turn = 0.0
        if interact and len(cast) >= 2:
            facing = -1.0 if index > speaker_slot else (1.0 if index < speaker_slot else 0.0)
            turn = 0.35 * facing
        expression = "smile" if speaking else ("surprise" if motion == "react" else "neutral")
        sprite, report = _articulate(
            sprite,
            character.get("rig") or {},
            gesture=motion,
            phase=phase,
            speaking=speaking or shared_dance,
            scale=sprite_scale,
            viseme=viseme if speaking else "rest",
            blink=blink if speaking else (frame_index + 11 * index) % 28 == 0,
            facing=facing,
            turn=turn,
            expression=expression,
        )
        articulation_reports.append(report)
        sizing_role = "main" if len(cast) <= 6 and role in {"main", "supporting"} else role
        target = _role_target_height(sizing_role, detail, height, _number(character.get("relative_height"), 1.0), len(cast))
        sprite = _fit_height(sprite, target)
        prepared.append(
            {
                "id": str(character.get("id") or ""),
                "sprite": sprite,
                "role": role,
                "speaking": speaking,
                "phase": phase,
                "draw_index": draw_index,
                "source_index": index,
                "motion_x": motion_offset("x"),
                "motion_y": motion_offset("y"),
                "gesture": actor_gesture,
            }
        )

    rows: dict[str, list[dict[str, Any]]] = {}
    for item in prepared:
        band = "principal" if len(cast) <= 6 and item["role"] in {"main", "supporting"} else item["role"]
        rows.setdefault(band, []).append(item)
    role_rows = sorted(rows, key=lambda role: ROLE_ORDER.get(role, 5))
    placed: list[dict[str, Any]] = []
    for role in role_rows:
        members = rows[role]
        band_top, band_bottom = (0.25, 0.95) if role == "principal" else ROLE_BANDS.get(role, (0.60, 0.90))
        band_top_px = int(height * band_top)
        band_bottom_px = int(height * band_bottom)
        band_height = max(24, band_bottom_px - band_top_px)
        _fit_group_height(members, band_height)
        if role in {"crowd", "background"} and len(members) > 12:
            columns = max(1, int(math.ceil(math.sqrt(len(members) * (width / max(1.0, height))))))
            columns = min(len(members), max(columns, 8))
        else:
            avg_width = max(12, int(sum(item["sprite"].width for item in members) / max(1, len(members))))
            columns = max(1, min(len(members), max(1, (width - 16) // max(14, avg_width + 8))))
        grid_rows = max(1, math.ceil(len(members) / float(columns)))
        if grid_rows > 1:
            _fit_group_height(members, max(16, int((band_height / float(grid_rows)) * 0.90)))
            if role not in {"crowd", "background"} or len(members) <= 12:
                avg_width = max(12, int(sum(item["sprite"].width for item in members) / max(1, len(members))))
                columns = max(1, min(len(members), max(1, (width - 16) // max(14, avg_width + 8))))
                grid_rows = max(1, math.ceil(len(members) / float(columns)))
                if grid_rows > 1:
                    _fit_group_height(members, max(16, int((band_height / float(grid_rows)) * 0.90)))
        for offset, item in enumerate(members):
            sprite = item["sprite"]
            row = offset // columns
            column = offset % columns
            row_count = min(columns, len(members) - row * columns)
            cx = int(width * ((column + 0.5) / max(1, row_count))) + int(width * item["motion_x"])
            if role in {"crowd", "background"} and not item["speaking"]:
                cx += int(4 * math.sin(item["phase"]))
            step = int((3 if item.get("gesture") == "walk" else 0) * abs(math.sin(item["phase"])))
            y = _grid_row_y(band_top_px, band_height, sprite.height, row, grid_rows, step) + int(height * item["motion_y"])
            y = max(band_top_px, min(y, height - sprite.height - 2))
            x = cx - sprite.width // 2
            placed.append({**item, "x": x, "y": y, "cx": x + sprite.width // 2})

    placed.sort(key=lambda item: (ROLE_ORDER.get(item["role"], 5), item["source_index"]))
    occupied: list[tuple[int, int, int, int]] = []
    for item in placed:
        sprite = item["sprite"]
        x = int(item["x"])
        y = int(item["y"])
        for _pass in range(4):
            moved = False
            for left, top, right, bottom in occupied:
                overlap_x = min(x + sprite.width, right) - max(x, left)
                overlap_y = min(y + sprite.height, bottom) - max(y, top)
                if overlap_x > max(2, int(sprite.width * 0.08)) and overlap_y > max(2, int(sprite.height * 0.08)):
                    shift = max(6, overlap_x)
                    x += shift if x + sprite.width // 2 >= (left + right) // 2 else -shift
                    x = max(0, min(x, max(0, width - sprite.width)))
                    moved = True
            if not moved:
                break
        x = max(0, min(x, max(0, width - sprite.width)))
        # Do not mirror approved asymmetric wardrobe/character art.
        _paste_rgba(canvas, sprite, x, y)
        occupied.append((x, y, x + sprite.width, y + sprite.height))

    foreground = str(plan_scene.get("foreground_path") or "")
    if foreground and Path(foreground).is_file():
        canvas.alpha_composite(ImageOps.fit(_open_rgba(foreground), (width, height), method=Image.Resampling.LANCZOS))
    elif plan_scene.get("foreground_url"):
        raise MovieRenderError("FOREGROUND_MISSING", "The assigned foreground image is missing.")

    framed = _camera_crop(canvas.convert("RGB"), str(plan_scene.get("camera") or "pan"), frame_index, width, height, cast_bounds=occupied)
    plan_scene["_articulation_reports"] = articulation_reports
    return framed


def _decode_wav(source: Path, dest: Path) -> Path:
    decoded = subprocess.run(
        [_ffmpeg(), "-y", "-i", str(source), "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(dest)],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if decoded.returncode != 0 or not dest.is_file():
        raise MovieRenderError("AUDIO_DECODE_FAILED", "Imported audio could not be decoded.")
    return dest


def _mix_movie_pcm(dialogue: Path | None, bed: Path | None, sfx: Path | None, output: Path) -> None:
    """Mix normalized PCM in bounded blocks, including completely silent stems.

    Use explicit waveform ducking instead of FFmpeg's sidechain framesync here:
    some runner builds drop an active bed when the padded sidechain is silent.
    Never extend or repeat an effect, and keep the longest primary stem.
    """
    with ExitStack() as stack:
        tracks = [stack.enter_context(wave.open(str(path), "rb")) if path else None
                  for path in (dialogue, bed, sfx)]
        for track in tracks:
            if track and (track.getnchannels(), track.getsampwidth(), track.getframerate()) != (1, 2, 24000):
                raise MovieRenderError("AUDIO_FORMAT_INVALID", "Movie stems must be normalized mono 24 kHz PCM.")
        total = max(track.getnframes() for track in tracks[:2] if track)
        out = stack.enter_context(wave.open(str(output), "wb"))
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(24000)
        dual = dialogue is not None and bed is not None
        bed_gain = 0.22 if dual else 1.0
        for offset in range(0, total, 480):
            size = min(480, total - offset)
            samples = []
            for track in tracks:
                values = array.array("h")
                if track:
                    values.frombytes(track.readframes(size))
                    if sys.byteorder != "little":
                        values.byteswap()
                values.extend([0] * (size - len(values)))
                samples.append(values)
            voice, music, effects = samples
            rms = math.sqrt(sum(value * value for value in voice) / size)
            target = (0.06 if rms > 400 else 0.22) if dual else 1.0
            # Smooth speech attack (20 ms) and release (280 ms) without
            # discarding quiet windows or altering the source recordings.
            tau = 0.020 if target < bed_gain else 0.280
            next_gain = target + (bed_gain - target) * math.exp(-size / (24000 * tau))
            mixed = array.array("h", (
                max(-31129, min(31129, round(v + m * (bed_gain + (next_gain - bed_gain) * i / size) + e * 0.55)))
                for i, (v, m, e) in enumerate(zip(voice, music, effects))
            ))
            bed_gain = next_gain
            if sys.byteorder != "little":
                mixed.byteswap()
            out.writeframesraw(mixed.tobytes())


def mix_scene_audio(
    *,
    dialogue_wav: Path | None,
    soundtrack_path: Path | None,
    sfx_path: Path | None,
    output_wav: Path,
) -> dict[str, Any]:
    """Mix assigned dialogue, soundtrack, and effects with FFmpeg decode and PCM mixing."""
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    work = output_wav.parent
    dialogue = _decode_wav(dialogue_wav, work / f"{output_wav.stem}-dialogue.wav") if dialogue_wav else None
    bed = _decode_wav(soundtrack_path, work / f"{output_wav.stem}-bed.wav") if soundtrack_path else None
    sfx = _decode_wav(sfx_path, work / f"{output_wav.stem}-sfx.wav") if sfx_path else None
    if not dialogue and not bed:
        raise MovieRenderError("AUDIO_REQUIRED", "A dialogue or soundtrack file is required for the scene mix.")
    if dialogue and not bed and not sfx:
        output_wav.write_bytes(dialogue.read_bytes())
    elif bed and not dialogue and not sfx:
        output_wav.write_bytes(bed.read_bytes())
    else:
        _mix_movie_pcm(dialogue, bed, sfx, output_wav)
    mixed_sfx = sfx is not None
    with wave.open(str(output_wav), "rb") as handle:
        frames = handle.getnframes()
        rate = handle.getframerate() or 1
    return {
        "output_wav": str(output_wav),
        "dialogue_mixed": dialogue is not None,
        "soundtrack_mixed": bed is not None,
        "sfx_mixed": mixed_sfx,
        "duration_seconds": frames / float(rate),
        "paid_provider_charges": False,
    }
