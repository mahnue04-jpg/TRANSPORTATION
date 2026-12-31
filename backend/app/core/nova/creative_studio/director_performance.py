"""Shot-level performance, story beats, and mix cues for Director V2.

Deterministic illustrated puppets. Not photoreal, not live AI, not singing,
and not phoneme-accurate unless owner-provided word timing is present.
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.core.nova.creative_studio.director_protect import assert_fixture_is_original

STORY_ARCS = ("goal", "conflict", "discovery", "resolution")
SHOT_KINDS = ("wide", "medium", "close", "reaction")
ACTIONS = ("idle", "walk", "gesture", "talk", "listen", "react")
ESPEAK_VOICES = ("en-us+f3", "en-gb", "en-us+f2", "en-gb-scotland", "en-029", "en-gb-x-rp")
ENVIRONMENTS: dict[str, dict[str, Any]] = {
    "harbor_day": {"sky": ((118, 148, 168), (196, 176, 120)), "ground": (42, 64, 78), "prop": "buoy"},
    "harbor_dusk": {"sky": ((48, 64, 92), (168, 112, 72)), "ground": (36, 42, 56), "prop": "lamp"},
    "dock_night": {"sky": ((24, 32, 56), (72, 56, 88)), "ground": (28, 32, 44), "prop": "lamp"},
    "channel_fog": {"sky": ((96, 112, 120), (140, 148, 144)), "ground": (52, 60, 64), "prop": "buoy"},
    "workshop": {"sky": ((88, 68, 52), (160, 120, 72)), "ground": (64, 48, 36), "prop": "crate"},
    "shore": {"sky": ((72, 108, 128), (212, 196, 140)), "ground": (72, 88, 64), "prop": "tree"},
}
CHAPTER_BEATS = (
    ("traces the lantern map.", "counts the next harbor mark aloud."),
    ("finds a gap in the fog line.", "holds the chart still for the count."),
    ("calls the next channel buoy.", "answers from the quiet dock."),
    ("marks four on the wet rail.", "checks the lantern glass."),
    ("counts the last red marker.", "keeps the path in view."),
    ("closes the chart on six.", "repeats the lesson once, then stops."),
)
VISEME_OPEN = {"closed": 0.08, "rest": 0.22, "wide": 0.85, "oh": 0.62, "ee": 0.4, "ah": 0.78}


def ease_in_out(t: float) -> float:
    x = max(0.0, min(1.0, float(t)))
    return x * x * (3.0 - 2.0 * x)


def grounded_walk(t: float, *, stride: float = 6.4) -> dict[str, Any]:
    """One planted foot at cycle extrema so a walk does not slide both heels."""
    phase = (float(t) * stride) % (2.0 * math.pi)
    wave = math.sin(phase)
    left_planted = wave > 0.72
    right_planted = wave < -0.72
    left_dx = 0 if left_planted else int(10 * max(0.0, -wave))
    right_dx = 0 if right_planted else int(10 * max(0.0, wave))
    bob = 0 if left_planted or right_planted else int(3 * abs(wave))
    return {
        "phase": phase,
        "wave": wave,
        "left_planted": left_planted,
        "right_planted": right_planted,
        "left_dx": left_dx,
        "right_dx": right_dx,
        "bob": bob,
        "arm": wave,
    }


def voice_for_index(index: int) -> str:
    return ESPEAK_VOICES[int(index) % len(ESPEAK_VOICES)]


def mouth_from_word_timing(t: float, rows: list[dict[str, Any]] | None, fallback: float) -> tuple[float, bool]:
    """Owner-provided viseme/word windows. Approximate RMS is not phoneme-accurate."""
    if not rows:
        return float(fallback), False
    now = float(t)
    for row in rows:
        start = float(row.get("start") if row.get("start") is not None else row.get("t") or 0.0)
        end = float(row.get("end") if row.get("end") is not None else start + 0.12)
        if start <= now < end:
            viseme = str(row.get("viseme") or row.get("shape") or "").strip().lower()
            if viseme in VISEME_OPEN:
                return VISEME_OPEN[viseme], True
            return 0.7, True
    return 0.1, True


def insert_reaction_pauses(
    captions: list[tuple[float, float, str]],
    *,
    pause: float = 0.7,
    after: dict[int, float] | None = None,
) -> list[tuple[float, float, str]]:
    """Keep unique spoken lines. Gaps are silent reactions, not repeated filler.

    Idempotent when silent holds are already present. Never inverts a short cue.
    `after` maps 1-based spoken-line index to an extra hold after that line.
    """
    if not captions:
        return []
    if any(not str(text or "").strip() for _start, _end, text in captions):
        return [(float(start), float(end), str(text or "")) for start, end, text in captions]
    default = max(0.25, min(1.4, float(pause)))
    extra = after or {}
    rows: list[tuple[float, float, str]] = []
    spoken_index = 0
    last = len(captions) - 1
    for index, (start, end, text) in enumerate(captions):
        start_f = float(start)
        end_f = max(start_f + 0.05, float(end))
        span = end_f - start_f
        spoken = str(text or "").strip()
        if not spoken:
            rows.append((start_f, end_f, str(text)))
            continue
        spoken_index += 1
        requested = extra.get(spoken_index)
        if index == last:
            wanted = None if requested is None else float(requested)
        elif span < 0.55 and requested is None:
            wanted = None
        else:
            wanted = float(requested) if requested is not None else default
        if wanted is None:
            rows.append((start_f, end_f, spoken))
            continue
        hold = min(max(0.15, wanted), span * 0.4)
        spoken_end = end_f - hold
        if spoken_end <= start_f + 0.12:
            rows.append((start_f, end_f, spoken))
            continue
        rows.append((start_f, spoken_end, spoken))
        rows.append((spoken_end, end_f, ""))
    return rows


def attributed_story_lines(characters: list[dict[str, Any]], *, title: str = "Harbor Tide") -> list[str]:
    """Distinct speaker-attributed original lines. Not duration filler."""
    cast = [str(row.get("name") or "").strip() for row in (characters or []) if str(row.get("name") or "").strip()]
    if len(cast) < 2:
        name = cast[0] if cast else "Wren Solace"
        lines = [
            f"{name}: We start with the harbor path.",
            f"{name}: The mark is new, so we count it once.",
            f"{name}: The lesson ends on that last buoy.",
        ]
        assert_fixture_is_original(title, *lines)
        return lines
    first, second, third = cast[0], cast[1], cast[2] if len(cast) > 2 else cast[0]
    rest = cast[3:] if len(cast) > 3 else []
    lines = [
        f"{first}: Tonight we keep the channel marks in order.",
        f"{second}: I see the first buoy, but the fog is moving.",
        f"{first}: Hold. Count with me before we step closer.",
        f"{third}: Three sits by the quiet dock — I did not expect that gap.",
        f"{second}: Then we are not looping the same sentence. We are checking the path.",
        f"{first}: {cast[-1].split()[0]}, stay on the rail. I will take the last red mark.",
    ]
    if rest:
        lines[-1] = f"{rest[0]}: I have the last red mark. Say when the lesson is done."
        closer = rest[1] if len(rest) > 1 else first
        lines.append(f"{closer}: Six, and we stop. No extra verse.")
    else:
        lines.append(f"{first}: Six, and we stop. No extra verse.")
    assert_fixture_is_original(title, *lines)
    return lines


EXTRA_BEATS = (
    "The next harbor mark is still original.",
    "We check the fog line once, then stop.",
    "The quiet dock keeps its counted gap.",
    "The workshop lamp stays lit for the last check.",
    "Shore birds wait; we add no extra verse.",
    "The path closes on that last buoy.",
    "One more original count, then we rest.",
    "This lesson ends without a repeated chorus.",
)


def enough_story_lines(characters: list[dict[str, Any]], *, title: str, count: int) -> list[str]:
    """Unique attributed lines to cover `count` unspoken scenes. Not repeated filler."""
    lines = list(attributed_story_lines(characters, title=title))
    wanted = max(0, int(count))
    if wanted <= len(lines):
        return lines
    cast = [str(row.get("name") or "").strip() for row in (characters or []) if str(row.get("name") or "").strip()]
    name = cast[0] if cast else "Wren Solace"
    while len(lines) < wanted:
        speaker = cast[len(lines) % len(cast)] if cast else name
        beat = EXTRA_BEATS[(len(lines) - 3) % len(EXTRA_BEATS)]
        lines.append(f"{speaker}: Mark {len(lines) + 1}. {beat}")
    assert_fixture_is_original(title, *lines)
    return lines


def chapter_story_lines(index: int, characters: list[dict[str, Any]], *, heading: str | None = None) -> list[str]:
    cast = [str(row.get("name") or "").strip() for row in (characters or []) if str(row.get("name") or "").strip()]
    first = cast[0] if cast else "Wren Solace"
    second = cast[1] if len(cast) > 1 else first
    number = max(1, int(index))
    beat = CHAPTER_BEATS[(number - 1) % len(CHAPTER_BEATS)]
    label = (heading or f"Chapter {number}").strip()
    lines = [
        f"{first}: {label}. {first.split()[0]} {beat[0]}",
        f"{second}: {second.split()[0]} {beat[1]}",
    ]
    assert_fixture_is_original(*lines)
    return lines


def _split_caption(text: str) -> tuple[str | None, str]:
    raw = str(text or "").strip()
    if ":" in raw:
        name, line = raw.split(":", 1)
        name = name.strip()
        line = line.strip()
        if name and line:
            return name, line
    return None, raw


def _shot_kind(index: int, *, speaking: bool, n: int) -> str:
    if speaking and index % 4 == 2:
        return "close"
    if not speaking and index % 4 == 3:
        return "reaction"
    if n >= 5 and index % 3 == 0:
        return "wide"
    return "medium"


def build_shot_plan(
    *,
    duration: float,
    captions: list[tuple[float, float, str]],
    characters: list[dict[str, Any]] | None,
    title: str = "",
) -> list[dict[str, Any]]:
    """Editable shot list: kind, environment, story beat, action, camera, mix cue."""
    cast = list(characters or [])
    duration = max(0.4, float(duration))
    spoken = [(float(start), float(end), str(text or "").strip()) for start, end, text in captions or []]
    if not any(text for _start, _end, text in spoken):
        count = 4 if duration < 12 else (6 if duration < 40 else 8)
        width = duration / count
        spoken = [(index * width, duration if index == count - 1 else (index + 1) * width, "") for index in range(count)]
    env_names = list(ENVIRONMENTS)
    shots: list[dict[str, Any]] = []
    scene_index = 0
    for index, (start, end, text) in enumerate(spoken):
        hold = not bool(text)
        if text:
            scene_index += 1
        speaker, line = _split_caption(text) if text else (None, "")
        speaker_index = None
        if speaker:
            wanted = speaker.casefold()
            for pos, row in enumerate(cast):
                if str(row.get("name") or "").strip().casefold() == wanted:
                    speaker_index = pos
                    break
        n = max(1, len(cast))
        kind = "reaction" if not text else _shot_kind(index, speaking=speaker_index is not None, n=n)
        prev_env = shots[-1]["environment"] if shots else env_names[0]
        env_name = prev_env if not text else env_names[index % len(env_names)]
        arc = STORY_ARCS[index % len(STORY_ARCS)]
        if text and speaker_index is not None:
            action = "talk"
        elif kind == "reaction":
            action = "react"
            if speaker_index is None and shots:
                speaker_index = shots[-1].get("listener_index") or shots[-1].get("speaker_index")
        elif kind == "wide":
            action = "walk"
        else:
            action = "listen" if speaker_index is not None else "idle"
        listener = None
        if speaker_index is not None and n > 1:
            listener = (speaker_index + 1) % n
        shots.append(
            {
                "index": index + 1,
                "scene_index": scene_index or 1,
                "hold": hold,
                "start": round(start, 3),
                "end": round(end, 3),
                "kind": kind,
                "environment": env_name,
                "story_beat": arc,
                "speaker_index": speaker_index,
                "listener_index": listener,
                "action": action,
                "caption": text,
                "line": line or text,
                "camera": {
                    "move": "ease_hold" if kind in {"close", "reaction"} else "motivated_pan",
                    "target": speaker_index if kind in {"close", "medium"} else None,
                },
                "mix_cue": "dialogue_duck" if text else "score_bed",
                "title": title,
            }
        )
    return shots


def shot_at(shots: list[dict[str, Any]], t: float) -> dict[str, Any] | None:
    now = float(t)
    last = None
    for row in shots:
        start = float(row.get("start") or 0)
        end = float(row.get("end") or 0)
        if start <= now < end:
            return row
        if start <= now:
            last = row
    return last if last is not None else (shots[0] if shots else None)


def _shot_edit_key(row: dict[str, Any]) -> tuple[str, int | str, bool] | None:
    scene = int(row.get("scene_index") or 0)
    hold = bool(row.get("hold")) or not str(row.get("caption") or "").strip()
    if scene:
        return ("scene", scene, hold)
    caption = str(row.get("caption") or "").strip()
    if caption:
        return ("caption", caption.casefold(), False)
    return None


def overlay_shot_edits(stored: list[dict[str, Any]] | None, generated: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep user shot-kind/camera edits on spoken scene identity, not raw shot index."""
    by_key: dict[tuple[str, int | str, bool], dict[str, Any]] = {}
    for row in stored or []:
        key = _shot_edit_key(row)
        if key:
            by_key[key] = row
    merged: list[dict[str, Any]] = []
    for row in generated:
        key = _shot_edit_key(row)
        edit = by_key.get(key) if key else None
        if not edit:
            merged.append(row)
            continue
        updated = dict(row)
        for field in ("kind", "environment", "action", "camera", "story_beat", "mix_cue"):
            if edit.get(field):
                updated[field] = edit[field]
        merged.append(updated)
    return merged


PLACEHOLDER_BEAT_RE = re.compile(r"^Original planned beat \d+ for .+\.$", re.I)


def scene_line_text(row: dict[str, Any] | None) -> str:
    """Spoken text for a scene. Ignore `_empty_plan` beat placeholders."""
    if not row:
        return ""
    dialogue = str(row.get("dialogue") or "").strip()
    if dialogue:
        return dialogue
    description = str(row.get("description") or "").strip()
    if description and not PLACEHOLDER_BEAT_RE.match(description):
        return description
    return ""


def scene_spoken_lines(scenes: list[dict[str, Any]] | None) -> list[str]:
    return [text for row in (scenes or []) if (text := scene_line_text(row))]


def hydrate_placeholder_scenes(
    scenes: list[dict[str, Any]] | None,
    characters: list[dict[str, Any]],
    *,
    duration: float,
    title: str,
) -> list[dict[str, Any]]:
    """Fill unspoken placeholder beats in place. Keep count, pauses, camera, and user lines."""
    existing = [dict(row) for row in (scenes or [])]
    if not existing:
        return production_scenes(characters, duration=duration, title=title)
    needed = sum(1 for row in existing if not scene_line_text(row))
    lines = enough_story_lines(characters, title=title, count=needed)
    unused = 0
    filled: list[dict[str, Any]] = []
    for row in existing:
        updated = dict(row)
        if not scene_line_text(updated) and unused < len(lines):
            updated["dialogue"] = lines[unused]
            description = str(updated.get("description") or "").strip()
            if not description or PLACEHOLDER_BEAT_RE.match(description):
                updated["description"] = lines[unused]
            unused += 1
        filled.append(updated)
    return filled


def scene_pause_map(scenes: list[dict[str, Any]] | None) -> dict[int, float]:
    holds: dict[int, float] = {}
    for row in scenes or []:
        raw = row.get("reaction_pause")
        if raw is None:
            continue
        try:
            holds[int(row.get("index") or 0)] = float(raw)
        except (TypeError, ValueError):
            continue
    return holds


def production_scenes(
    characters: list[dict[str, Any]],
    *,
    duration: float,
    title: str,
) -> list[dict[str, Any]]:
    lines = attributed_story_lines(characters, title=title)
    count = max(1, min(6, len(lines)))
    each = round(float(duration) / count, 3) if duration else None
    scenes = []
    for index in range(count):
        scenes.append(
            {
                "index": index + 1,
                "heading": f"{STORY_ARCS[index % 4].title()} {index + 1}",
                "description": lines[index],
                "duration_seconds": each,
                "roles": [str((characters[index] if index < len(characters) else {}).get("name") or "")],
                "camera": SHOT_KINDS[index % 4],
                "dialogue": lines[index],
                "captions": True,
                "story_beat": STORY_ARCS[index % 4],
                "action": "talk" if index % 2 == 0 else "react",
            }
        )
    return scenes
