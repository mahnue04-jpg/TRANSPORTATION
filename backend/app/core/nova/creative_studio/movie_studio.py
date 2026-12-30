"""Movie Studio import, Character Library, and fail-closed production checks.

This module stores owner-supplied storyboards, scripts, character reference
images, and scene assignments. It does not invent characters, start a render,
or call a paid provider. The imported-character renderer is not capped at two
or six characters. Safe simultaneous capacity depends on available memory.
Preset cartoon characters are not substitutes for imported identities.
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.movie_capacity import (
    ARCHITECTURAL_CHARACTER_CEILING,
    CAPACITY_TIERS,
    PRODUCTION_KINDS,
    normalize_production_kind,
)

RELEASE_STOP_ACTIVE = True
REQUIRED_PRODUCTION_CAST = ("Mahyen", "Issa", "Yeawon")

UNIFIED_JOB_CAPACITY = ARCHITECTURAL_CHARACTER_CEILING
BRANCH_JOB_CAPACITY = UNIFIED_JOB_CAPACITY
STAGING_ENGINE_CAPACITY = 6
PRESET_CARTOON_CAPACITY = 6
ROLLBACK_STAGING_BRANCH = "amicor/creative-audio-offline-refinement"
ROLLBACK_STAGING_COMMIT = "eeccf61812dbb29462ac4ac23b8e4308188cf7b0"

STORYBOARD_FORMATS = (".json", ".csv", ".txt", ".md")
SCRIPT_FORMATS = (".txt", ".json", ".md", ".fountain")
IMAGE_FORMATS = (".png", ".jpg", ".jpeg", ".webp")
AUDIO_FORMATS = (".wav", ".mp3", ".m4a")
RIG_FORMATS = (".json",)
MOVEMENT_FORMATS = (".json",)

MAX_TEXT_BYTES = 1 * 1024 * 1024
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_AUDIO_BYTES = 12 * 1024 * 1024
MAX_SCENES = 40
MAX_NAME = 40
MAX_LINE = 600
MAX_PROFILE = 240

INTERFACE = {
    "page": "/nova/creative",
    "static_page": "/static/nova-creative/index.html",
    "section_id": "movie-studio",
    "section_title": "Movie Studio",
    "anchor": "/nova/creative#movie-studio",
    "requires_sign_in": True,
    "requires_active_project": True,
}

SUPPORTED_FORMATS = {
    "storyboard": {
        "extensions": list(STORYBOARD_FORMATS),
        "notes": (
            "JSON scene list or {scenes:[...]}, CSV with a header row, "
            "or TXT/MD Scene N blocks. Maximum 1 MB and 40 scenes."
        ),
    },
    "script": {
        "extensions": list(SCRIPT_FORMATS),
        "notes": (
            "TXT/MD/Fountain dialogue as CHARACTER: line or Fountain character cues, "
            "or JSON {dialogue:[{character,line,scene}]}. Maximum 1 MB."
        ),
    },
    "character_reference_image": {
        "extensions": list(IMAGE_FORMATS),
        "notes": "PNG, JPG, JPEG, or WEBP up to 15 MB. A character name is required. Images are registered in the Character Library.",
    },
    "environment_image": {
        "extensions": list(IMAGE_FORMATS),
        "notes": "PNG, JPG, JPEG, or WEBP up to 15 MB. An environment name is required.",
    },
    "voice": {
        "extensions": list(AUDIO_FORMATS),
        "notes": "WAV, MP3, or M4A up to 12 MB, assigned to a named Character Library entry.",
    },
    "soundtrack": {
        "extensions": list(AUDIO_FORMATS),
        "notes": "WAV, MP3, or M4A up to 12 MB. A soundtrack name is required.",
    },
    "sound_effect": {
        "extensions": list(AUDIO_FORMATS),
        "notes": "WAV, MP3, or M4A up to 12 MB. A sound-effect name is required.",
    },
    "rigging": {
        "extensions": list(RIG_FORMATS),
        "notes": "JSON rig manifest naming an existing Character Library character. Missing rigs stay missing; no substitute rig is created.",
    },
    "movement": {
        "extensions": list(MOVEMENT_FORMATS),
        "notes": "JSON movement manifest with a movement name. Missing movements stay missing.",
    },
}


class MovieStudioError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def empty_package() -> dict[str, Any]:
    return {
        "storyboard": None,
        "script": None,
        "dialogue": [],
        "characters": [],
        "removed_characters": [],
        "required_cast": list(REQUIRED_PRODUCTION_CAST),
        "environments": [],
        "movements": [],
        "voices": [],
        "soundtracks": [],
        "sfx": [],
        "rigs": [],
        "scenes": [],
        "production_kind": "",
        "missing_assets": [],
        "release_stop": True,
        "production_allowed": False,
        "substitute_characters": False,
        "render_started": False,
    }


def suffix_of(filename: str, allowed: tuple[str, ...], *, label: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in allowed:
        allowed_text = ", ".join(allowed)
        raise MovieStudioError("UNSUPPORTED_FORMAT", f"{label} must be one of: {allowed_text}.")
    return suffix


def require_bytes(data: bytes, *, limit: int, label: str) -> bytes:
    if not data:
        raise MovieStudioError("INVALID_INPUT", f"{label} is empty.")
    if len(data) > limit:
        raise MovieStudioError("INVALID_INPUT", f"{label} is larger than the allowed size.")
    return data


def decode_text(data: bytes, *, label: str) -> str:
    require_bytes(data, limit=MAX_TEXT_BYTES, label=label)
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise MovieStudioError("INVALID_INPUT", f"{label} must be UTF-8 text.") from exc


def clean_name(value: Any, *, label: str = "Name") -> str:
    name = " ".join(str(value or "").split())
    if not name:
        raise MovieStudioError("INVALID_INPUT", f"{label} is required.")
    if len(name) > MAX_NAME:
        raise MovieStudioError("INVALID_INPUT", f"{label} must stay within {MAX_NAME} characters.")
    return name


def names_match(left: str, right: str) -> bool:
    return " ".join(str(left or "").split()).casefold() == " ".join(str(right or "").split()).casefold()


def clean_profile(value: Any) -> str:
    return " ".join(str(value or "").split())[:MAX_PROFILE]


def find_named(rows: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    for row in rows:
        if names_match(str(row.get("name") or ""), name):
            return row
    return None


def _clip(value: Any, limit: int = MAX_LINE) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def _scene_from_mapping(raw: dict[str, Any], index: int) -> dict[str, Any]:
    heading = _clip(raw.get("heading") or raw.get("title") or raw.get("name") or f"Scene {index}", 120)
    description = _clip(raw.get("description") or raw.get("action") or raw.get("summary") or heading)
    visual = _clip(raw.get("visual_prompt") or raw.get("visual") or raw.get("artwork") or description)
    dialogue = _clip(raw.get("dialogue") or raw.get("line") or raw.get("voiceover") or raw.get("script") or "")
    duration_raw = raw.get("duration_seconds", raw.get("duration", 5))
    try:
        duration = float(duration_raw)
    except (TypeError, ValueError) as exc:
        raise MovieStudioError("INVALID_INPUT", f"Scene {index} duration must be a number.") from exc
    if duration <= 0 or duration > 600:
        raise MovieStudioError("INVALID_INPUT", f"Scene {index} duration must be between 0 and 600 seconds.")
    raw_character = " ".join(str(raw.get("character") or raw.get("speaker") or "").split())
    character = _clip(raw_character, MAX_NAME)
    raw_characters = raw.get("characters") or raw.get("cast") or raw_character
    if isinstance(raw_characters, str):
        character_names = [_clip(part, MAX_NAME) for part in re.split(r"[,;/]|\s+and\s+", raw_characters, flags=re.I) if part.strip()]
    elif isinstance(raw_characters, list):
        character_names = [_clip(part, MAX_NAME) for part in raw_characters if _clip(part, MAX_NAME)]
    else:
        character_names = [character] if character else []
    character_parts = [_clip(part, MAX_NAME) for part in re.split(r"[,;/]|\s+and\s+", raw_character, flags=re.I) if part.strip()] if raw_character else []
    if raw_character and len(character_parts) == 1 and not any(names_match(existing, character_parts[0]) for existing in character_names):
        character_names.insert(0, character_parts[0])
    elif len(character_parts) > 1:
        for name in character_parts:
            if name and not any(names_match(existing, name) for existing in character_names):
                character_names.append(name)
    return {
        "index": index,
        "heading": heading or f"Scene {index}",
        "description": description,
        "visual_prompt": visual,
        "dialogue": dialogue,
        "character": character_names[0] if character_names else character,
        "characters": character_names,
        "interaction": _clip(raw.get("interaction") or "", 240),
        "environment": _clip(raw.get("environment") or raw.get("location") or raw.get("background") or "", 80),
        "movement": _clip(raw.get("movement") or raw.get("gesture") or raw.get("action_move") or "", 80),
        "voice": _clip(raw.get("voice") or "", 80),
        "soundtrack": _clip(raw.get("soundtrack") or raw.get("music") or "", 80),
        "sfx": _clip(raw.get("sfx") or raw.get("sound_effect") or "", 80),
        "camera": _clip(raw.get("camera") or raw.get("camera_move") or "", 80),
        "duration_seconds": duration,
        "character_id": "",
        "character_ids": [],
        "speaker_id": "",
        "environment_id": "",
        "movement_id": "",
        "voice_id": "",
        "soundtrack_id": "",
        "sfx_id": "",
    }


def parse_storyboard(data: bytes, filename: str) -> dict[str, Any]:
    suffix = suffix_of(filename, STORYBOARD_FORMATS, label="Storyboard")
    text = decode_text(data, label="Storyboard")
    scenes: list[dict[str, Any]] = []
    title = Path(filename).stem or "Imported storyboard"
    if suffix == ".json":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise MovieStudioError("INVALID_INPUT", "Storyboard JSON could not be read.") from exc
        rows = payload.get("scenes") if isinstance(payload, dict) else payload
        if isinstance(payload, dict) and payload.get("title"):
            title = _clip(payload.get("title"), 120)
        if not isinstance(rows, list) or not rows:
            raise MovieStudioError("INVALID_INPUT", "Storyboard JSON needs a non-empty scenes list.")
        for offset, raw in enumerate(rows, start=1):
            if not isinstance(raw, dict):
                raise MovieStudioError("INVALID_INPUT", f"Storyboard scene {offset} must be an object.")
            try:
                scene_index = int(raw.get("index") or offset)
            except (TypeError, ValueError) as exc:
                raise MovieStudioError("INVALID_INPUT", f"Storyboard scene {offset} index must be a number.") from exc
            scenes.append(_scene_from_mapping(raw, scene_index))
    elif suffix == ".csv":
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise MovieStudioError("INVALID_INPUT", "Storyboard CSV needs a header row.")
        for offset, raw in enumerate(reader, start=1):
            scenes.append(_scene_from_mapping({str(k or "").strip().lower(): v for k, v in raw.items()}, offset))
    else:
        scenes = _parse_storyboard_text(text)
    if not scenes:
        raise MovieStudioError("INVALID_INPUT", "Storyboard import found no scenes.")
    if len(scenes) > MAX_SCENES:
        raise MovieStudioError("INVALID_INPUT", f"Storyboard import supports at most {MAX_SCENES} scenes.")
    scenes = sorted(scenes, key=lambda row: int(row["index"]))
    for offset, scene in enumerate(scenes, start=1):
        scene["source_index"] = int(scene["index"])
        scene["index"] = offset
    return {
        "title": title,
        "filename": Path(filename).name,
        "format": suffix,
        "scenes": scenes,
        "imported": True,
        "generated": False,
    }


def _parse_storyboard_text(text: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    scene_header = re.compile(r"^(?:scene\s+)?(\d+)[\).:\-]\s*(.*)$", re.I)
    field_line = re.compile(
        r"^(heading|title|description|visual|visual_prompt|dialogue|line|character|characters|cast|speaker|interaction|environment|location|movement|gesture|voice|soundtrack|music|sfx|sound_effect|camera|camera_move|duration|duration_seconds)\s*[:\-]\s*(.*)$",
        re.I,
    )
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        header = scene_header.match(line)
        if header:
            if current:
                blocks.append(current)
            current = {"index": int(header.group(1)), "heading": header.group(2).strip()}
            continue
        field = field_line.match(line)
        if field and current is not None:
            key = field.group(1).strip().lower()
            current[key] = field.group(2).strip()
            continue
        if current is None:
            current = {"index": 1, "heading": line}
        elif not current.get("description"):
            current["description"] = line
        else:
            current["description"] = f"{current['description']} {line}".strip()
    if current:
        blocks.append(current)
    return [_scene_from_mapping(row, int(row.get("index") or index)) for index, row in enumerate(blocks, start=1)]


def parse_script(data: bytes, filename: str) -> dict[str, Any]:
    suffix = suffix_of(filename, SCRIPT_FORMATS, label="Script")
    text = decode_text(data, label="Script")
    dialogue: list[dict[str, Any]] = []
    title = Path(filename).stem or "Imported script"
    if suffix == ".json":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise MovieStudioError("INVALID_INPUT", "Script JSON could not be read.") from exc
        if isinstance(payload, dict) and payload.get("title"):
            title = _clip(payload.get("title"), 120)
        rows = payload.get("dialogue") if isinstance(payload, dict) else payload
        if isinstance(payload, dict) and not rows and payload.get("script"):
            rows = _dialogue_from_text(str(payload.get("script") or ""))
        if not isinstance(rows, list) or not rows:
            raise MovieStudioError("INVALID_INPUT", "Script JSON needs dialogue lines.")
        for offset, raw in enumerate(rows, start=1):
            if isinstance(raw, str):
                parsed = _dialogue_from_text(raw)
                dialogue.extend(parsed)
                continue
            if not isinstance(raw, dict):
                raise MovieStudioError("INVALID_INPUT", f"Dialogue line {offset} must be an object or string.")
            character = clean_name(raw.get("character") or raw.get("speaker") or "", label="Dialogue character")
            line = _clip(raw.get("line") or raw.get("dialogue") or raw.get("text") or "")
            if not line:
                raise MovieStudioError("INVALID_INPUT", f"Dialogue line {offset} is empty.")
            scene_raw = raw.get("scene") or raw.get("scene_index") or 0
            try:
                scene_index = int(scene_raw or 0)
            except (TypeError, ValueError) as exc:
                raise MovieStudioError("INVALID_INPUT", f"Dialogue line {offset} scene must be a number.") from exc
            dialogue.append({"character": character, "line": line, "scene": scene_index, "character_id": ""})
    else:
        dialogue = _dialogue_from_text(text)
    if not dialogue:
        raise MovieStudioError("INVALID_INPUT", "Script import found no character dialogue.")
    return {
        "title": title,
        "filename": Path(filename).name,
        "format": suffix,
        "text": text,
        "dialogue": dialogue,
        "imported": True,
        "generated": False,
    }


def _dialogue_from_text(text: str) -> list[dict[str, Any]]:
    dialogue: list[dict[str, Any]] = []
    pending_character = ""
    current_scene = 0
    scene_header = re.compile(r"^(?:scene\s+)(\d+)\b", re.I)
    named_line = re.compile(r"^([A-Za-z][A-Za-z0-9 .'\-]{0,38})\s*:\s+(.+)$")
    fountain_cue = re.compile(r"^[A-Z][A-Z0-9 .'\-]{0,38}$")
    fountain_heading = re.compile(r"^(?:INT|EXT|EST|INT\./EXT|I/E)[\.\s]", re.I)
    title_key = re.compile(r"^(?:title|credit|author|authors|source|draft date|contact|copyright)\s*:", re.I)
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            pending_character = ""
            continue
        if title_key.match(line) or fountain_heading.match(line):
            pending_character = ""
            continue
        scene_match = scene_header.match(line)
        if scene_match:
            current_scene = int(scene_match.group(1))
            pending_character = ""
            continue
        named = named_line.match(line)
        if named:
            dialogue.append(
                {
                    "character": clean_name(named.group(1), label="Dialogue character"),
                    "line": _clip(named.group(2)),
                    "scene": current_scene,
                    "character_id": "",
                }
            )
            pending_character = ""
            continue
        if fountain_cue.match(line) and not line.endswith((".", "!", "?")):
            pending_character = clean_name(line.title() if line.isupper() else line, label="Dialogue character")
            continue
        if pending_character:
            if dialogue and dialogue[-1]["character"] == pending_character and dialogue[-1]["scene"] == current_scene:
                dialogue[-1]["line"] = _clip(f"{dialogue[-1]['line']} {line}")
            else:
                dialogue.append(
                    {
                        "character": pending_character,
                        "line": _clip(line),
                        "scene": current_scene,
                        "character_id": "",
                    }
                )
    return dialogue


def parse_json_manifest(data: bytes, filename: str, *, allowed: tuple[str, ...], label: str) -> dict[str, Any]:
    suffix_of(filename, allowed, label=label)
    text = decode_text(data, label=label)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MovieStudioError("INVALID_INPUT", f"{label} JSON could not be read.") from exc
    if not isinstance(payload, dict):
        raise MovieStudioError("INVALID_INPUT", f"{label} JSON must be an object.")
    return payload


def assign_dialogue(dialogue: list[dict[str, Any]], characters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    assigned = []
    for row in dialogue:
        item = dict(row)
        existing_id = str(item.get("character_id") or "")
        library_ids = {str(entry.get("id") or "") for entry in characters}
        if item.get("assignment_locked"):
            if existing_id and existing_id not in library_ids:
                existing_id = ""
            item["character_id"] = existing_id
            item["assigned"] = bool(existing_id)
            assigned.append(item)
            continue
        if existing_id and existing_id in library_ids:
            item["assigned"] = True
            assigned.append(item)
            continue
        match = find_named(characters, str(item.get("character") or ""))
        item["character_id"] = str(match.get("id") or "") if match else ""
        item["assigned"] = bool(match)
        assigned.append(item)
    return assigned


def place_unnumbered_dialogue(scenes: list[dict[str, Any]], dialogue: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Place script lines that had no scene number onto matching storyboard scenes."""
    speaker_turns: dict[str, int] = {}
    placed = []
    for line in dialogue:
        item = dict(line)
        if int(item.get("source_scene") or 0) > 0:
            placed.append(item)
            continue
        speaker = str(item.get("character") or "").strip().casefold()
        matches = [
            scene
            for scene in scenes
            if speaker
            and (
                str(scene.get("character") or "").strip().casefold() == speaker
                or speaker in {str(name or "").strip().casefold() for name in (scene.get("characters") or [])}
            )
        ]
        matched = None
        if len(matches) == 1:
            matched = matches[0]
        elif matches:
            turn = speaker_turns.get(speaker, 0)
            matched = matches[min(turn, len(matches) - 1)]
            speaker_turns[speaker] = turn + 1
        elif len(scenes) == 1:
            matched = scenes[0]
        item["scene"] = int((matched or {}).get("index") or 0)
        placed.append(item)
    return placed


def scene_index_for_script(scenes: list[dict[str, Any]], script_scene: int) -> int:
    """Map an imported script scene number onto the renumbered storyboard index."""
    if script_scene <= 0:
        return 0
    for scene in scenes:
        if int(scene.get("source_index") or 0) == script_scene:
            return int(scene.get("index") or 0)
    for scene in scenes:
        if int(scene.get("index") or 0) == script_scene:
            return script_scene
    return 0


def default_scene_assignments(scenes: list[dict[str, Any]], package: dict[str, Any]) -> list[dict[str, Any]]:
    assigned = []
    for scene in scenes:
        item = dict(scene)
        if item.get("assignment_locked"):
            assigned.append(item)
            continue
        character = find_named(package.get("characters") or [], str(item.get("character") or ""))
        environment = find_named(package.get("environments") or [], str(item.get("environment") or ""))
        movement = find_named(package.get("movements") or [], str(item.get("movement") or ""))
        voice_name = str(item.get("voice") or (item.get("character") if str(item.get("dialogue") or "").strip() else "") or item.get("speaker") or "")
        voice = find_named(package.get("voices") or [], voice_name)
        soundtrack = find_named(package.get("soundtracks") or [], str(item.get("soundtrack") or ""))
        sfx = find_named(package.get("sfx") or [], str(item.get("sfx") or ""))
        if not item.get("character_id"):
            item["character_id"] = str((character or {}).get("id") or "")
        if not item.get("environment_id"):
            item["environment_id"] = str((environment or {}).get("id") or "")
        if not item.get("movement_id"):
            item["movement_id"] = str((movement or {}).get("id") or "")
        if not item.get("voice_id"):
            item["voice_id"] = str((voice or {}).get("id") or "")
        if not item.get("soundtrack_id"):
            item["soundtrack_id"] = str((soundtrack or {}).get("id") or "")
        if not item.get("sfx_id"):
            item["sfx_id"] = str((sfx or {}).get("id") or "")
        ids = [str(value) for value in (item.get("character_ids") or []) if str(value)]
        for name in item.get("characters") or ([item.get("character")] if item.get("character") else []):
            match = find_named(package.get("characters") or [], str(name or ""))
            if match and str(match.get("id")) not in ids:
                ids.append(str(match.get("id")))
        if item.get("character_id") and item.get("character_id") not in ids:
            ids.insert(0, str(item.get("character_id")))
        item["character_ids"] = ids
        if not item.get("speaker_id"):
            item["speaker_id"] = str(item.get("character_id") or (ids[0] if ids else ""))
        assigned.append(item)
    return assigned


def missing_assets(package: dict[str, Any]) -> list[dict[str, str]]:
    missing: list[dict[str, str]] = []
    storyboard = package.get("storyboard")
    script = package.get("script")
    scenes = list(package.get("scenes") or [])
    characters = list(package.get("characters") or [])
    if not storyboard:
        missing.append({"kind": "storyboard", "name": "Storyboard", "detail": "Import a storyboard before production."})
    if not script:
        missing.append({"kind": "script", "name": "Script", "detail": "Import a script before production."})
    if storyboard and not scenes:
        missing.append({"kind": "storyboard", "name": "Storyboard scenes", "detail": "The imported storyboard has no scenes."})

    expected_names: list[str] = []
    for name in package.get("required_cast") or REQUIRED_PRODUCTION_CAST:
        cleaned = str(name or "").strip()
        if cleaned and cleaned not in expected_names:
            expected_names.append(cleaned)
    for scene in scenes:
        names = list(scene.get("characters") or [])
        if scene.get("character"):
            names.append(scene.get("character"))
        for name in names:
            cleaned = str(name or "").strip()
            if cleaned and cleaned not in expected_names:
                expected_names.append(cleaned)
    for row in package.get("dialogue") or []:
        name = str(row.get("character") or "").strip()
        if name and name not in expected_names:
            expected_names.append(name)

    library_by_id = {str(row.get("id") or ""): row for row in characters}
    for name in expected_names:
        character = find_named(characters, name)
        if character is None:
            missing.append(
                {
                    "kind": "artwork",
                    "name": name,
                    "detail": f"Character {name} has no imported Character Library artwork. No substitute character was created.",
                }
            )
            missing.append(
                {
                    "kind": "rigging",
                    "name": name,
                    "detail": f"Character {name} has no imported rigging.",
                }
            )
            missing.append(
                {
                    "kind": "voice",
                    "name": name,
                    "detail": f"Character {name} has no imported voice.",
                }
            )
            continue
        if not character.get("image_asset_id"):
            missing.append(
                {
                    "kind": "artwork",
                    "name": str(character.get("name") or name),
                    "detail": f"Character {character.get('name') or name} has no reference image.",
                }
            )
        if not character.get("rig_id"):
            missing.append(
                {
                    "kind": "rigging",
                    "name": str(character.get("name") or name),
                    "detail": f"Character {character.get('name') or name} has no imported rigging.",
                }
            )
        if not character.get("voice_id"):
            missing.append(
                {
                    "kind": "voice",
                    "name": str(character.get("name") or name),
                    "detail": f"Character {character.get('name') or name} has no imported voice.",
                }
            )

    for character in characters:
        if not character.get("image_asset_id") and not any(
            item["kind"] == "artwork" and names_match(item["name"], str(character.get("name") or "")) for item in missing
        ):
            missing.append(
                {
                    "kind": "artwork",
                    "name": str(character.get("name") or "Character"),
                    "detail": f"Character {character.get('name') or 'Character'} has no reference image.",
                }
            )

    for scene in scenes:
        index = scene.get("index")
        assigned_ids = [str(value) for value in (scene.get("character_ids") or []) if str(value)]
        if scene.get("character_id") and scene.get("character_id") not in assigned_ids:
            assigned_ids.append(str(scene.get("character_id")))
        if not assigned_ids or any(character_id not in library_by_id for character_id in assigned_ids):
            missing.append(
                {
                    "kind": "character_assignment",
                    "name": f"Scene {index}",
                    "detail": f"Scene {index} has no Character Library assignment.",
                }
            )
        if len(assigned_ids) >= 2 and not str(scene.get("interaction") or "").strip():
            missing.append(
                {
                    "kind": "interaction",
                    "name": f"Scene {index}",
                    "detail": f"Scene {index} is missing an interaction note for the characters assigned together.",
                }
            )
        if not scene.get("environment_id"):
            env_name = str(scene.get("environment") or f"Scene {index} environment")
            missing.append(
                {
                    "kind": "environment",
                    "name": env_name,
                    "detail": f"Scene {index} is missing environment artwork or an environment assignment.",
                }
            )
        if not scene.get("movement_id"):
            move_name = str(scene.get("movement") or f"Scene {index} movement")
            missing.append(
                {
                    "kind": "movement",
                    "name": move_name,
                    "detail": f"Scene {index} is missing a movement assignment.",
                }
            )
        if not scene.get("voice_id"):
            missing.append(
                {
                    "kind": "voice",
                    "name": f"Scene {index}",
                    "detail": f"Scene {index} is missing a voice assignment.",
                }
            )
        if not scene.get("soundtrack_id"):
            missing.append(
                {
                    "kind": "soundtrack",
                    "name": f"Scene {index}",
                    "detail": f"Scene {index} is missing a soundtrack assignment.",
                }
            )

    for row in package.get("dialogue") or []:
        if not row.get("character_id"):
            missing.append(
                {
                    "kind": "dialogue_assignment",
                    "name": str(row.get("character") or "Unassigned dialogue"),
                    "detail": f"Dialogue for {row.get('character') or 'an unnamed speaker'} is not assigned to a Character Library entry.",
                }
            )

    deduped: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for item in missing:
        key = (item["kind"], item["name"], item["detail"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def production_gate(package: dict[str, Any]) -> dict[str, Any]:
    missing = missing_assets(package)
    blockers = []
    if RELEASE_STOP_ACTIVE:
        blockers.append("Release STOP is active. Movie Studio production and public release stay closed.")
    if missing:
        blockers.append("Required production assets are missing. No substitute characters or stand-in media will be created.")
    blockers.append("Paid image, video, and voice providers stay off.")
    return {
        "release_stop": RELEASE_STOP_ACTIVE,
        "production_allowed": False,
        "render_started": False,
        "publish_ready": False,
        "substitute_characters": False,
        "paid_provider_called": False,
        "missing_assets": missing,
        "blockers": blockers,
        "interface": INTERFACE,
        "supported_formats": SUPPORTED_FORMATS,
    }


def animation_engine_handoff(package: dict[str, Any]) -> dict[str, Any]:
    characters = {str(row.get("id") or ""): row for row in package.get("characters") or []}
    scenes = []
    bound = True
    for scene in package.get("scenes") or []:
        ids = [str(value) for value in (scene.get("character_ids") or []) if str(value)]
        names = []
        image_ids = []
        for character_id in ids:
            row = characters.get(character_id) or {}
            name = str(row.get("name") or "")
            if name:
                names.append(name)
            image_id = str(row.get("image_asset_id") or "")
            if image_id:
                image_ids.append(image_id)
            if not name or not image_id or row.get("substitute") is True:
                bound = False
        named = [str(name) for name in (scene.get("characters") or []) if str(name or "").strip()]
        if scene.get("character") and str(scene.get("character")) not in named:
            named.append(str(scene.get("character")))
        if named and len(names) < len(set(named)):
            bound = False
        if not ids or len(image_ids) != len(ids):
            bound = False
        scenes.append(
            {
                "index": scene.get("index"),
                "characters": names,
                "character_ids": ids,
                "image_asset_ids": image_ids,
                "speaker": str((characters.get(str(scene.get("speaker_id") or "")) or {}).get("name") or ""),
                "interaction": str(scene.get("interaction") or ""),
                "same_scene": len(names) >= 2,
                "within_staging_capacity": len(names) <= UNIFIED_JOB_CAPACITY,
                "within_branch_job_capacity": len(names) <= BRANCH_JOB_CAPACITY,
                "preset_substituted": False,
            }
        )
    if not scenes:
        bound = False
    return {
        "engine": "creative_studio_v3_unified",
        "branch_job_capacity": BRANCH_JOB_CAPACITY,
        "staging_engine_capacity": STAGING_ENGINE_CAPACITY,
        "unified_job_capacity": UNIFIED_JOB_CAPACITY,
        "capacity_tiers": list(CAPACITY_TIERS),
        "production_kinds": list(PRODUCTION_KINDS),
        "production_kind": normalize_production_kind(package.get("production_kind")),
        "preset_cartoon_capacity": PRESET_CARTOON_CAPACITY,
        "imported_reference_images_used_by_engine": True,
        "preset_substitution": False,
        "required_cast": list(package.get("required_cast") or REQUIRED_PRODUCTION_CAST),
        "scenes": scenes,
        "render_started": False,
        "compatible": bound and all(row["within_branch_job_capacity"] for row in scenes),
        "rollback": {
            "staging_branch": ROLLBACK_STAGING_BRANCH,
            "staging_commit": ROLLBACK_STAGING_COMMIT,
        },
        "compatibility_notes": [
            "The imported-character renderer accepts progressive scene sizes of 12, 25, 50, 100, and 500, and larger casts when available memory allows.",
            "Preset talking-cartoon designs stay limited to the original preset cast. Imported Character Library workflows are not capped at two or six characters.",
            "Owner validation encoding writes a local MP4 and does not lift Release STOP.",
            "Imported Character Library images are the renderer source. Preset cartoon characters are not substituted.",
            "Mahyen, Issa, and Yeawon stay unbound until the owner imports their actual artwork.",
            "Release STOP keeps production closed. Binding a render plan does not start a movie render.",
        ],
    }


def public_formats() -> dict[str, Any]:
    return {
        "interface": INTERFACE,
        "supported_formats": SUPPORTED_FORMATS,
        "release_stop": RELEASE_STOP_ACTIVE,
        "production_allowed": False,
    }
