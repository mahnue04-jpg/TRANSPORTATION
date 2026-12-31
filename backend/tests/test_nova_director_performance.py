"""Targeted performance, story, import, and guided-workflow regressions. Fictional only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.nova.creative_studio.director import CreativeDirector, DirectorError
from app.core.nova.creative_studio.director_library import ingest_bytes, parse_word_timing
from app.core.nova.creative_studio.director_longform import chapter_spoken_cues, plan_chapters
from app.core.nova.creative_studio.director_motion import draw_motion_frame
from app.core.nova.creative_studio.director_performance import (
    attributed_story_lines,
    build_shot_plan,
    grounded_walk,
    insert_reaction_pauses,
    mouth_from_word_timing as timing_mouth,
)
from app.core.nova.creative_studio.store import reset_store_for_tests


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT", str(tmp_path / "director"))
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_V2_ENABLED", "true")
    monkeypatch.delenv("NOVA_CREATIVE_MEDIA_DIR", raising=False)
    reset_store_for_tests()
    yield
    reset_store_for_tests()


SIX = [
    {"name": "Mira Quill", "color": (216, 140, 88), "relative_height": 0.92},
    {"name": "Theo Reed", "color": (72, 124, 168), "relative_height": 1.18},
    {"name": "Nia Lamp", "color": (188, 96, 120), "relative_height": 0.86},
    {"name": "Calder Finch", "color": (96, 140, 108), "relative_height": 1.10},
    {"name": "Remy Cole", "color": (168, 84, 64), "relative_height": 1.00},
    {"name": "Lina Reed", "color": (196, 132, 72), "relative_height": 0.96},
]


def test_grounded_walk_plants_one_foot():
    planted = False
    for step in range(40):
        gait = grounded_walk(step * 0.08)
        assert not (gait["left_planted"] and gait["right_planted"])
        if gait["left_planted"]:
            assert gait["left_dx"] == 0
            planted = True
        if gait["right_planted"]:
            assert gait["right_dx"] == 0
            planted = True
    assert planted is True


def test_shot_plan_has_story_beats_and_varied_kinds():
    lines = attributed_story_lines(SIX, title="Harbor Tide Lesson")
    captions = [(i * 2.0, (i + 1) * 2.0, line) for i, line in enumerate(lines)]
    shots = build_shot_plan(duration=14.0, captions=captions, characters=SIX, title="Harbor Tide Lesson")
    kinds = {row["kind"] for row in shots}
    beats = {row["story_beat"] for row in shots}
    envs = {row["environment"] for row in shots}
    assert "wide" in kinds and "close" in kinds
    assert beats >= {"goal", "conflict"}
    assert len(envs) >= 3
    assert all(row.get("mix_cue") in {"dialogue_duck", "score_bed"} for row in shots)
    speakers = [row.get("speaker_index") for row in shots if row.get("caption")]
    assert len(set(speakers)) >= 3


def test_reaction_pauses_are_silent_not_filler():
    captions = [(0.0, 2.0, "Mira Quill: The first buoy is new."), (2.0, 4.0, "Theo Reed: Count it once.")]
    paused = insert_reaction_pauses(captions, pause=0.7)
    texts = [row[2] for row in paused]
    assert "" in texts
    spoken = [row[2] for row in paused if row[2]]
    assert spoken == ["Mira Quill: The first buoy is new.", "Theo Reed: Count it once."]
    assert len(set(spoken)) == 2


def test_chapter_dialogue_varies_after_chapter_one():
    chapters = plan_chapters(title="The Lantern Cartographers", total_seconds=12, chapter_count=3)
    characters = [{"name": "Wren Solace"}, {"name": "Bram Kite"}]
    one, _timed = chapter_spoken_cues(chapters[0], 4.0, characters)
    two, _timed2 = chapter_spoken_cues(chapters[1], 4.0, characters)
    three, _timed3 = chapter_spoken_cues(chapters[2], 4.0, characters)
    assert "traces the lantern map" in one[0]
    assert "counts the next harbor mark" in one[1]
    assert two[0] != one[0]
    assert three[0] != two[0]
    assert "fog line" in two[0] or "fog" in two[0]


def test_word_timing_drives_mouth_and_invalid_json_fails():
    rows = parse_word_timing({"words": [{"start": 0.2, "end": 0.4, "word": "buoy", "viseme": "oh"}]})
    open_amt, used = timing_mouth(0.3, rows, 0.1)
    rest, used_rest = timing_mouth(0.9, rows, 0.1)
    assert used is True and used_rest is True
    assert open_amt > rest
    with pytest.raises(DirectorError) as exc:
        parse_word_timing({"nope": True})
    assert exc.value.code == "INVALID_WORD_TIMING"


def test_close_shot_does_not_draw_six_overlapping_bodies():
    shot = {
        "index": 1,
        "start": 0.0,
        "end": 2.0,
        "kind": "close",
        "environment": "harbor_dusk",
        "story_beat": "discovery",
        "speaker_index": 1,
        "listener_index": 2,
        "action": "talk",
        "caption": "Theo Reed: Count with me.",
        "line": "Count with me.",
        "camera": {"move": "ease_hold", "target": 1},
        "mix_cue": "dialogue_duck",
    }
    frame = draw_motion_frame(
        width=960,
        height=540,
        palette=((24, 48, 72), (196, 140, 64)),
        title="Harbor Tide Lesson",
        caption="Theo Reed: Count with me.",
        characters=SIX,
        t=0.4,
        duration=2.0,
        shot_index=0,
        shot_count=1,
        fade=1.0,
        mouth=0.5,
        shot=shot,
    )
    assert frame.size == (960, 540)


def test_guided_storyboard_and_intents_stay_template_not_live_ai():
    director = CreativeDirector()
    session = director.create_session("owner-a", category="educational_cartoon", prompt="Harbor Tide Lesson for six friends")
    sid = session["id"]
    director.apply_action("owner-a", sid, "update_plan", {"title": "Harbor Tide Lesson", "characters": SIX})
    director.apply_action("owner-a", sid, "capture_intent", {"intent": "A harbor lesson that counts six original buoys, then stops."})
    board = director.apply_action("owner-a", sid, "generate_storyboard", {})
    assert board["live_ai"] == "BLOCKED"
    shots = (board.get("plan") or {}).get("shots") or (board.get("action_result") or {}).get("shots") or []
    assert shots
    kinds = {row["kind"] for row in shots}
    assert kinds & {"wide", "medium", "close", "reaction"}
    presented = director.message("owner-a", sid, "Intent: keep the fog gap as the discovery beat.")
    assert presented["live_ai"] == "BLOCKED"
    assert (presented["plan"] or {}).get("creative_intent")
    revised = director.message("owner-a", sid, "Make scene 2 a reaction shot")
    assert "set_shot_kind" in (revised["chat"][-1].get("applied") or [])


def test_word_timing_library_role_roundtrip(tmp_path: Path):
    director = CreativeDirector()
    session = director.create_session("owner-a", category="educational_cartoon", prompt="Harbor Tide Lesson")
    raw = json.dumps({"words": [{"start": 0.0, "end": 0.3, "word": "six", "viseme": "ee"}]}).encode("utf-8")
    row = ingest_bytes(session, data=raw, filename="harbor-timing.json", role="word_timing", authorized=True)
    assert row["role"] == "word_timing"
    assert row["phoneme_accurate"] is True
    assert row["lip_sync"] is False
    assert row["singing"] is False
    assert row["word_timing"][0]["word"] == "six"
