"""CPU talking-cartoon renderer from original layered 2D art.

This is not photoreal image-to-video and not photoreal lip sync. Mouth shapes
follow timed visemes from the narration. No paid provider is called.
"""

from __future__ import annotations

import math
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

FPS = 12
VISEMES = ("rest", "closed", "narrow", "open", "round", "wide")
BACKGROUNDS = ("office", "street", "studio", "stage", "park", "night", "forest", "forest_path", "forest_bridge", "forest_twilight", "forest_clearing")
GESTURES = ("present", "point", "explain", "close", "wave", "listen", "walk")
VOICES = {
    "jenny": "en-US-JennyNeural",
    "guy": "en-US-GuyNeural",
    **{key: "offline:" + key for key in ("leo", "bella", "ellie", "oliver", "milo", "luna")},
}
OFFLINE_VOICES = {
    "leo": ("kal", 1.0), "bella": ("slt", 1.0), "ellie": ("awb", 1.0),
    "oliver": ("rms", 1.0), "milo": ("kal16", 1.15), "luna": ("slt", 1.18),
}
CAST_ROLES = ("primary", "second", "third", "fourth", "fifth", "sixth")
SKIN = {
    "warm": (232, 188, 142),
    "deep": (140, 90, 62),
    "light": (245, 214, 186),
}
SHIRT = {
    "blue": (46, 92, 140),
    "green": (46, 120, 90),
    "gold": (180, 130, 50),
    "rose": (150, 60, 80),
}
HAIR = {
    "dark": (48, 36, 32),
    "black": (20, 18, 18),
    "auburn": (110, 52, 36),
}
PRESET_CHARACTERS = {
    "nova": {"id": "nova", "name": "Nova", "voice": "jenny", "skin": "warm", "shirt": "blue", "hair": "dark"},
    "river": {"id": "river", "name": "River", "voice": "guy", "skin": "deep", "shirt": "green", "hair": "black"},
    "leo": {"id": "leo", "name": "Leo", "voice": "leo", "skin": "warm", "shirt": "blue", "hair": "dark"},
    "bella": {"id": "bella", "name": "Bella", "voice": "bella", "skin": "deep", "shirt": "rose", "hair": "black"},
    "ellie": {"id": "ellie", "name": "Ellie", "voice": "ellie", "skin": "light", "shirt": "gold", "hair": "auburn"},
    "oliver": {"id": "oliver", "name": "Oliver", "voice": "oliver", "skin": "warm", "shirt": "green", "hair": "black"},
    "milo": {"id": "milo", "name": "Milo", "voice": "milo", "skin": "deep", "shirt": "gold", "hair": "dark"},
    "luna": {"id": "luna", "name": "Luna", "voice": "luna", "skin": "light", "shirt": "rose", "hair": "auburn"},
}

SCENE_SCRIPTS = {
    15: [
        "Meet the studio cartoon. This scene is an office.",
        "The character speaks with timed mouth shapes.",
        "This ending is a separate stage scene.",
    ],
    30: [
        "The first scene opens in a bright office with a speaking cartoon.",
        "The second scene moves outside, and the gesture changes with the line.",
        "The third scene closes on a stage. This is layered cartoon animation, not a photograph.",
    ],
    60: [
        "Scene one starts in the office. The cartoon presenter introduces the story and keeps the mouth shapes timed to the words.",
        "Scene two moves to the street. The character gestures while the narration continues across the new background.",
        "Scene three returns indoors for the explanation. The mouth closes between phrases and opens on the spoken words.",
        "Scene four ends on the stage. This export is a talking cartoon, not photoreal image to video.",
    ],
}

MOVIE_SCRIPTS = {
    15: [
        {"script": "The movie opens in the office.", "background": "office", "gesture": "present", "speaker": "primary"},
        {"script": "A second character answers on the street.", "background": "street", "gesture": "explain", "speaker": "second"},
        {"script": "They close the story on the stage.", "background": "stage", "gesture": "close", "speaker": "primary"},
    ],
    30: [
        {"script": "The animated movie starts indoors.", "background": "office", "gesture": "present", "speaker": "primary"},
        {"script": "The second character walks into the park.", "background": "park", "gesture": "wave", "speaker": "second"},
        {"script": "They trade a short explanation.", "background": "studio", "gesture": "explain", "speaker": "primary"},
        {"script": "The last scene ends under the stage lights.", "background": "stage", "gesture": "close", "speaker": "second"},
    ],
    60: [
        {"script": "Scene one opens the movie in a bright office.", "background": "office", "gesture": "present", "speaker": "primary"},
        {"script": "Scene two moves the conversation to the street.", "background": "street", "gesture": "point", "speaker": "second"},
        {"script": "Scene three continues in the park.", "background": "park", "gesture": "explain", "speaker": "primary"},
        {"script": "Scene four returns to the studio.", "background": "studio", "gesture": "wave", "speaker": "second"},
        {"script": "Scene five closes the movie on the stage.", "background": "stage", "gesture": "close", "speaker": "primary"},
    ],
}


class TalkingCartoonError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def viseme_for_token(token: str) -> str:
    raw = "".join(ch for ch in token.casefold() if ch.isalpha())
    if not raw:
        return "rest"
    if raw[0] in {"p", "b", "m"}:
        return "closed"
    if raw[0] in {"f", "v"}:
        return "narrow"
    if raw[0] in {"o", "u", "w", "q"} or "oo" in raw:
        return "round"
    if any(ch in raw for ch in "a"):
        return "wide"
    if any(ch in raw for ch in "ei"):
        return "open"
    return "narrow"


def _wav_duration_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        if rate <= 0:
            return 0.0
        return handle.getnframes() / float(rate)


def scene_plan(duration_seconds: int, spoken_seconds: float | None = None) -> list[dict[str, Any]]:
    if duration_seconds not in SCENE_SCRIPTS:
        raise TalkingCartoonError("DURATION_INVALID", "Talking cartoon duration must be 15, 30, or 60 seconds.")
    lines = SCENE_SCRIPTS[duration_seconds]
    spoken = float(duration_seconds if spoken_seconds is None else spoken_seconds)
    if spoken <= 0:
        spoken = float(duration_seconds)
    spoken = min(spoken, float(duration_seconds))
    weights = [max(1, len(str(line).split())) for line in lines]
    total = sum(weights)
    scenes = []
    cursor = 0.0
    for index, line in enumerate(lines):
        start = cursor
        if index == len(lines) - 1:
            end = float(duration_seconds)
        else:
            cursor = round(cursor + spoken * (weights[index] / total), 3)
            end = cursor
        scenes.append(
            {
                "index": index + 1,
                "start": round(start, 3),
                "end": round(end, 3),
                "script": line,
                "background": ("office", "street", "studio", "stage")[index % 4],
                "gesture": ("present", "point", "explain", "close")[index % 4],
                "speaker": "primary",
            }
        )
    return scenes


def resolve_character(spec: dict[str, Any] | str | None, *, fallback: str = "nova") -> dict[str, Any]:
    if isinstance(spec, str) and spec in PRESET_CHARACTERS:
        return dict(PRESET_CHARACTERS[spec])
    raw = spec if isinstance(spec, dict) else {}
    preset = str(raw.get("preset") or raw.get("id") or fallback).strip().lower()
    base = dict(PRESET_CHARACTERS.get(preset) or PRESET_CHARACTERS[fallback])
    name = " ".join(str(raw.get("name") or base["name"]).split())[:40] or base["name"]
    voice = str(raw.get("voice") or base["voice"]).strip().lower()
    if voice not in VOICES:
        raise TalkingCartoonError("VOICE_INVALID", "Choose a supported cartoon voice.")
    skin = str(raw.get("skin") or base["skin"]).strip().lower()
    shirt = str(raw.get("shirt") or base["shirt"]).strip().lower()
    hair = str(raw.get("hair") or base["hair"]).strip().lower()
    if skin not in SKIN or shirt not in SHIRT or hair not in HAIR:
        raise TalkingCartoonError("CHARACTER_INVALID", "Cartoon character colors must use the studio palette.")
    return {"id": preset if preset in PRESET_CHARACTERS else "custom", "name": name, "voice": voice, "skin": skin, "shirt": shirt, "hair": hair}


def resolve_cast(payload: dict[str, Any]) -> list[dict[str, Any]]:
    specs = payload.get("characters")
    if specs is not None:
        if not isinstance(specs, list) or not 1 <= len(specs) <= 6:
            raise TalkingCartoonError("CAST_INVALID", "Choose one to six characters.")
        if any(not isinstance(spec, (str, dict)) or (isinstance(spec, str) and spec not in PRESET_CHARACTERS) for spec in specs):
            raise TalkingCartoonError("CAST_INVALID", "Choose valid cast entries.")
        cast = [resolve_character(spec) for spec in specs]
        if len({row["name"].casefold() for row in cast}) != len(cast):
            raise TalkingCartoonError("CAST_INVALID", "Cast names must be distinct.")
        return cast
    primary = resolve_character(payload.get("character") or payload.get("primary_character") or "nova")
    return [primary, resolve_character(payload["second_character"], fallback="river")] if payload.get("second_character") else [primary]


def build_production_scenes(
    duration_seconds: int,
    *,
    mode: str = "cartoon",
    background: str = "auto",
    custom_scenes: list[dict[str, Any]] | None = None,
    second_character: bool = False,
    character_count: int | None = None,
) -> list[dict[str, Any]]:
    count = character_count if character_count is not None else (2 if second_character else 1)
    if not 1 <= count <= 6:
        raise TalkingCartoonError("CAST_INVALID", "Use one to six characters.")
    roles = CAST_ROLES[:count]
    allowed = {15, 30, 60} if mode == "cartoon" else {15, 30, 60, 90, 120}
    if duration_seconds not in allowed:
        raise TalkingCartoonError("DURATION_INVALID", "This production duration is not supported.")
    chosen_background = str(background or "auto").strip().lower()
    if chosen_background not in {"auto", *BACKGROUNDS}:
        raise TalkingCartoonError("BACKGROUND_INVALID", "Choose a studio cartoon background.")
    if custom_scenes:
        if not 1 <= len(custom_scenes) <= 12:
            raise TalkingCartoonError("SCENE_INVALID", "Use between 1 and 12 cartoon scenes.")
        scenes = []
        for index, raw in enumerate(custom_scenes):
            script = " ".join(str(raw.get("script") or "").split())
            if mode != "music_video" and not script:
                raise TalkingCartoonError("SCENE_INVALID", "Each cartoon scene needs a spoken line.")
            if len(script) > 220:
                raise TalkingCartoonError("SCENE_INVALID", "Each cartoon scene line must stay under 220 characters.")
            scene_background = str(raw.get("background") or chosen_background or "office").strip().lower()
            if scene_background == "auto":
                scene_background = BACKGROUNDS[index % len(BACKGROUNDS)]
            if scene_background not in BACKGROUNDS:
                raise TalkingCartoonError("BACKGROUND_INVALID", "Choose a studio cartoon background.")
            gesture = str(raw.get("gesture") or GESTURES[index % 4]).strip().lower()
            if gesture not in GESTURES:
                raise TalkingCartoonError("GESTURE_INVALID", "Choose a studio cartoon gesture.")
            speaker = str(raw.get("speaker") or "primary").strip().lower()
            if speaker not in roles:
                raise TalkingCartoonError("SPEAKER_INVALID", "The scene speaker must be present in the cast.")
            transition = str(raw.get("transition") or ("fade" if mode == "movie" else "cut")).strip().lower()
            if transition not in {"cut", "fade"}:
                raise TalkingCartoonError("TRANSITION_INVALID", "Scene transition must be cut or fade.")
            scenes.append(
                {
                    "index": index + 1,
                    "script": script,
                    "background": scene_background,
                    "gesture": gesture,
                    "speaker": speaker,
                    "transition": transition,
                }
            )
        return scenes
    if mode == "movie":
        rows = MOVIE_SCRIPTS.get(duration_seconds) or MOVIE_SCRIPTS[60]
        scenes = []
        for index, row in enumerate(rows):
            speaker = roles[index % count] if count > 2 else row["speaker"] if count > 1 else "primary"
            scenes.append(
                {
                    "index": index + 1,
                    "script": row["script"],
                    "background": chosen_background if chosen_background != "auto" else row["background"],
                    "gesture": row["gesture"],
                    "speaker": speaker,
                    "transition": "fade",
                }
            )
        return scenes
    if mode == "music_video":
        count = 3 if duration_seconds == 15 else (4 if duration_seconds <= 60 else 6)
        scenes = []
        for index in range(count):
            scenes.append(
                {
                    "index": index + 1,
                    "script": "",
                    "background": chosen_background if chosen_background != "auto" else BACKGROUNDS[index % len(BACKGROUNDS)],
                    "gesture": ("wave", "point", "explain", "present")[index % 4],
                    "speaker": roles[index % count],
                    "transition": "cut",
                }
            )
        return scenes
    scenes = scene_plan(duration_seconds)
    if chosen_background != "auto":
        for scene in scenes:
            scene["background"] = chosen_background
    return scenes


def _draw_forest(draw, name, width, height):
    # Original layered scenery; normalized coordinates retain portrait/landscape compatibility.
    w,h=width,height
    dusk=name=="forest_twilight"
    sky=(28,44,85) if dusk else (157,215,231)
    back=(45,83,105) if dusk else (100,164,154)
    middle=(38,76,76) if dusk else (75,145,105)
    ground=(30,62,64) if dusk else (75,132,81)
    draw.rectangle((0,0,w,h),fill=sky)
    draw.ellipse((int(w*.76),int(h*.06),int(w*.85),int(h*.18)),fill=(247,227,171))
    for i in range(7):
        x=int(w*i/6)
        draw.polygon([(x-w//5,int(h*.49)),(x,int(h*.13)+((i%3)*h//26)),(x+w//5,int(h*.49))],fill=back)
    for i in range(13):
        x=int(w*i/12); y=int(h*(.38+(i%4)*.02)); r=max(12,w//24)
        draw.rectangle((x-w//150,y,x+w//150,int(h*.64)),fill=(88,71,59))
        for dx,dy in ((0,0),(-r//2,r//3),(r//2,r//3)):
            draw.ellipse((x-r+dx,y-r+dy,x+r+dx,y+r+dy),fill=middle)
    draw.rectangle((0,int(h*.59),w,h),fill=ground)
    # Layered trail, stream or clearing.
    if name=="forest_bridge":
        draw.polygon([(0,int(h*.68)),(w,int(h*.56)),(w,int(h*.78)),(0,int(h*.94))],fill=(74,152,188))
        for j in range(10):
            x=j*w//10; y=int(h*.77-j*h*.012)
            draw.line((x,y,x+w//15,y-9),fill=(170,224,225),width=max(2,w//260))
        draw.polygon([(int(w*.29),int(h*.85)),(int(w*.68),int(h*.85)),(int(w*.58),int(h*.58)),(int(w*.45),int(h*.58))],fill=(168,112,67))
        for j in range(7):
            y=int(h*(.60+j*.035)); x1=int(w*(.44-j*.018)); x2=int(w*(.6+j*.015))
            draw.line((x1,y,x2,y),fill=(102,68,45),width=max(2,w//250))
    elif name=="forest_clearing":
        draw.ellipse((int(w*.18),int(h*.56),int(w*.82),int(h*.98)),fill=(125,169,92))
        for j in range(9):
            x=int(w*(.24+j*.065)); y=int(h*(.68+(j%3)*.05))
            draw.ellipse((x-10,y-10,x+10,y+10),fill=(250,217,111))
    else:
        draw.polygon([(int(w*.43),int(h*.57)),(int(w*.56),int(h*.57)),(int(w*.95),h),(int(w*.06),h)],fill=(149,117,74) if dusk else (210,183,120))
    if name=="forest":
        # Entrance: large old oak and a welcome arch behind the cast.
        draw.rectangle((int(w*.15),int(h*.29),int(w*.19),int(h*.68)),fill=(103,73,42))
        draw.ellipse((int(w*.07),int(h*.08),int(w*.27),int(h*.39)),fill=(38,112,66))
        for x in (int(w*.35),int(w*.65)):
            draw.rectangle((x-w//180,int(h*.37),x+w//180,int(h*.61)),fill=(121,88,48))
        draw.arc((int(w*.35),int(h*.25),int(w*.65),int(h*.49)),180,360,fill=(121,88,48),width=max(3,w//150))
    elif name=="forest_path":
        for j in range(12):
            x=int(w*(.48+.026*math.sin(j*.9))); y=int(h*(.61+j*.03))
            draw.ellipse((x-10,y-5,x+10,y+5),fill=(248,201,76))
    for i in range(18):
        x=(i*131+43)%w; y=int(h*.66)+(i*47)%max(1,int(h*.3))
        if x<w*.22 or x>w*.78:
            draw.ellipse((x-9,y-4,x+9,y+4),fill=(237,195,100) if dusk else (237,215,120))
    for x in (int(w*.035),int(w*.965)):
        draw.rectangle((x-w//65,int(h*.14),x+w//65,int(h*.88)),fill=(71,66,47))
        draw.ellipse((x-w//11,-int(h*.09),x+w//11,int(h*.36)),fill=(33,74,60) if dusk else (44,119,75))
    if dusk:
        for i in range(18):
            x=(i*157+63)%w; y=(i*53+14)%int(h*.56)
            draw.ellipse((x-3,y-3,x+3,y+3),fill=(248,227,156))


def _draw_background(draw: ImageDraw.ImageDraw, name: str, width: int, height: int) -> None:
    if name.startswith("forest"):
        _draw_forest(draw, name, width, height)
    elif name == "street":
        draw.rectangle((0, 0, width, height), fill=(126, 184, 214))
        draw.rectangle((0, int(height * 0.62), width, height), fill=(92, 96, 104))
        draw.rectangle((40, int(height * 0.28), 220, int(height * 0.62)), fill=(214, 168, 112))
        draw.rectangle((width - 260, int(height * 0.22), width - 48, int(height * 0.62)), fill=(176, 92, 78))
    elif name == "studio":
        draw.rectangle((0, 0, width, height), fill=(46, 62, 84))
        draw.rectangle((0, int(height * 0.7), width, height), fill=(32, 42, 58))
        draw.ellipse((width * 0.18, 40, width * 0.82, 220), fill=(78, 104, 138))
    elif name == "stage":
        draw.rectangle((0, 0, width, height), fill=(62, 28, 48))
        draw.polygon([(0, height), (width * 0.2, height * 0.55), (width * 0.8, height * 0.55), (width, height)], fill=(120, 48, 72))
        draw.rectangle((0, int(height * 0.78), width, height), fill=(84, 36, 54))
    elif name == "park":
        draw.rectangle((0, 0, width, height), fill=(142, 198, 230))
        draw.rectangle((0, int(height * 0.64), width, height), fill=(78, 140, 72))
        draw.ellipse((60, int(height * 0.28), 180, int(height * 0.58)), fill=(46, 110, 58))
        draw.rectangle((108, int(height * 0.5), 128, int(height * 0.68)), fill=(96, 64, 36))
    elif name == "night":
        draw.rectangle((0, 0, width, height), fill=(18, 24, 48))
        draw.ellipse((width - 180, 40, width - 80, 140), fill=(236, 228, 180))
        draw.rectangle((0, int(height * 0.72), width, height), fill=(28, 32, 44))
    else:
        draw.rectangle((0, 0, width, height), fill=(232, 214, 186))
        draw.rectangle((0, int(height * 0.68), width, height), fill=(166, 124, 84))
        draw.rectangle((48, 70, 250, 250), fill=(120, 168, 196))
        draw.rectangle((width - 280, 90, width - 60, 280), fill=(96, 78, 64))


def _mouth(draw: ImageDraw.ImageDraw, cx: int, cy: int, viseme: str) -> None:
    if viseme == "closed":
        draw.line((cx - 16, cy, cx + 16, cy), fill=(92, 36, 42), width=4)
    elif viseme == "narrow":
        draw.ellipse((cx - 14, cy - 4, cx + 14, cy + 6), fill=(92, 36, 42))
    elif viseme == "round":
        draw.ellipse((cx - 10, cy - 12, cx + 10, cy + 12), fill=(72, 24, 32))
    elif viseme == "wide":
        draw.ellipse((cx - 20, cy - 10, cx + 20, cy + 12), fill=(72, 24, 32))
    elif viseme == "open":
        draw.ellipse((cx - 12, cy - 14, cx + 12, cy + 14), fill=(72, 24, 32))
    else:
        draw.arc((cx - 16, cy - 8, cx + 16, cy + 10), 20, 160, fill=(92, 36, 42), width=3)


def _draw_character(
    draw: ImageDraw.ImageDraw,
    *,
    cx: int,
    base: int,
    character: dict[str, Any],
    gesture: str,
    viseme: str,
    blink: bool,
    sway: int,
    motion_phase: float | None = None,
) -> None:
    skin = SKIN[character["skin"]]
    shirt = SHIRT[character["shirt"]]
    hair = HAIR[character["hair"]]
    cx += sway
    if motion_phase is not None:
        base += int((5 if gesture=="walk" else 2)*math.sin(motion_phase*2))
        # Rounded shoes and shadow clarify each character's individual stepping motion.
        draw.ellipse((cx-67,base+115,cx+67,base+133),fill=(45,58,51,120))
    draw.ellipse((cx - 70, base - 210, cx + 70, base - 70), fill=skin)
    draw.pieslice((cx - 78, base - 230, cx + 78, base - 120), 180, 360, fill=hair)
    eye_y = base - 150
    if blink:
        draw.line((cx - 28, eye_y, cx - 10, eye_y), fill=(32, 28, 28), width=3)
        draw.line((cx + 10, eye_y, cx + 28, eye_y), fill=(32, 28, 28), width=3)
    else:
        draw.ellipse((cx - 30, eye_y - 8, cx - 12, eye_y + 8), fill=(32, 28, 28))
        draw.ellipse((cx + 12, eye_y - 8, cx + 30, eye_y + 8), fill=(32, 28, 28))
    _mouth(draw, cx, base - 112, viseme)
    draw.rounded_rectangle((cx - 46, base - 78, cx + 46, base + 40), radius=15, fill=shirt)
    arm_y = base - 40
    if motion_phase is not None:
        swing=math.sin(motion_phase)
        # Jointed limbs rather than fixed arm lines. Each character has a phase offset.
        for side in (-1,1):
            shoulder=(cx+side*40,arm_y)
            active=gesture!="listen" and (side==1 or gesture in ("explain","close","walk"))
            if gesture=="wave" and side==1:
                elbow=(cx+77,arm_y-19); hand=(cx+100+int(13*swing),arm_y-73+int(15*math.cos(motion_phase)))
            elif gesture=="point" and side==1:
                elbow=(cx+82,arm_y-19); hand=(cx+115,arm_y-43+int(7*swing))
            else:
                amplitude=24 if active else 8
                elbow=(cx+side*62,arm_y+20+int(amplitude*swing*side))
                hand=(cx+side*(83 if active else 70),arm_y+43+int(amplitude*math.cos(motion_phase)*side))
            draw.line((shoulder,elbow,hand),fill=skin,width=15,joint="curve")
            draw.ellipse((hand[0]-8,hand[1]-8,hand[0]+8,hand[1]+8),fill=skin)
            hip=(cx+side*18,base+36)
            stride=int((23 if gesture=="walk" else 5)*swing*side)
            knee=(hip[0]+stride//2,base+78)
            foot=(hip[0]+stride,base+118-int(max(0,swing*side)*(12 if gesture=="walk" else 2)))
            draw.line((hip,knee,foot),fill=(36,42,54),width=20,joint="curve")
            draw.rounded_rectangle((foot[0]-13,foot[1]-4,foot[0]+15,foot[1]+9),radius=5,fill=(59,48,45))
        return
    if gesture == "point":
        draw.line((cx + 40, arm_y, cx + 120, arm_y - 50), fill=skin, width=16)
    elif gesture == "explain":
        draw.line((cx - 40, arm_y, cx - 110, arm_y - 20), fill=skin, width=16)
        draw.line((cx + 40, arm_y, cx + 110, arm_y - 20), fill=skin, width=16)
    elif gesture == "close":
        draw.line((cx - 36, arm_y, cx - 70, arm_y + 50), fill=skin, width=16)
        draw.line((cx + 36, arm_y, cx + 70, arm_y + 50), fill=skin, width=16)
    elif gesture == "wave":
        draw.line((cx + 40, arm_y, cx + 100, arm_y - 70), fill=skin, width=16)
    elif gesture == "listen":
        draw.line((cx - 40, arm_y, cx - 70, arm_y + 20), fill=skin, width=16)
        draw.line((cx + 40, arm_y, cx + 78, arm_y + 8), fill=skin, width=16)
    else:
        draw.line((cx + 40, arm_y, cx + 108, arm_y + 10), fill=skin, width=16)
    draw.rectangle((cx - 28, base + 40, cx - 8, base + 120), fill=(36, 42, 54))
    draw.rectangle((cx + 8, base + 40, cx + 28, base + 120), fill=(36, 42, 54))


def render_cartoon_frame(
    *,
    width: int,
    height: int,
    background: str,
    gesture: str,
    viseme: str,
    blink: bool,
    characters: list[dict[str, Any]] | None = None,
    speaker: str = "primary",
    frame_index: int = 0,
    title: str = "",
    music_tempo: float | None = None,
) -> Image.Image:
    image = Image.new("RGB", (width, height), (20, 24, 32))
    draw = ImageDraw.Draw(image)
    _draw_background(draw, background, width, height)
    cast = characters or [dict(PRESET_CHARACTERS["nova"])]
    base = int(height * 0.78)
    sway = int(3 * math.sin(frame_index / 5.0))
    if music_tempo is not None:
        beat_phase = frame_index / FPS * music_tempo / 60.0
        base -= int(10 * (1 - math.cos(2 * math.pi * beat_phase)) / 2)
        sway = int(12 * math.sin(math.pi * beat_phase))
        if gesture in {"wave", "point", "explain", "present"}:
            gesture = ("wave", "point", "explain", "present")[int(beat_phase) % 4]

    if len(cast) == 1:
        positions = [width // 2]
    elif len(cast) == 2:
        positions = [int(width * 0.32), int(width * 0.68)]
    elif 3 <= len(cast) <= 6:
        columns = len(cast) if width >= height else min(3, len(cast))
        positions = [int(width * ((i % columns) + 0.5) / columns) for i in range(len(cast))]
    else:
        raise TalkingCartoonError("CAST_INVALID", "Use one to six characters.")
    roles = CAST_ROLES
    if speaker not in roles[:len(cast)]:
        raise TalkingCartoonError("SPEAKER_INVALID", "The scene speaker must be present in the cast.")
    for index, character in enumerate(cast):
        role = roles[index]
        speaking = role == speaker
        motion = int((9 if speaking else 3) * math.sin(frame_index / 5.0 + index * 1.7))
        args = dict(character=character, gesture=gesture if speaking else "listen",
                    viseme=viseme if speaking else "rest",
                    blink=blink if index == 0 else (frame_index + 11 * index) % 28 == 0,
                    sway=motion)
        if len(cast) > 2:
            args["motion_phase"] = frame_index / 3.5 + index * 1.7
        if len(cast) <= 2:
            _draw_character(draw, cx=positions[index], base=base, **args)
        else:
            columns = len(cast) if width >= height else min(3, len(cast))
            rows = math.ceil(len(cast) / columns)
            scale = min(1.4, (width / columns - 16) / 280, (height / rows - 32) / 450)
            layer = Image.new("RGBA", (280, 450), (0, 0, 0, 0))
            layer_draw = ImageDraw.Draw(layer)
            _draw_character(layer_draw, cx=140, base=270, **args)
            layer_draw.text((140, 402), character["name"][:24], font=ImageFont.load_default(size=22),
                            anchor="mt", fill=(255,255,255), stroke_width=2, stroke_fill=(20,24,32))
            if speaking:
                layer_draw.rounded_rectangle((75, 12, 205, 30), radius=8, fill=(245,194,60))
            layer = layer.resize((max(1, int(280*scale)), max(1, int(450*scale))), Image.Resampling.LANCZOS)
            center_y = int(height * ((0.63 + (0.008*math.sin(frame_index/15+index) if speaking else 0)) if rows == 1 else (index // columns + 0.5) / rows))
            image.paste(layer, (positions[index] - layer.width // 2, center_y - layer.height // 2), layer)
    if title:
        try:
            font = ImageFont.load_default()
        except OSError:
            font = None
        draw.rectangle((24, 24, min(width - 24, 24 + 12 * len(title)), 64), fill=(20, 24, 32))
        draw.text((36, 36), title[:48], fill=(244, 240, 230), font=font)
    return image


def _wav_rms(path: Path, frame_count: int) -> list[float]:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
        width = handle.getsampwidth()
    if width != 2:
        return [0.0] * frame_count
    samples = memoryview(frames).cast("h")
    out = []
    for index in range(frame_count):
        start = int(index * rate / FPS)
        end = int((index + 1) * rate / FPS)
        chunk = samples[start:end]
        if not chunk:
            out.append(0.0)
            continue
        mean = sum(int(sample) * int(sample) for sample in chunk) / len(chunk)
        out.append(min(1.0, math.sqrt(mean) / 8000.0))
    return out


def viseme_timeline(
    scenes: list[dict[str, Any]],
    *,
    frame_count: int,
    rms: list[float],
    spoken_seconds: float | None = None,
) -> list[str]:
    words: list[str] = []
    for scene in scenes:
        words.extend(str(scene["script"]).split())
    spoken = float(spoken_seconds) if spoken_seconds is not None else 0.0
    if spoken <= 0 and scenes:
        spoken = float(scenes[-1]["end"])
    timeline = []
    for index in range(frame_count):
        t = index / FPS
        energy = rms[index] if index < len(rms) else 0.0
        scene = next((row for row in scenes if float(row["start"]) <= t < float(row["end"])), scenes[-1] if scenes else None)
        scene_words = str((scene or {}).get("script") or "").split()
        speech_end = float((scene or {}).get("speech_end") or (scene or {}).get("end") or spoken or 0.0)
        if energy < 0.05 or not scene_words or t > speech_end:
            timeline.append("rest")
            continue
        span = max(0.05, speech_end - float((scene or {}).get("start") or 0.0))
        local = (t - float((scene or {}).get("start") or 0.0)) / span
        word = scene_words[min(len(scene_words) - 1, int(local * len(scene_words)))]
        timeline.append(viseme_for_token(word))
    return timeline


def time_scenes_to_narration(scenes: list[dict[str, Any]], spoken_durations: list[float], total_seconds: float) -> list[dict[str, Any]]:
    if len(scenes) != len(spoken_durations):
        raise TalkingCartoonError("SCENE_TIMING", "Each cartoon scene needs its own narration duration.")
    cursor = 0.0
    timed = []
    for scene, spoken in zip(scenes, spoken_durations):
        start = cursor
        speech_end = start + max(0.05, float(spoken))
        cursor = speech_end
        timed.append({**scene, "start": round(start, 3), "speech_end": round(speech_end, 3), "end": round(speech_end, 3)})
    if timed:
        timed[-1]["end"] = round(max(float(total_seconds), timed[-1]["speech_end"]), 3)
    return timed


def time_scenes_evenly(scenes: list[dict[str, Any]], total_seconds: float) -> list[dict[str, Any]]:
    if not scenes:
        raise TalkingCartoonError("SCENE_INVALID", "A production needs at least one scene.")
    span = float(total_seconds) / len(scenes)
    timed = []
    for index, scene in enumerate(scenes):
        start = index * span
        end = (index + 1) * span
        timed.append({**scene, "start": round(start, 3), "speech_end": round(end, 3), "end": round(end, 3)})
    return timed


def concat_scene_wavs(wavs: list[Path], dest: Path) -> Path:
    if not wavs:
        raise TalkingCartoonError("NARRATION_FAILED", "Cartoon narration produced no scene audio.")
    listing = dest.with_suffix(".txt")
    listing.write_text("".join(f"file '{path}'\n" for path in wavs), encoding="utf-8")
    joined = subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(dest)],
        capture_output=True,
        text=True,
    )
    listing.unlink(missing_ok=True)
    if joined.returncode != 0 or not dest.is_file():
        raise TalkingCartoonError("NARRATION_FAILED", "Cartoon scene narration could not be joined.")
    return dest


def synthesize_cartoon_narration(script: str, dest: Path, *, voice: str = "en-US-JennyNeural") -> dict[str, Any]:
    """Free edge-tts narration. Commercial voice clearance stays AMBER."""
    import asyncio

    dest.parent.mkdir(parents=True, exist_ok=True)
    chosen = voice if voice in VOICES.values() else VOICES.get(voice, "en-US-JennyNeural")
    if chosen.startswith("offline:"):
        key = chosen.split(":", 1)[1]
        base, pitch = OFFLINE_VOICES[key]
        wav = dest.with_suffix(".wav")
        try:
            with tempfile.TemporaryDirectory(prefix="amicor-voice-") as tmp:
                script_file = Path(tmp) / "line.txt"
                raw = Path(tmp) / "voice.wav"
                script_file.write_text(script, encoding="utf-8")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                                f"flite=voice={base}:textfile={script_file}", "-ac", "1", "-ar", "24000", str(raw)],
                               check=True, capture_output=True, timeout=30)
                filters = f"asetrate={int(24000*pitch)},aresample=24000,atempo={1/pitch:.6f}"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", filters,
                                "-ac", "1", "-ar", "24000", str(wav)], check=True, capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as exc:
            raise TalkingCartoonError("OFFLINE_VOICE_UNAVAILABLE", "Offline cartoon voice is unavailable; no paid fallback was used.") from exc
        return {"engine": "ffmpeg-flite", "voice": key, "wav_path": str(wav),
                "paid_provider_charges": False, "license_status": "REVIEW",
                "commercial_use": "Internal synthetic demonstration only; commercial voice clearance not established."}

    async def _synthesize() -> None:
        try:
            import edge_tts
        except ImportError as exc:
            raise TalkingCartoonError("NARRATION_ENGINE_MISSING", "edge-tts is not installed.") from exc
        communicate = edge_tts.Communicate(script, chosen, rate="+0%")
        await communicate.save(str(dest))

    try:
        asyncio.run(_synthesize())
    except TalkingCartoonError:
        raise
    except Exception as exc:
        raise TalkingCartoonError("NARRATION_FAILED", f"Cartoon narration failed: {exc}"[:300]) from exc
    wav = dest.with_suffix(".wav")
    converted = subprocess.run(
        ["ffmpeg", "-y", "-i", str(dest), "-ac", "1", "-ar", "24000", str(wav)],
        capture_output=True,
        text=True,
    )
    if converted.returncode != 0 or not wav.is_file():
        raise TalkingCartoonError("NARRATION_FAILED", "Cartoon narration could not be converted.")
    return {
        "engine": "edge-tts",
        "voice": chosen,
        "wav_path": str(wav),
        "paid_provider_charges": False,
        "license_status": "AMBER",
        "commercial_use": "edge-tts package license is LGPL-3.0-only AND MIT. Microsoft neural voice commercial redistribution stays AMBER.",
    }


def narration_alternatives() -> dict[str, Any]:
    """Report local narration options. This does not install or purchase a voice."""
    import importlib.util
    import shutil

    return {
        "current_engine": "edge-tts",
        "current_status": "AMBER",
        "cleared_alternative_selected": False,
        "paid_provider_charges": False,
        "options": [
            {
                "engine": "edge-tts 7.4.2",
                "installed": importlib.util.find_spec("edge_tts") is not None,
                "license": "LGPL-3.0-only AND MIT for the package. Microsoft neural voice commercial redistribution remains AMBER.",
                "usable_now": True,
            },
            {
                "engine": "espeak-ng 1.51",
                "installed": bool(shutil.which("espeak-ng")),
                "license": "GPL-3.0-or-later. Not selected for commercial narration redistribution.",
                "usable_now": False,
            },
            {
                "engine": "piper",
                "installed": importlib.util.find_spec("piper") is not None or bool(shutil.which("piper")),
                "license": "Engine is commonly MIT, but no Piper voice model is installed and voice-model commercial terms were not cleared.",
                "usable_now": False,
            },
            {
                "engine": "festival / flite / pico",
                "installed": any(shutil.which(name) for name in ("festival", "flite", "pico2wave")),
                "license": "Not installed on this host.",
                "usable_now": False,
            },
        ],
        "conclusion": "No commercially cleared local narration engine is ready to replace edge-tts without a new license review or a purchase. The talking cartoon keeps Jenny and Guy neural voices, still labeled AMBER.",
    }


def previous_scene(scenes, scene):
    return max((row for row in scenes if row is not scene and float(row["end"]) <= float(scene["start"])+0.001),
               key=lambda row: float(row["end"]), default=None)


def render_talking_cartoon(
    *,
    output: Path,
    duration_seconds: int,
    narration_wav: Path,
    audio_mix_wav: Path | None = None,
    width: int = 1280,
    height: int = 720,
    cancel_check: Any = None,
    scenes: list[dict[str, Any]] | None = None,
    characters: list[dict[str, Any]] | None = None,
    title: str = "",
    generation_class: str = "talking_cartoon_2d",
    vocal_wav: Path | None = None,
) -> dict[str, Any]:
    spoken = _wav_duration_seconds(narration_wav)
    scenes = scenes or scene_plan(duration_seconds, spoken_seconds=spoken)
    frame_count = duration_seconds * FPS
    if generation_class == "music_video_2d":
        rms = _wav_rms(vocal_wav, frame_count) if vocal_wav is not None else [0.0] * frame_count
        # Energy-driven mouth animation is approximate, not phoneme alignment.
        visemes = ["rest" if energy < 0.05 else "open" if energy > 0.25 else "narrow" for energy in rms]
    else:
        rms = _wav_rms(narration_wav, frame_count)
        visemes = viseme_timeline(scenes, frame_count=frame_count, rms=rms, spoken_seconds=spoken)
    frame_dir = output.parent / f"{output.stem}-frames"
    frame_dir.mkdir(parents=True, exist_ok=True)
    try:
        for index in range(frame_count):
            if cancel_check and cancel_check():
                raise TalkingCartoonError("CANCELLED", "Talking cartoon cancelled.")
            t = index / FPS
            scene = next((row for row in scenes if row["start"] <= t < row["end"]), scenes[-1])
            frame = render_cartoon_frame(
                width=width,
                height=height,
                background=str(scene["background"]),
                gesture=str(scene["gesture"]),
                viseme=visemes[index],
                blink=index % 28 == 0,
                characters=characters,
                speaker=str(scene.get("speaker") or "primary"),
                frame_index=index,
                title=title if t < 1.5 else "",
                music_tempo=scene.get("music_tempo") if generation_class == "music_video_2d" else None,
            )
            if str(scene.get("transition") or "cut") == "fade" and index > 0:
                previous = previous_scene(scenes, scene)
                into_scene = t - float(scene["start"])
                if previous is not None and 0 <= into_scene < 0.65:
                    earlier = render_cartoon_frame(
                        width=width,
                        height=height,
                        background=str(previous["background"]),
                        gesture=str(previous["gesture"]),
                        viseme="rest",
                        blink=False,
                        characters=characters,
                        speaker=str(previous.get("speaker") or "primary"),
                        frame_index=index,
                    )
                    progress = min(1.0, into_scene / 0.65)
                    frame = Image.blend(earlier, frame, progress*progress*(3-2*progress))
            # Captions follow the scene's actual narration interval.
            # Music lyrics require separate alignment; do not invent timings.
            caption = str(scene.get("script") or "").strip()
            if generation_class != "music_video_2d" and caption and t < float(scene.get("speech_end", scene["end"])):
                import textwrap
                overlay = ImageDraw.Draw(frame)
                font = ImageFont.load_default(size=max(14, height // 32))
                lines = textwrap.wrap(caption, width=max(20, width // max(8, height // 55)))
                line_height = max(18, height // 25)
                top = height - 16 - line_height * len(lines)
                overlay.rounded_rectangle((16, top - 8, width - 16, height - 8), radius=8, fill=(20, 24, 32))
                for line_index, line in enumerate(lines):
                    overlay.text((width // 2, top + line_index * line_height), line,
                                 font=font, anchor="mt", fill=(255, 255, 255))
            frame.save(frame_dir / f"frame-{index:04d}.png", compress_level=1)
        cmd = [
            "ffmpeg", "-y",
            "-framerate", str(FPS),
            "-i", str(frame_dir / "frame-%04d.png"),
            "-i", str(audio_mix_wav or narration_wav),
            "-filter_complex", "[1:a]apad[a]",
            "-map", "0:v", "-map", "[a]",
            "-t", str(duration_seconds),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
            "-c:a", "aac",
            "-movflags", "+faststart",
            str(output),
        ]
        rendered = subprocess.run(cmd, capture_output=True, text=True)
        if rendered.returncode != 0 or not output.is_file():
            raise TalkingCartoonError("ENCODE_FAILED", "Talking cartoon could not be encoded.")
    finally:
        for frame in frame_dir.glob("*.png"):
            frame.unlink(missing_ok=True)
        try:
            frame_dir.rmdir()
        except OSError:
            pass
    used = sorted(set(visemes))
    return {
        "duration_seconds": duration_seconds,
        "fps": FPS,
        "frame_count": frame_count,
        "scene_count": len(scenes),
        "scenes": scenes,
        "visemes_used": used,
        "generation_class": generation_class,
        "photoreal_image_to_video": False,
        "photoreal_lip_sync": False,
        "cartoon_viseme_animation": generation_class != "music_video_2d" or vocal_wav is not None,
        "vocal_alignment": "energy_approximation" if generation_class == "music_video_2d" and vocal_wav is not None else "none" if generation_class == "music_video_2d" else "timed_words",
        "genuine_animation": True,
        "paid_provider_charges": False,
        "character_count": len(characters or [PRESET_CHARACTERS["nova"]]),
        "soundtrack_mixed": audio_mix_wav is not None,
    }

