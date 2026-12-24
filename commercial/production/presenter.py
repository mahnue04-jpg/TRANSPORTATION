"""Original 2D presenter Avery.

The figure is drawn by this engine. It is not Crystal footage, a still image,
or a slideshow. Walking, gestures, expressions, and mouth shapes change every frame.
"""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

PRESENTER_ID = "original-avery"
LOOKS = {
    "original-avery": {
        "skin": (232, 196, 164),
        "hair": (48, 36, 32),
        "suit": (18, 62, 92),
        "shirt": (236, 242, 246),
        "pants": (24, 36, 52),
        "shoe": (20, 22, 28),
    },
    "original-jordan": {
        "skin": (141, 92, 64),
        "hair": (28, 24, 22),
        "suit": (92, 48, 36),
        "shirt": (244, 236, 220),
        "pants": (42, 32, 28),
        "shoe": (28, 22, 20),
    },
}
SKIN = LOOKS["original-avery"]["skin"]
HAIR = LOOKS["original-avery"]["hair"]
SUIT = LOOKS["original-avery"]["suit"]
SHIRT = LOOKS["original-avery"]["shirt"]
PANTS = LOOKS["original-avery"]["pants"]
SHOE = LOOKS["original-avery"]["shoe"]


def _limb(draw: ImageDraw.ImageDraw, start: tuple[float, float], end: tuple[float, float], width: int, color: tuple[int, int, int]) -> None:
    draw.line([start, end], fill=color, width=width)
    radius = width // 2
    for point in (start, end):
        draw.ellipse((point[0] - radius, point[1] - radius, point[0] + radius, point[1] + radius), fill=color)


def draw_presenter(
    canvas: Image.Image,
    *,
    moment: float,
    origin: tuple[int, int],
    viseme: str,
    expression: str,
    gesture: str,
    scale: float = 1.0,
    presenter_id: str = PRESENTER_ID,
) -> None:
    """Draw an original studio presenter at origin, which is the hip point."""
    look = LOOKS.get(presenter_id) or LOOKS[PRESENTER_ID]
    skin = look["skin"]
    hair = look["hair"]
    suit = look["suit"]
    shirt = look["shirt"]
    pants = look["pants"]
    shoe = look["shoe"]
    draw = ImageDraw.Draw(canvas)
    hip_x, hip_y = origin
    walk = moment * 1.7
    bob = math.sin(walk * 2.0) * 2.2 * scale
    hip_y = int(hip_y + bob)
    stride = math.sin(walk) * 18.0 * scale
    lift_l = max(0.0, math.sin(walk)) * 10.0 * scale
    lift_r = max(0.0, math.sin(walk + math.pi)) * 10.0 * scale

    left_knee = (hip_x - 10 * scale - stride * 0.35, hip_y + 46 * scale - lift_l * 0.4)
    right_knee = (hip_x + 10 * scale + stride * 0.35, hip_y + 46 * scale - lift_r * 0.4)
    left_foot = (hip_x - 8 * scale - stride, hip_y + 92 * scale - lift_l)
    right_foot = (hip_x + 8 * scale + stride, hip_y + 92 * scale - lift_r)
    _limb(draw, (hip_x - 8 * scale, hip_y), left_knee, int(16 * scale), pants)
    _limb(draw, left_knee, left_foot, int(14 * scale), pants)
    _limb(draw, (hip_x + 8 * scale, hip_y), right_knee, int(16 * scale), pants)
    _limb(draw, right_knee, right_foot, int(14 * scale), pants)
    draw.ellipse((left_foot[0] - 14 * scale, left_foot[1] - 4 * scale, left_foot[0] + 16 * scale, left_foot[1] + 8 * scale), fill=shoe)
    draw.ellipse((right_foot[0] - 14 * scale, right_foot[1] - 4 * scale, right_foot[0] + 16 * scale, right_foot[1] + 8 * scale), fill=shoe)

    shoulder_y = hip_y - 78 * scale
    draw.rounded_rectangle(
        (hip_x - 28 * scale, shoulder_y, hip_x + 28 * scale, hip_y + 8 * scale),
        radius=int(12 * scale),
        fill=suit,
    )
    draw.polygon(
        [
            (hip_x - 10 * scale, shoulder_y + 4 * scale),
            (hip_x + 10 * scale, shoulder_y + 4 * scale),
            (hip_x, shoulder_y + 36 * scale),
        ],
        fill=shirt,
    )

    swing = math.sin(walk) * 12.0 * scale
    left_hand = (hip_x - 38 * scale, shoulder_y + 54 * scale + swing)
    if gesture == "present":
        right_hand = (hip_x + 58 * scale, shoulder_y + 12 * scale)
    elif gesture == "wave":
        right_hand = (hip_x + 46 * scale, shoulder_y - 14 * scale + math.sin(moment * 5.0) * 6.0 * scale)
    else:
        right_hand = (hip_x + 38 * scale, shoulder_y + 54 * scale - swing)
    left_elbow = (hip_x - 34 * scale, shoulder_y + 32 * scale + swing * 0.4)
    right_elbow = ((hip_x + 24 * scale + right_hand[0]) / 2, (shoulder_y + 10 * scale + right_hand[1]) / 2 + 8 * scale)
    _limb(draw, (hip_x - 24 * scale, shoulder_y + 10 * scale), left_elbow, int(12 * scale), suit)
    _limb(draw, left_elbow, left_hand, int(11 * scale), suit)
    _limb(draw, (hip_x + 24 * scale, shoulder_y + 10 * scale), right_elbow, int(12 * scale), suit)
    _limb(draw, right_elbow, right_hand, int(11 * scale), suit)
    draw.ellipse((left_hand[0] - 7 * scale, left_hand[1] - 7 * scale, left_hand[0] + 7 * scale, left_hand[1] + 7 * scale), fill=skin)
    draw.ellipse((right_hand[0] - 7 * scale, right_hand[1] - 7 * scale, right_hand[0] + 7 * scale, right_hand[1] + 7 * scale), fill=skin)

    head_y = shoulder_y - 28 * scale
    draw.ellipse((hip_x - 22 * scale, head_y - 26 * scale, hip_x + 22 * scale, head_y + 24 * scale), fill=skin)
    draw.pieslice((hip_x - 24 * scale, head_y - 32 * scale, hip_x + 24 * scale, head_y + 8 * scale), 180, 360, fill=hair)
    eye_y = head_y - 4 * scale
    blink = 1.5 * scale if int(moment * 2) % 7 == 0 else 4.0 * scale
    draw.ellipse((hip_x - 12 * scale, eye_y - blink, hip_x - 5 * scale, eye_y + blink), fill=(32, 28, 28))
    draw.ellipse((hip_x + 5 * scale, eye_y - blink, hip_x + 12 * scale, eye_y + blink), fill=(32, 28, 28))
    brow = -3 * scale if expression == "emphasis" else 0
    draw.line((hip_x - 14 * scale, eye_y - 8 * scale + brow, hip_x - 4 * scale, eye_y - 9 * scale), fill=hair, width=max(1, int(2 * scale)))
    draw.line((hip_x + 4 * scale, eye_y - 9 * scale, hip_x + 14 * scale, eye_y - 8 * scale + brow), fill=hair, width=max(1, int(2 * scale)))

    mouth_y = head_y + 12 * scale
    if viseme == "closed":
        draw.arc((hip_x - 8 * scale, mouth_y - 2 * scale, hip_x + 8 * scale, mouth_y + 6 * scale), 20, 160, fill=(120, 64, 64), width=max(1, int(2 * scale)))
    elif viseme == "round":
        draw.ellipse((hip_x - 5 * scale, mouth_y - 4 * scale, hip_x + 5 * scale, mouth_y + 6 * scale), fill=(92, 40, 48))
    elif viseme == "teeth":
        draw.rectangle((hip_x - 7 * scale, mouth_y - 1 * scale, hip_x + 7 * scale, mouth_y + 4 * scale), fill=(248, 248, 248))
    elif viseme == "open":
        draw.ellipse((hip_x - 7 * scale, mouth_y - 3 * scale, hip_x + 7 * scale, mouth_y + 8 * scale), fill=(92, 40, 48))
    else:
        draw.ellipse((hip_x - 6 * scale, mouth_y - 2 * scale, hip_x + 6 * scale, mouth_y + 5 * scale), fill=(120, 64, 64))
