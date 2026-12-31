"""Isolated Director V2 media library.

Copies Studio ingest/ownership patterns onto isolated session storage.
Never calls get_service, SessionLocal, or shared Creative media roots.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from app.core.nova.creative_studio.director_isolated import isolated_media_root, isolated_session_root
from app.core.nova.creative_studio.director_media import (
    DirectorMediaError,
    load_font,
    probe_media,
    sha256_file,
)
from app.core.nova.creative_studio.director_protect import assert_fixture_is_original, assert_not_protected
from app.core.nova.creative_studio.models import new_id

def _director_error(code: str, message: str, *, http_status: int = 400):
    from app.core.nova.creative_studio.director import DirectorError

    raise DirectorError(code, message, http_status=http_status)


LIBRARY_ROLES = (
    "product",
    "presenter",
    "background",
    "character",
    "footage",
    "soundtrack",
    "sfx",
    "narration",
    "character_rig",
    "word_timing",
)

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".webm"}
AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a"}
RIG_SUFFIXES = {".json"}

ROLE_SPEC: dict[str, dict[str, Any]] = {
    "product": {"suffixes": IMAGE_SUFFIXES, "max_bytes": 15 * 1024 * 1024, "kind": "image"},
    "presenter": {"suffixes": IMAGE_SUFFIXES, "max_bytes": 15 * 1024 * 1024, "kind": "image"},
    "background": {"suffixes": IMAGE_SUFFIXES, "max_bytes": 15 * 1024 * 1024, "kind": "image"},
    "character": {"suffixes": IMAGE_SUFFIXES, "max_bytes": 15 * 1024 * 1024, "kind": "image"},
    "footage": {"suffixes": VIDEO_SUFFIXES, "max_bytes": 80 * 1024 * 1024, "kind": "video"},
    "soundtrack": {"suffixes": AUDIO_SUFFIXES, "max_bytes": 12 * 1024 * 1024, "kind": "audio"},
    "sfx": {"suffixes": AUDIO_SUFFIXES, "max_bytes": 12 * 1024 * 1024, "kind": "audio"},
    "narration": {"suffixes": AUDIO_SUFFIXES, "max_bytes": 12 * 1024 * 1024, "kind": "audio"},
    "character_rig": {"suffixes": RIG_SUFFIXES, "max_bytes": 1024 * 1024, "kind": "json"},
    "word_timing": {"suffixes": RIG_SUFFIXES, "max_bytes": 1024 * 1024, "kind": "json"},
}

# Any one of these roles satisfies an imported-quality preview for the category.
CATEGORY_ANY_ROLES: dict[str, tuple[str, ...]] = {
    "social_media_video": ("product", "presenter", "footage"),
    "business_commercial": ("product", "presenter", "footage"),
    "childrens_story": ("character", "background", "product"),
    "educational_cartoon": ("character", "background", "product"),
    "music_video": ("soundtrack", "footage", "product"),
    "original_soundtrack": ("soundtrack", "narration"),
    "movie": ("character", "background", "product", "footage"),
    "business_production_package": ("product", "presenter", "footage"),
    "image_production": ("product", "presenter", "character", "background"),
}


def library_dir(session: dict[str, Any]) -> Path:
    owner = str(session.get("owner_id") or "owner")
    session_id = str(session.get("id") or "session")
    folder = isolated_media_root() / owner / session_id / "library"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _safe_name(filename: str) -> str:
    raw = Path(str(filename or "asset")).name
    suffix = Path(raw).suffix.lower()[:8]
    stem = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in Path(raw).stem)[:72]
    return (stem or "asset") + suffix


def _contained_path(path: Path, *, owner_id: str) -> Path:
    try:
        resolved = path.resolve()
    except OSError as exc:
        _director_error("NOT_FOUND", "Director library file not found", http_status=404)
    media = isolated_media_root().resolve()
    sessions = isolated_session_root().resolve()
    if resolved.is_symlink() or path.is_symlink():
        _director_error("SHARED_STORAGE_REFUSED", "Director library files cannot be symlinks.", http_status=403)
    in_media = resolved.is_relative_to(media)
    in_sessions = resolved.is_relative_to(sessions)
    if str(owner_id) not in resolved.parts or not (in_media or in_sessions):
        _director_error(
            "SHARED_STORAGE_REFUSED",
            "Director library files stay inside isolated synthetic storage.",
            http_status=403,
        )
    if not resolved.is_file():
        _director_error("NOT_FOUND", "Director library file not found", http_status=404)
    return resolved


def library_rows(session: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(row) for row in session.get("library") or [] if isinstance(row, dict)]


def assigned_asset(session: dict[str, Any], role: str) -> dict[str, Any] | None:
    for row in reversed(library_rows(session)):
        if str(row.get("role") or "") == role and (row.get("path") or row.get("id")):
            return row
    plan = session.get("plan") or {}
    wanted = None
    for item in plan.get("brand_assets") or []:
        if isinstance(item, dict) and str(item.get("role") or "") == role:
            wanted = str(item.get("asset_id") or "")
    audio = plan.get("audio") or {}
    if role in {"soundtrack", "sfx", "narration"} and audio.get(f"{role}_asset_id"):
        wanted = str(audio.get(f"{role}_asset_id"))
    if not wanted:
        return None
    for row in library_rows(session):
        if str(row.get("id") or "") == wanted and str(row.get("role") or "") == role:
            return row
    return None


def resolved_role_path(session: dict[str, Any], role: str) -> Path | None:
    row = assigned_asset(session, role)
    if not row or not row.get("path"):
        return None
    try:
        path = _contained_path(Path(str(row["path"])), owner_id=str(session.get("owner_id") or ""))
    except Exception as exc:
        from app.core.nova.creative_studio.director import DirectorError as IsolatedDirectorError

        if isinstance(exc, IsolatedDirectorError):
            _director_error(
                "MEDIA_UNUSABLE",
                f"The {role} file is missing or unreadable. Import a replacement, then start preview again.",
                http_status=409,
            )
        raise
    return path


def imported_bundle(session: dict[str, Any]) -> dict[str, Path]:
    bundle: dict[str, Path] = {}
    for role in LIBRARY_ROLES:
        path = resolved_role_path(session, role)
        if path is not None:
            bundle[role] = path
    return bundle


def imported_quality_class(session: dict[str, Any]) -> str:
    bundle = imported_bundle(session)
    if any(role in bundle for role in ("product", "presenter", "character", "background", "footage", "soundtrack", "narration")):
        return "user_imported"
    return "draft_placeholder"


def recommended_missing(session: dict[str, Any]) -> list[str]:
    category = str(session.get("category") or "")
    wanted = CATEGORY_ANY_ROLES.get(category) or ()
    if not wanted:
        return []
    bundle = imported_bundle(session)
    if any(role in bundle for role in wanted):
        return []
    labels = ", ".join(wanted)
    return [f"original {labels} file (import one, or continue a labeled draft placeholder)"]


def ingest_bytes(
    session: dict[str, Any],
    *,
    data: bytes,
    filename: str,
    role: str,
    authorized: bool,
) -> dict[str, Any]:
    chosen = str(role or "").strip().lower()
    if chosen not in ROLE_SPEC:
        _director_error("INVALID_ROLE", "Choose a library role such as product, presenter, soundtrack, or footage.")
    if not authorized:
        _director_error(
            "RIGHTS_REQUIRED",
            "Confirm this file is original or rights-cleared before importing it into Director.",
            http_status=409,
        )
    spec = ROLE_SPEC[chosen]
    suffix = Path(str(filename or "")).suffix.lower() or Path(_safe_name(filename)).suffix.lower()
    name = _safe_name(filename)
    if suffix not in spec["suffixes"]:
        _director_error(
            "UNSUPPORTED_FORMAT",
            f"{chosen} files must be one of: {', '.join(sorted(spec['suffixes']))}.",
        )
    if not data or len(data) > int(spec["max_bytes"]):
        _director_error(
            "MEDIA_TOO_LARGE",
            f"{chosen} files must be between 1 byte and {int(spec['max_bytes']) // (1024 * 1024)} MB.",
        )
    assert_fixture_is_original(name, filename, session.get("title"), session.get("prompt"))
    assert_not_protected(
        project_id=session.get("studio_project_id"),
        title=session.get("title"),
        extra_text=f"{filename} {name} {session.get('prompt') or ''}",
        operation="director_library_ingest",
    )
    parsed_rig = None
    parsed_timing = None
    if spec["kind"] == "image":
        _verify_image(data)
    elif spec["kind"] == "json" and chosen == "word_timing":
        parsed_timing = parse_word_timing(data)
    elif spec["kind"] == "json":
        parsed_rig = parse_character_rig(data)
    asset_id = new_id("clib")
    dest = library_dir(session) / f"{asset_id}_{name}"
    dest.write_bytes(data)
    resolved = _contained_path(dest, owner_id=str(session.get("owner_id") or ""))
    if spec["kind"] in {"audio", "video"}:
        _verify_av(resolved, kind=spec["kind"], role=chosen)
    row = {
        "id": asset_id,
        "role": chosen,
        "name": name,
        "path": str(resolved),
        "suffix": suffix,
        "kind": spec["kind"],
        "size_bytes": resolved.stat().st_size,
        "sha256": sha256_file(resolved),
        "authorized": True,
        "quality_class": "user_imported",
        "owner_id": session.get("owner_id"),
        "session_id": session.get("id"),
    }
    if parsed_rig is not None:
        row["rig"] = parsed_rig
    if parsed_timing is not None:
        row["word_timing"] = parsed_timing
        row["phoneme_accurate"] = True
        row["lip_sync"] = False
        row["singing"] = False
        row["alignment_source"] = "owner_provided"
    existing = [item for item in library_rows(session) if str(item.get("role") or "") != chosen]
    existing.append(row)
    session["library"] = existing
    _bind_plan(session, row)
    return row


def _unbind_role(session: dict[str, Any], role: str, *, keep_id: str | None = None) -> None:
    plan = session.setdefault("plan", {})
    plan["brand_assets"] = [
        item
        for item in (plan.get("brand_assets") or [])
        if not (
            isinstance(item, dict)
            and str(item.get("role") or "") == role
            and (keep_id is None or str(item.get("asset_id") or "") != keep_id)
        )
    ]
    if role in {"soundtrack", "sfx", "narration"}:
        audio = plan.setdefault("audio", {})
        current = str(audio.get(f"{role}_asset_id") or "")
        if keep_id is None or current != keep_id:
            audio.pop(f"{role}_asset_id", None)
        if role == "soundtrack" and audio.get("soundtrack") == "imported_original" and keep_id is None:
            audio.pop("soundtrack", None)


def _bind_plan(session: dict[str, Any], row: dict[str, Any]) -> None:
    plan = session.setdefault("plan", {})
    role = str(row.get("role") or "")
    _unbind_role(session, role, keep_id=str(row.get("id") or "") or None)
    assets = [item for item in (plan.get("brand_assets") or []) if not (isinstance(item, dict) and item.get("role") == role)]
    assets.append({"asset_id": row["id"], "role": role, "name": row.get("name")})
    plan["brand_assets"] = assets
    if role in {"soundtrack", "sfx", "narration"}:
        audio = plan.setdefault("audio", {})
        audio[f"{role}_asset_id"] = row["id"]
        if role == "soundtrack":
            audio["soundtrack"] = "imported_original"


def _verify_image(data: bytes) -> None:
    from io import BytesIO

    try:
        image = Image.open(BytesIO(data))
        image.load()
    except Exception as exc:  # noqa: BLE001 — invalid customer bytes
        _director_error("INVALID_IMAGE", "That image could not be opened. Use PNG, JPEG, or WebP.")
    width, height = image.size
    if width < 64 or height < 64:
        _director_error("IMAGE_TOO_SMALL", "Imported stills must be at least 64×64 pixels.")


def _verify_av(path: Path, *, kind: str, role: str) -> None:
    try:
        probe = probe_media(path)
    except DirectorMediaError:
        path.unlink(missing_ok=True)
        _director_error(
            "MEDIA_UNUSABLE",
            f"The {role} file could not be read. Import a replacement {kind} file.",
            http_status=409,
        )
    needed = "video" if kind == "video" else "audio"
    if not probe.get(needed):
        path.unlink(missing_ok=True)
        _director_error(
            "MEDIA_UNUSABLE",
            f"The {role} file has no usable {needed} stream. Import a replacement, then continue.",
            http_status=409,
        )


def public_library(session: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in library_rows(session):
        public = {key: row.get(key) for key in ("id", "role", "name", "kind", "size_bytes", "quality_class", "authorized")}
        public["download"] = f"/api/nova/creative/director/v2/sessions/{session['id']}/library/{row.get('id')}"
        rows.append(public)
    return rows


def library_file(session: dict[str, Any], asset_id: str) -> Path:
    wanted = str(asset_id or "").strip()
    for row in library_rows(session):
        if str(row.get("id") or "") == wanted:
            return _contained_path(Path(str(row.get("path") or "")), owner_id=str(session.get("owner_id") or ""))
    _director_error("NOT_FOUND", "Director library file not found", http_status=404)


def write_fictional_product_still(path: Path, *, kind: str, title: str) -> Path:
    """Original geometric product stills for isolated tests. Not Magical Forest art."""
    assert_fixture_is_original(title, kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (640, 640), (32, 40, 48))
    draw = ImageDraw.Draw(image)
    if kind == "lamp":
        draw.rectangle((0, 420, 640, 640), fill=(48, 40, 32))
        draw.ellipse((220, 80, 420, 280), fill=(252, 210, 96))
        draw.rectangle((300, 250, 340, 480), fill=(120, 84, 48))
        draw.rectangle((250, 470, 390, 520), fill=(88, 64, 40))
    elif kind == "kettle":
        draw.ellipse((160, 180, 480, 500), fill=(168, 176, 184))
        draw.polygon(((480, 280), (580, 250), (560, 330), (480, 340)), fill=(140, 148, 156))
        draw.rectangle((300, 120, 340, 190), fill=(120, 88, 56))
        draw.ellipse((280, 90, 360, 140), fill=(120, 88, 56))
    elif kind == "character":
        draw.ellipse((220, 120, 420, 320), fill=(216, 140, 88))
        draw.ellipse((250, 300, 390, 560), fill=(88, 140, 168))
    else:
        draw.rectangle((80, 80, 560, 560), fill=(120, 148, 96))
        draw.rectangle((200, 200, 440, 520), fill=(88, 64, 48))
    draw.text((24, 24), title[:40], fill=(250, 248, 242), font=load_font(22))
    image.save(path, format="PNG")
    return path


def write_fictional_footage(path: Path, *, still: Path, seconds: float = 1.2) -> Path:
    """Loop an original still into a short isolated MP4. Not Magical Forest footage."""
    from app.core.nova.creative_studio.director_media import DirectorMediaError, _ffmpeg

    assert_fixture_is_original(path.name, still.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _ffmpeg()
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-i",
            str(still),
            "-t",
            f"{float(seconds):.3f}",
            "-r",
            "12",
            "-vf",
            "scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-g",
            "12",
            "-keyint_min",
            "12",
            "-an",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0 or not path.is_file():
        raise DirectorMediaError("ENCODE_FAILED", (result.stderr or "ffmpeg still-to-footage failed")[-400:])
    return path


ALLOWED_RIG_JOINTS = ("head", "torso", "arm_l", "arm_r", "leg_l", "leg_r", "mouth")


def parse_character_rig(data: bytes | dict[str, Any] | Path) -> dict[str, Any]:
    """Validate an isolated fictional rig. Not Magical Forest. Not a photoreal skeleton."""
    payload: dict[str, Any]
    if isinstance(data, Path):
        try:
            payload = json.loads(data.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            _director_error("INVALID_RIG", "Character rig JSON could not be read.")
    elif isinstance(data, (bytes, bytearray)):
        try:
            payload = json.loads(bytes(data).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            _director_error("INVALID_RIG", "Character rig JSON could not be read.")
    elif isinstance(data, dict):
        payload = data
    else:
        _director_error("INVALID_RIG", "Character rig JSON could not be read.")
    if not isinstance(payload, dict):
        _director_error("INVALID_RIG", "Character rig JSON must be an object with joints.")
    name = str(payload.get("name") or payload.get("character") or "Cast").strip()[:40]
    raw_joints = payload.get("joints")
    if not isinstance(raw_joints, list) or not raw_joints:
        _director_error("INVALID_RIG", "Character rig needs a joints list such as head, torso, arm_l, arm_r, leg_l, leg_r, mouth.")
    joints = []
    for item in raw_joints:
        token = str(item or "").strip().lower().replace("-", "_")
        if token in ALLOWED_RIG_JOINTS and token not in joints:
            joints.append(token)
    if not joints:
        _director_error("INVALID_RIG", "Character rig joints must include at least one of head, torso, arm_l, arm_r, leg_l, leg_r, mouth.")
    return {
        "name": name,
        "joints": joints,
        "applied": True,
        "lip_sync": False,
        "mouth_cues": "timed_scene_windows",
    }


def parse_word_timing(data: bytes | dict[str, Any] | Path) -> list[dict[str, Any]]:
    """Owner-provided word/viseme windows. Not a live aligner and not singing."""
    payload: Any
    if isinstance(data, Path):
        try:
            payload = json.loads(data.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            _director_error("INVALID_WORD_TIMING", "Word timing JSON could not be read.")
    elif isinstance(data, (bytes, bytearray)):
        try:
            payload = json.loads(bytes(data).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            _director_error("INVALID_WORD_TIMING", "Word timing JSON could not be read.")
    elif isinstance(data, dict):
        payload = data
    elif isinstance(data, list):
        payload = {"words": data}
    else:
        _director_error("INVALID_WORD_TIMING", "Word timing JSON could not be read.")
    rows = payload.get("words") or payload.get("cues") or payload.get("visemes") if isinstance(payload, dict) else payload
    if not isinstance(rows, list) or not rows:
        _director_error("INVALID_WORD_TIMING", "Word timing needs a words, cues, or visemes list with start/end times.")
    parsed: list[dict[str, Any]] = []
    for item in rows[:400]:
        if not isinstance(item, dict):
            continue
        try:
            start = float(item.get("start") if item.get("start") is not None else item.get("t") or 0.0)
            end = float(item.get("end") if item.get("end") is not None else start + 0.12)
        except (TypeError, ValueError):
            continue
        if end <= start:
            continue
        parsed.append(
            {
                "start": round(start, 3),
                "end": round(end, 3),
                "word": str(item.get("word") or item.get("text") or "")[:40],
                "viseme": str(item.get("viseme") or item.get("shape") or "wide")[:12],
            }
        )
    if not parsed:
        _director_error("INVALID_WORD_TIMING", "Word timing rows need numeric start/end windows.")
    return parsed


def draw_imported_frame(
    *,
    width: int,
    height: int,
    title: str,
    caption: str,
    cta: str = "",
    product: Image.Image | None = None,
    background: Image.Image | None = None,
    character_stills: list[Image.Image] | None = None,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]] = ((24, 48, 72), (196, 140, 64)),
    shot_index: int = 0,
    shot_count: int = 1,
    t: float = 0.0,
    mouth: float = 0.08,
    rig: dict[str, Any] | None = None,
    characters: list[dict[str, Any]] | None = None,
) -> Image.Image:
    """Composite imported stills with measured wrap. Not photoreal. Not Magical Forest."""
    from app.core.nova.creative_studio.director_motion import (
        _draw_character,
        clamp_overlay_bars,
        safe_cast_slots,
        speaker_index_for_caption,
        text_line_step,
        wrap_text_to_width,
    )

    assert_fixture_is_original(title, caption, cta)
    width = max(320, int(width) - int(width) % 2)
    height = max(240, int(height) - int(height) % 2)
    shift = (shot_index % 5 - 2) * 14
    pal0 = tuple(max(0, min(255, c + shift)) for c in palette[0])
    pal1 = tuple(max(0, min(255, c - shift // 2)) for c in palette[1])
    canvas = Image.new("RGB", (width, height), pal0)
    draw = ImageDraw.Draw(canvas)
    pan = int(18 * math.sin(t * 0.45 + shot_index))
    layout = int(shot_index) % 5
    for y in range(height):
        mix = y / max(1, height - 1)
        if layout == 2:
            mix = 1.0 - mix
        color = tuple(int(pal0[i] * (1 - mix) + pal1[i] * mix) for i in range(3))
        draw.line((0, y, width, y), fill=color)
    if background is not None:
        bg = background.convert("RGB")
        bg.thumbnail((width, height), Image.Resampling.LANCZOS)
        bg_x = (width - bg.size[0]) // 2 + (pan if layout != 3 else -pan)
        bg_y = (height - bg.size[1]) // 2
        if layout == 4:
            bg_y = max(0, bg_y - height // 12)
        canvas.paste(bg, (bg_x, bg_y))
    hero = product
    extras = list(character_stills or [])
    if hero is None and extras:
        hero = extras[0]
        extras = extras[1:]
    if extras and layout == 3:
        extras, hero_swap = extras[1:], extras[0]
        if hero is not None:
            extras = [hero] + extras
        hero = hero_swap
    if hero is not None:
        still = hero.convert("RGB")
        if layout == 1:
            box_w, box_h = int(width * 0.88), int(height * 0.58)
        elif layout in {2, 3}:
            box_w, box_h = int(width * 0.46), int(height * 0.50)
        elif layout == 4:
            box_w, box_h = int(width * 0.40), int(height * 0.34)
        else:
            box_w, box_h = int(width * 0.62), int(height * 0.48)
        still.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
        bob = int(6 * math.sin(t * 0.9 + shot_index))
        if layout == 2:
            hero_x = max(8, int(width * 0.06) + pan)
        elif layout == 3:
            hero_x = min(width - still.size[0] - 8, int(width * 0.50) - pan)
        else:
            hero_x = (width - still.size[0]) // 2 + pan
        hero_y = int(height * (0.16 if layout != 4 else 0.22)) + bob
        canvas.paste(still, (hero_x, hero_y))
    for index, extra in enumerate(extras[:3]):
        chip = extra.convert("RGB")
        chip.thumbnail((int(width * 0.16), int(height * 0.16)), Image.Resampling.LANCZOS)
        chip_x = 20 + index * (chip.size[0] + 10)
        if layout == 2:
            chip_x = width - 20 - (index + 1) * (chip.size[0] + 10)
        canvas.paste(chip, (chip_x, int(height * 0.54)))
    margin = max(14, width // 36)
    usable = max(40, width - margin * 2 - 4)

    def _fit(text: str, start: int, minimum: int, rows: int) -> tuple[Any, list[str]]:
        size = start
        font = load_font(size)
        lines = wrap_text_to_width(draw, text, font, usable, rows)
        while size > minimum and any("…" in line for line in lines):
            size -= 1
            font = load_font(size)
            lines = wrap_text_to_width(draw, text, font, usable, rows)
        if any("…" in line for line in lines) and rows < 3 and height >= 360:
            return _fit(text, start, minimum, 3)
        return font, lines

    fit_rows = 2 if height >= 320 else 1
    title_font, title_lines = _fit(title, max(15, min(28, height // 22)), 13, fit_rows)
    cap_font, cap_lines = _fit(caption, max(13, min(24, height // 24)), 12, fit_rows)
    cta_font, cta_lines = _fit(cta, max(12, min(20, height // 28)), 11, fit_rows) if cta else (load_font(12), [])
    title_h = text_line_step(draw, title_font, minimum=max(18, height // 28))
    cap_h = text_line_step(draw, cap_font, minimum=max(18, height // 30))
    cta_h = text_line_step(draw, cta_font, minimum=max(18, height // 30))
    bar_h = 10 + len(title_lines) * title_h + 10
    bar_h = max(bar_h, min(56, max(24, height // 8)))
    footer_h = 10 + len(cap_lines) * cap_h + len(cta_lines) * cta_h + 8
    cap_top = max(bar_h + 8, height - footer_h)
    caption_bar = height - cap_top
    bar_h, caption_bar = clamp_overlay_bars(height, bar_h, caption_bar)
    cap_top = height - caption_bar
    if rig:
        from app.core.nova.creative_studio.director_motion import visible_cast

        fallback_name = (rig.get("name") if isinstance(rig, dict) else None) or "Cast"
        cast, _extras = visible_cast(characters or [{"name": fallback_name, "color": (216, 140, 88)}])
        n = max(1, len(cast))
        interacting = n >= 2 and (shot_index % 2 == 1)
        speaker_index = speaker_index_for_caption(caption, cast)
        heights = []
        for character in cast:
            try:
                heights.append(float(character.get("relative_height") or 1.0))
            except (TypeError, ValueError):
                heights.append(1.0)
        slots = safe_cast_slots(n, width=width, height=height, title_bar=bar_h, caption_bar=caption_bar, relative_heights=heights)
        for index, character in enumerate(cast):
            color = character.get("color") or (88, 140, 168)
            if not (isinstance(color, (list, tuple)) and len(color) == 3):
                color = (88, 140, 168)
            slot = slots[index]
            sway = int(3 * math.sin(t * 0.7 + index))
            cx = int(slot["cx"]) + sway
            cy = int(slot["cy"])
            scale = int(slot["scale"])
            facing = 1 if sway >= 0 else -1
            speaker = speaker_index == index if speaker_index is not None else index == shot_index % n
            _draw_character(
                draw,
                cx=cx,
                cy=cy,
                scale=scale,
                color=tuple(int(c) for c in color),
                t=t + index * 0.37,
                mouth=mouth if speaker else mouth * 0.18,
                facing=facing,
                interacting=interacting and speaker,
            )
    draw.rectangle((0, 0, width, bar_h), fill=(16, 14, 12))
    y = 8
    for line in title_lines:
        if y + title_h > bar_h:
            break
        draw.text((margin, y), line, fill=(250, 248, 242), font=title_font)
        y += title_h
    draw.rectangle((0, cap_top, width, height), fill=(16, 14, 12))
    y = cap_top + 6
    for line in cap_lines:
        if y + cap_h > height:
            break
        draw.text((margin, y), line, fill=(250, 248, 242), font=cap_font)
        y += cap_h
    for line in cta_lines:
        if y + cta_h > height:
            break
        draw.text((margin, y), line, fill=(244, 213, 141), font=cta_font)
        y += cta_h
    return canvas


def compose_imported_poster(
    output: Path,
    *,
    width: int,
    height: int,
    title: str,
    caption: str,
    cta: str = "",
    product: Path | None = None,
    background: Path | None = None,
    characters: list[Path] | None = None,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]] = ((24, 48, 72), (196, 140, 64)),
    shot_index: int = 0,
    rig: dict[str, Any] | None = None,
) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    product_img = Image.open(product).convert("RGB") if product and product.is_file() else None
    background_img = Image.open(background).convert("RGB") if background and background.is_file() else None
    char_imgs = [Image.open(path).convert("RGB") for path in (characters or []) if path.is_file()]
    canvas = draw_imported_frame(
        width=width,
        height=height,
        title=title,
        caption=caption,
        cta=cta,
        product=product_img,
        background=background_img,
        character_stills=char_imgs,
        palette=palette,
        shot_index=shot_index,
        rig=rig,
    )
    canvas.save(output, format="PNG")
    return output


def encode_imported_footage(
    *,
    footage: Path,
    audio_path: Path | None,
    output: Path,
    seconds: float,
    width: int,
    height: int,
) -> dict[str, Any]:
    from app.core.nova.creative_studio.director_media import _ffmpeg

    duration = float(seconds)
    if duration <= 0:
        raise DirectorMediaError("DURATION_INVALID", "Imported footage duration must be positive.")
    clock = f"{duration:.3f}"
    output.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _ffmpeg()
    cmd = [ffmpeg, "-y", "-stream_loop", "-1", "-t", clock, "-i", str(footage)]
    if audio_path is not None:
        cmd.extend(["-t", clock, "-i", str(audio_path)])
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps=12,format=yuv420p,"
        f"trim=duration={clock},setpts=PTS-STARTPTS"
    )
    cmd.extend(
        [
            "-t",
            clock,
            "-vf",
            vf,
            "-map",
            "0:v:0",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-g",
            "12",
            "-keyint_min",
            "12",
            "-movflags",
            "+faststart",
        ]
    )
    if audio_path is not None:
        cmd.extend(
            ["-map", "1:a:0", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k", "-shortest"]
        )
    else:
        cmd.extend(["-an"])
    cmd.append(str(output))
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=max(90, int(seconds) + 60))
    if result.returncode != 0 or not output.is_file():
        raise DirectorMediaError("ENCODE_FAILED", (result.stderr or "ffmpeg footage encode failed")[-800:])
    probe = probe_media(output)
    probe.update(
        {
            "ok": True,
            "render_mode": "imported_footage_composite",
            "quality_class": "user_imported",
            "genuine_photoreal_motion": False,
            "lip_sync": False,
            "paid_provider_charges": False,
        }
    )
    return probe
