"""Articulated cutout animation from original imported character pixels.

Whole-image rotation, bobbing, or lateral sway is not character animation.
This module splits the original sprite into head, torso, arms, and legs, then
poses those parts for walking, turning, gestures, blinking, expressions, and
speech-driven mouths. Original RGB values stay intact.
"""

from __future__ import annotations

import math
from typing import Any

from PIL import Image, ImageChops, ImageDraw

# Fractions of the opaque bounding box: y0, y1, x0, x1.
# Regions tile the box with no gaps and no overlap.
PART_REGIONS = {
    "head": (0.00, 0.30, 0.00, 1.00),
    "left_arm": (0.30, 0.62, 0.00, 0.32),
    "torso": (0.30, 0.62, 0.32, 0.68),
    "right_arm": (0.30, 0.62, 0.68, 1.00),
    "left_leg": (0.62, 1.00, 0.00, 0.50),
    "right_leg": (0.62, 1.00, 0.50, 1.00),
}
PART_PIVOTS = {
    "head": (0.50, 0.92),
    "torso": (0.50, 0.12),
    "left_arm": (0.82, 0.12),
    "right_arm": (0.18, 0.12),
    "left_leg": (0.50, 0.08),
    "right_leg": (0.50, 0.08),
}
VISEME_OPEN = {
    "rest": 0.0,
    "closed": 0.18,
    "narrow": 0.38,
    "open": 0.92,
    "round": 0.70,
    "wide": 1.0,
}


def _union_box(
    first: tuple[int, int, int, int],
    second: tuple[int, int, int, int] | None,
) -> tuple[int, int, int, int]:
    if not second:
        return first
    return (
        min(first[0], second[0]),
        min(first[1], second[1]),
        max(first[2], second[2]),
        max(first[3], second[3]),
    )


def _face_edit_box(before: Image.Image, after: Image.Image) -> tuple[int, int, int, int] | None:
    """Pixels changed by blink, viseme, or expression belong with the head."""
    return ImageChops.difference(before, after).getbbox()


def _changed_mask(before: Image.Image, after: Image.Image) -> Image.Image:
    return ImageChops.difference(before, after).convert("L").point(lambda value: 255 if value else 0)


def _head_piece_with_face(
    source: Image.Image,
    original: Image.Image,
    head_box: tuple[int, int, int, int],
    face_box: tuple[int, int, int, int] | None,
) -> tuple[Image.Image, tuple[int, int]]:
    """Carry the head, plus only the pixels the face edit actually changed."""
    box = _union_box(head_box, face_box) if face_box else head_box
    piece, origin = _extract_part(source, box, None)
    if not face_box:
        return piece, origin
    changed = _changed_mask(original, source)
    kept = piece.copy()
    px = kept.load()
    mask = changed.load()
    for y in range(kept.height):
        for x in range(kept.width):
            sx, sy = origin[0] + x, origin[1] + y
            inside_head = head_box[0] <= sx < head_box[2] and head_box[1] <= sy < head_box[3]
            if not inside_head and not mask[sx, sy]:
                r, g, b, _a = px[x, y]
                px[x, y] = (r, g, b, 0)
    return kept, origin


def _clear_changed_pixels(
    piece: Image.Image,
    origin: tuple[int, int],
    changed: Image.Image,
) -> Image.Image:
    cleared = piece.copy()
    px = cleared.load()
    mask = changed.load()
    for y in range(cleared.height):
        for x in range(cleared.width):
            sx, sy = origin[0] + x, origin[1] + y
            if 0 <= sx < changed.width and 0 <= sy < changed.height and mask[sx, sy]:
                r, g, b, _a = px[x, y]
                px[x, y] = (r, g, b, 0)
    return cleared


def _opaque_bbox(sprite: Image.Image) -> tuple[int, int, int, int]:
    box = sprite.getchannel("A").getbbox()
    if box:
        return box
    return (0, 0, sprite.width, sprite.height)


def _clamp_box(sprite: Image.Image, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    left, top, right, bottom = box
    left = max(0, min(left, sprite.width - 1))
    top = max(0, min(top, sprite.height - 1))
    right = max(left + 1, min(right, sprite.width))
    bottom = max(top + 1, min(bottom, sprite.height))
    return left, top, right, bottom


def _row_span(sprite: Image.Image, y: int, left: int, right: int) -> tuple[int, int, int] | None:
    alpha = sprite.getchannel("A")
    xs = [x for x in range(left, right) if alpha.getpixel((x, y)) > 20]
    if len(xs) < 4:
        return None
    return xs[-1] - xs[0] + 1, xs[0], xs[-1] + 1


def _central_run(sprite: Image.Image, y: int, left: int, right: int) -> tuple[int, int, int] | None:
    """Opaque run through the figure center. Side props and raised arms stay out."""
    alpha = sprite.getchannel("A")
    center = (left + right) // 2
    runs: list[tuple[int, int]] = []
    start = None
    for x in range(left, right):
        on = alpha.getpixel((x, y)) > 20
        if on and start is None:
            start = x
        elif not on and start is not None:
            runs.append((start, x))
            start = None
    if start is not None:
        runs.append((start, right))
    if not runs:
        return None
    chosen = min(runs, key=lambda run: 0 if run[0] <= center < run[1] else min(abs(run[0] - center), abs(run[1] - 1 - center)))
    if chosen[1] - chosen[0] < 4:
        return None
    return chosen[1] - chosen[0], chosen[0], chosen[1]


def _opaque_ratio(sprite: Image.Image) -> float:
    alpha = sprite.getchannel("A")
    opaque = sum(1 for value in alpha.tobytes() if value > 20)
    return opaque / float(max(1, sprite.width * sprite.height))


def _torso_span(sprite: Image.Image, bbox: tuple[int, int, int, int]) -> tuple[int, int]:
    """Use the chest. Opaque slabs keep a fractional cut so the sides can still articulate."""
    left, top, right, bottom = bbox
    height = max(1, bottom - top)
    width = max(1, right - left)
    fallback = (left + int(0.32 * width), left + int(0.68 * width))
    if _opaque_ratio(sprite) >= 0.92:
        return fallback
    samples = []
    for y in range(top + int(0.24 * height), top + max(int(0.24 * height) + 1, int(0.70 * height))):
        central = _central_run(sprite, y, left, right)
        outer = _row_span(sprite, y, left, right)
        if central and outer:
            samples.append((y, central, outer))
    if not samples:
        return fallback
    neck_band = [row for row in samples if row[0] <= top + int(0.40 * height)]
    neck_y, neck_span = (
        min(neck_band, key=lambda row: row[1][0])[0:2] if neck_band else (top + int(0.30 * height), (width, left, right))
    )
    chest_limit = top + int(0.68 * height)
    body = [(y, central, outer) for y, central, outer in samples if neck_y < y <= chest_limit]
    if not body:
        return fallback
    max_outer = max(outer[0] for _y, _central, outer in body)
    jump = max(6, int(max_outer * 0.16))
    arm_rows = [y for y, _central, outer in body if outer[0] > max_outer - jump]
    narrower = [
        central
        for y, central, outer in body
        if outer[0] <= max_outer - jump and central[0] > neck_span[0] + 2 and (not arm_rows or y > min(arm_rows) - 1)
    ]
    below_arms = [
        central
        for y, central, outer in body
        if arm_rows and y > max(arm_rows) and outer[0] <= max_outer - jump and central[0] > neck_span[0] + 2
    ]
    if below_arms:
        chest = max(below_arms, key=lambda span: span[0])
    elif narrower:
        chest = max(narrower, key=lambda span: span[0])
    else:
        chest = max((central for _y, central, _outer in body), key=lambda span: span[0])
    if chest[0] >= int(width * 0.90) and _opaque_ratio(sprite) >= 0.55:
        return fallback
    return chest[1], chest[2]


def _head_span(sprite: Image.Image, bbox: tuple[int, int, int, int], neck: int) -> tuple[int, int]:
    """Head width comes from the central face runs, not raised arms or props."""
    left, top, right, _bottom = bbox
    spans = []
    for y in range(top, max(top + 1, neck)):
        span = _central_run(sprite, y, left, right)
        if span:
            spans.append(span)
    if not spans:
        return left, right
    return min(span[1] for span in spans), max(span[2] for span in spans)


def _part_boxes(sprite: Image.Image, bbox: tuple[int, int, int, int]) -> dict[str, tuple[int, int, int, int]]:
    """Cut the figure at the detected torso so rotating arms do not carry body pixels."""
    left, top, right, bottom = bbox
    height = max(1, bottom - top)
    neck = top + int(0.30 * height)
    hip = top + int(0.62 * height)
    torso_left, torso_right = _torso_span(sprite, bbox)
    head_left, head_right = _head_span(sprite, bbox, neck)
    overlap = max(4, int(0.12 * max(1, right - left)))
    return {
        "head": _clamp_box(sprite, (head_left, top, head_right, neck + overlap)),
        "torso": _clamp_box(sprite, (torso_left, neck, torso_right, hip + overlap)),
        "left_arm": _clamp_box(sprite, (left, neck, torso_left + overlap, hip)),
        "right_arm": _clamp_box(sprite, (torso_right - overlap, neck, right, hip)),
        "left_leg": _clamp_box(sprite, (left, hip - overlap, (left + right) // 2 + overlap, bottom)),
        "right_leg": _clamp_box(sprite, ((left + right) // 2 - overlap, hip - overlap, right, bottom)),
    }


def _part_pivot(name: str, piece: Image.Image) -> tuple[int, int]:
    if name == "left_arm":
        return max(0, piece.width - 2), max(1, int(0.10 * piece.height))
    if name == "right_arm":
        return min(piece.width - 1, 1), max(1, int(0.10 * piece.height))
    if name == "head":
        return piece.width // 2, max(1, piece.height - 2)
    if name in {"left_leg", "right_leg"}:
        return piece.width // 2, max(1, int(0.06 * piece.height))
    return piece.width // 2, max(1, int(0.12 * piece.height))


def _region_box(bbox: tuple[int, int, int, int], region: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    left, top, right, bottom = bbox
    width = max(1, right - left)
    height = max(1, bottom - top)
    y0, y1, x0, x1 = region
    return (
        left + int(x0 * width),
        top + int(y0 * height),
        left + max(int(x0 * width) + 1, int(x1 * width)),
        top + max(int(y0 * height) + 1, int(y1 * height)),
    )


def _extract_part(
    sprite: Image.Image,
    box: tuple[int, int, int, int],
    claimed: Image.Image | None = None,
) -> tuple[Image.Image, tuple[int, int]]:
    left, top, right, bottom = box
    left = max(0, min(left, sprite.width - 1))
    top = max(0, min(top, sprite.height - 1))
    right = max(left + 1, min(right, sprite.width))
    bottom = max(top + 1, min(bottom, sprite.height))
    piece = sprite.crop((left, top, right, bottom))
    if claimed is not None:
        mask = Image.new("L", piece.size, 0)
        claimed_crop = claimed.crop((left, top, right, bottom))
        mask.paste(255, mask=claimed_crop.point(lambda value: 0 if value else 255))
        piece.putalpha(Image.frombytes("L", piece.size, bytes(
            min(a, m) for a, m in zip(piece.getchannel("A").tobytes(), mask.tobytes())
        )))
        claimed.paste(255, (left, top, right, bottom))
    return piece, (left, top)


def _rotate_part(piece: Image.Image, angle: float, pivot: tuple[int, int]) -> tuple[Image.Image, tuple[int, int]]:
    if abs(angle) < 0.05:
        return piece, pivot
    px, py = pivot
    radius = int(math.hypot(max(px, piece.width - px), max(py, piece.height - py))) + 2
    canvas = Image.new("RGBA", (radius * 2, radius * 2), (0, 0, 0, 0))
    canvas.alpha_composite(piece, (radius - px, radius - py))
    return canvas.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False), (radius, radius)


def _paste(canvas: Image.Image, piece: Image.Image, left: int, top: int) -> None:
    if left >= 0 and top >= 0 and left + piece.width <= canvas.width and top + piece.height <= canvas.height:
        canvas.alpha_composite(piece, (left, top))
        return
    cropped_left = max(0, -left)
    cropped_top = max(0, -top)
    cropped_right = min(piece.width, canvas.width - left)
    cropped_bottom = min(piece.height, canvas.height - top)
    if cropped_right <= cropped_left or cropped_bottom <= cropped_top:
        return
    canvas.alpha_composite(
        piece.crop((cropped_left, cropped_top, cropped_right, cropped_bottom)),
        (max(0, left), max(0, top)),
    )


def _part_angles(gesture: str, phase: float, speaking: bool, facing: float, turn: float) -> dict[str, float]:
    walk = gesture == "walk"
    wave = gesture in {"wave", "present"}
    point = gesture == "point"
    explain = gesture in {"explain", "close"}
    listen = gesture in {"listen", "react"}
    swing = math.sin(phase)
    opposite = math.sin(phase + math.pi)
    angles = {
        "head": (4.0 if speaking else 1.5) * math.sin(phase * 0.7) + 7.0 * facing + 10.0 * turn,
        "torso": (3.0 if walk else 1.2) * swing + 4.0 * turn,
        "left_arm": (16.0 if walk else 5.0) * opposite,
        "right_arm": (16.0 if walk else 5.0) * swing,
        "left_leg": (20.0 if walk else 2.0) * swing,
        "right_leg": (20.0 if walk else 2.0) * opposite,
    }
    if wave:
        angles["right_arm"] = 28.0 * math.sin(phase * 1.4) - 12.0
    elif point:
        angles["right_arm"] = -32.0
        angles["left_arm"] = 8.0 * swing
    elif explain:
        angles["left_arm"] = 18.0 * math.sin(phase)
        angles["right_arm"] = 18.0 * math.sin(phase + 0.8)
    elif listen:
        angles["head"] += 8.0 * math.sin(phase * 0.5) + 6.0 * facing
        angles["right_arm"] = 6.0
        angles["torso"] += 3.0 * facing
    if speaking:
        angles["head"] += 2.5 * math.sin(phase * 2.2)
        angles["left_arm"] += 6.0 * math.sin(phase * 1.6)
    return angles


def _sample_skin(sprite: Image.Image, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    left, top, right, bottom = box
    x = min(sprite.width - 1, max(0, (left + right) // 2))
    y = min(sprite.height - 1, max(0, top + max(1, (bottom - top) // 5)))
    pixel = sprite.getpixel((x, y))
    if isinstance(pixel, int):
        return (pixel, pixel, pixel, 255)
    if len(pixel) == 3:
        return (pixel[0], pixel[1], pixel[2], 255)
    return (int(pixel[0]), int(pixel[1]), int(pixel[2]), int(pixel[3] if len(pixel) > 3 else 255))


def apply_face(
    sprite: Image.Image,
    *,
    viseme: str,
    blink: bool,
    expression: str,
    face: dict[str, Any] | None = None,
) -> Image.Image:
    """Move original mouth and eye pixels. Do not paint a foreign mouth shape."""
    painted = sprite.copy()
    bbox = _opaque_bbox(painted)
    face = face if isinstance(face, dict) else {}

    def region_from_face(key: str, fallback: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
        region = face.get(key)
        if isinstance(region, dict):
            x = float(region.get("x") or 0.5)
            y = float(region.get("y") or 0.18)
            w = float(region.get("w") or 0.10)
            h = float(region.get("h") or 0.05)
            cx = int(x * painted.width)
            cy = int(y * painted.height)
            bw = max(2, int(w * painted.width))
            bh = max(2, int(h * painted.height))
            return (cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2)
        return _region_box(bbox, fallback)

    left_eye = region_from_face("left_eye", (0.08, 0.16, 0.34, 0.50))
    right_eye = region_from_face("right_eye", (0.08, 0.16, 0.50, 0.66))
    mouth = region_from_face("mouth", (0.18, 0.28, 0.34, 0.66))
    if blink:
        draw = ImageDraw.Draw(painted)
        for eye in (left_eye, right_eye):
            el, et, er, eb = eye
            if er - el < 2 or eb - et < 2:
                continue
            lid = _sample_skin(painted, (el, max(0, et - 3), er, max(et + 1, et)))
            draw.rectangle((el, et, er, eb), fill=lid)
            mid = (et + eb) // 2
            draw.line((el, mid, er, mid), fill=(max(0, lid[0] - 40), max(0, lid[1] - 40), max(0, lid[2] - 40), 255), width=max(1, (eb - et) // 4))
    open_amount = VISEME_OPEN.get(str(viseme or "rest"), 0.0)
    ml, mt, mr, mb = mouth
    if mr - ml >= 2 and mb - mt >= 2:
        original = painted.crop((ml, mt, mr, mb))
        extrema = original.convert("L").getextrema()
        contrast = (extrema[1] - extrema[0]) if extrema else 0
        if open_amount > 0.05:
            target_h = max(2, int(original.height * (1.0 + open_amount)))
            opened = original.resize((original.width, target_h), Image.Resampling.BICUBIC)
            top = mt - (target_h - original.height) // 2
            _paste(painted, opened, ml, top)
            if contrast < 18:
                # Featureless imported heads still need a visible speech opening
                # taken from the original mouth-region color, not a foreign drawing.
                sample = _sample_skin(painted, (ml, mt, mr, mb))
                shade = (max(0, sample[0] - 70), max(0, sample[1] - 70), max(0, sample[2] - 70), 230)
                half = max(1, int((mb - mt) * open_amount / 2) + 1)
                mid = (mt + mb) // 2
                ImageDraw.Draw(painted).ellipse((ml + 1, mid - half, mr - 1, mid + half), fill=shade)
    if expression == "smile" and mr - ml >= 2:
        smile = painted.crop((ml, mt, mr, mb))
        wider = smile.resize((max(2, int(smile.width * 1.08)), smile.height), Image.Resampling.BICUBIC)
        _paste(painted, wider, ml - (wider.width - smile.width) // 2, mt)
    elif expression == "surprise":
        for eye in (left_eye, right_eye):
            el, et, er, eb = eye
            if er - el < 2 or eb - et < 2:
                continue
            opened = painted.crop((el, et, er, eb)).resize((er - el, max(2, int((eb - et) * 1.18))), Image.Resampling.BICUBIC)
            _paste(painted, opened, el, et - 1)
    return painted


def pose_character(
    sprite: Image.Image,
    *,
    gesture: str = "listen",
    phase: float = 0.0,
    speaking: bool = False,
    viseme: str = "rest",
    blink: bool = False,
    expression: str = "neutral",
    facing: float = 0.0,
    turn: float = 0.0,
    face: dict[str, Any] | None = None,
) -> tuple[Image.Image, dict[str, Any]]:
    """Return an articulated pose built only from the original sprite pixels."""
    original = sprite.convert("RGBA")
    source = apply_face(
        original,
        viseme=viseme,
        blink=blink,
        expression=expression,
        face=face,
    )
    bbox = _opaque_bbox(source)
    angles = _part_angles(str(gesture or "listen").strip().lower(), phase, speaking, facing, turn)
    canvas = Image.new("RGBA", source.size, (0, 0, 0, 0))
    claimed = Image.new("L", source.size, 0)
    boxes = _part_boxes(source, bbox)
    face_box = _face_edit_box(original, source)
    extracted: dict[str, tuple[Image.Image, tuple[int, int]]] = {}
    # Copy joint pixels onto both neighbors so a rotated limb does not tear a hole.
    for name in ("torso", "left_leg", "right_leg", "left_arm", "right_arm"):
        extracted[name] = _extract_part(source, boxes[name], None)
        claimed.paste(255, boxes[name])
    extracted["head"] = _head_piece_with_face(source, original, boxes["head"], face_box)
    claimed.paste(255, boxes["head"])
    # Only face-changed pixels leave the body. Unchanged shoulder pixels stay put.
    if face_box:
        changed = _changed_mask(original, source)
        claimed.paste(255, face_box, mask=changed.crop(face_box))
        for name in ("torso", "left_arm", "right_arm"):
            piece, origin = extracted[name]
            extracted[name] = (_clear_changed_pixels(piece, origin, changed), origin)
    # Torso covers the shoulders and hips so a swung limb stays attached.
    order = ("left_leg", "right_leg", "left_arm", "right_arm", "torso", "head")
    moved = 0
    for name in order:
        piece, origin = extracted[name]
        local_pivot = _part_pivot(name, piece)
        angle = float(angles.get(name) or 0.0)
        if abs(angle) >= 0.05:
            moved += 1
        rotated, pivot_in_piece = _rotate_part(piece, angle, local_pivot)
        dest_x = origin[0] + local_pivot[0] - pivot_in_piece[0]
        dest_y = origin[1] + local_pivot[1] - pivot_in_piece[1]
        if name == "head":
            dest_x += int(4 * facing + 5 * turn)
        if gesture == "walk" and name in {"left_leg", "right_leg", "torso", "head", "left_arm", "right_arm"}:
            dest_y += int(2 * abs(math.sin(phase)))
        _paste(canvas, rotated, dest_x, dest_y)
    leftover = source.copy()
    leftover.putalpha(Image.frombytes("L", source.size, bytes(
        0 if claimed_px else alpha
        for claimed_px, alpha in zip(claimed.tobytes(), source.getchannel("A").tobytes())
    )))
    if leftover.getbbox():
        canvas.alpha_composite(leftover)
    if not canvas.getbbox():
        canvas = source.copy()
    posed = canvas
    report = {
        "articulated": True,
        "whole_image_transform": False,
        "parts_moved": moved,
        "max_part_angle": max((abs(value) for value in angles.values()), default=0.0),
        "gesture": gesture,
        "viseme": viseme,
        "blink": bool(blink),
        "expression": expression,
        "facing": facing,
        "turn": turn,
        "original_pixels": True,
    }
    return posed, report


def reports_are_whole_image_only(reports: list[dict[str, Any]]) -> bool:
    if not reports:
        return True
    if any(row.get("whole_image_transform") for row in reports):
        return True
    if not any(row.get("articulated") for row in reports):
        return True
    if len(reports) > 1 and not any(float(row.get("max_part_angle") or 0) >= 1.0 or int(row.get("parts_moved") or 0) > 0 for row in reports):
        return True
    return False
