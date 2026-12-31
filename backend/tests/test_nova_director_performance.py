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
    hydrate_placeholder_scenes,
    overlay_shot_edits,
    production_scenes,
    scene_pause_map,
    scene_spoken_lines,
    shot_at,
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


def test_silent_holds_keep_reaction_shot_instead_of_jumping_to_last():
    captions = insert_reaction_pauses(
        [(0.0, 1.5, "Mira Quill: The first buoy is new."), (1.5, 3.0, "Theo Reed: Count it once.")],
        pause=0.8,
    )
    shots = build_shot_plan(
        captions=captions,
        characters=SIX,
        duration=4.6,
        title="Harbor Tide Lesson",
    )
    silent = next(row for row in shots if not str(row.get("caption") or "").strip())
    found = shot_at(shots, (float(silent["start"]) + float(silent["end"])) / 2)
    assert found["kind"] == "reaction"
    assert found["index"] == silent["index"]
    assert found["index"] != shots[-1]["index"]


def test_short_cues_do_not_invert_when_pause_is_inserted():
    paused = insert_reaction_pauses(
        [(0.0, 0.3, "Mira Quill: Hi."), (0.3, 1.4, "Theo Reed: Count.")],
        pause=0.7,
    )
    for start, end, _text in paused:
        assert end >= start
    spoken = [row[2] for row in paused if row[2]]
    assert spoken == ["Mira Quill: Hi.", "Theo Reed: Count."]
    twice = insert_reaction_pauses(paused, pause=0.7)
    assert twice == paused


def test_one_cast_storyboard_does_not_crash():
    scenes = production_scenes([{"name": "Mira Quill"}], duration=12, title="Harbor Tide Lesson")
    assert 1 <= len(scenes) <= 6
    director = CreativeDirector()
    session = director.create_session("owner-a", category="educational_cartoon", prompt="Harbor Tide Lesson")
    director.apply_action("owner-a", session["id"], "update_plan", {"title": "Harbor Tide Lesson", "characters": [{"name": "Mira Quill"}]})
    board = director.apply_action("owner-a", session["id"], "generate_storyboard", {})
    shots = (board.get("plan") or {}).get("shots") or []
    assert shots


def test_storyboard_invalidates_stale_approvals_and_overlay_keeps_kind():
    director = CreativeDirector()
    session = director.create_session("owner-a", category="educational_cartoon", prompt="Harbor Tide Lesson")
    sid = session["id"]
    director.apply_action("owner-a", sid, "update_plan", {"title": "Harbor Tide Lesson", "characters": SIX})
    before_approve = director.get_session("owner-a", sid)
    director.approve(
        "owner-a",
        sid,
        action="start_local_preview",
        plan_version=before_approve["plan_version"],
        effect="local_illustrated_preview",
    )
    before = director.get_session("owner-a", sid)
    assert any(row.get("valid") for row in before.get("approvals") or [])
    board = director.apply_action("owner-a", sid, "generate_storyboard", {})
    after = director.get_session("owner-a", sid)
    assert not any(row.get("valid") for row in after.get("approvals") or [])
    assert after["plan_version"] > before["plan_version"]
    generated = (board.get("plan") or {}).get("shots") or []
    spoken = next(row for row in generated if str(row.get("caption") or "").strip())
    stored = [{"scene_index": spoken["scene_index"], "kind": "close", "caption": spoken["caption"]}]
    merged = overlay_shot_edits(stored, generated)
    hit = next(row for row in merged if row["scene_index"] == spoken["scene_index"] and str(row.get("caption") or "").strip())
    assert hit["kind"] == "close"


def test_per_scene_pause_map_and_capture_intent_does_not_rewind():
    from app.core.nova.creative_studio.director_acceptance import _cues_from_encoded, _plan_preview_kwargs

    scenes = [
        {"index": 1, "dialogue": "Mira Quill: One.", "reaction_pause": 1.1},
        {"index": 2, "dialogue": "Theo Reed: Two.", "reaction_pause": 0.4},
    ]
    assert scene_pause_map(scenes) == {1: 1.1, 2: 0.4}
    encoded = {
        "timed_cues": [
            {"start": 0.0, "end": 1.3, "text": "Mira Quill: One."},
            {"start": 1.3, "end": 2.0, "text": ""},
            {"start": 2.0, "end": 3.4, "text": "Theo Reed: Two."},
        ]
    }
    sidecar = _cues_from_encoded(encoded, [(0.0, 3.4, "stale")])
    assert sidecar[1][2] == ""
    assert sidecar[0][2] == "Mira Quill: One."
    director = CreativeDirector()
    session = director.create_session("owner-a", category="educational_cartoon", prompt="Harbor Tide Lesson")
    sid = session["id"]
    director.apply_action("owner-a", sid, "update_plan", {"title": "Harbor Tide Lesson", "characters": SIX})
    director.apply_action("owner-a", sid, "create_project", {"title": "Harbor Tide Lesson"})
    after_create = director.get_session("owner-a", sid)
    assert after_create["next_action"] == "generate_script"
    director.apply_action("owner-a", sid, "capture_intent", {"intent": "Keep six original buoys."})
    after_intent = director.get_session("owner-a", sid)
    assert after_intent["next_action"] == "generate_script"
    assert not any(row.get("valid") for row in after_intent.get("approvals") or [])
    director.apply_action("owner-a", sid, "generate_storyboard", {})
    boarded = director.get_session("owner-a", sid)
    preview = _plan_preview_kwargs(boarded, seconds=12.0, fallback_lines=["stale fixture"], characters=SIX)
    assert preview["shot_plan"]
    assert preview["dialogue"][0] != "stale fixture"


def test_scene_kind_targets_spoken_shot_not_pause_index():
    captions = insert_reaction_pauses(
        [(0.0, 2.0, "Mira Quill: The first buoy is new."), (2.0, 4.0, "Theo Reed: Count it once.")],
        pause=0.7,
    )
    shots = build_shot_plan(captions=captions, characters=SIX, duration=4.0, title="Harbor Tide Lesson")
    assert shots[0]["scene_index"] == 1 and str(shots[0]["caption"]).strip()
    assert shots[1]["scene_index"] == 1 and not str(shots[1]["caption"]).strip()
    spoken_two = next(row for row in shots if row["scene_index"] == 2 and str(row.get("caption") or "").strip())
    stored = [{"index": 2, "scene_index": 2, "kind": "close", "caption": spoken_two["caption"]}]
    merged = overlay_shot_edits(stored, shots)
    hold = next(row for row in merged if row["scene_index"] == 1 and not str(row.get("caption") or "").strip())
    spoken = next(row for row in merged if row["scene_index"] == 2 and str(row.get("caption") or "").strip())
    assert hold["kind"] == "reaction"
    assert spoken["kind"] == "close"
    director = CreativeDirector()
    session = director.create_session("owner-a", category="educational_cartoon", prompt="Harbor Tide Lesson")
    sid = session["id"]
    director.apply_action("owner-a", sid, "update_plan", {"title": "Harbor Tide Lesson", "characters": SIX})
    director.apply_action("owner-a", sid, "generate_storyboard", {})
    revised = director.message("owner-a", sid, "Make scene 2 a close shot")
    plan = revised.get("plan") or {}
    spoken_hits = [row for row in plan.get("shots") or [] if int(row.get("scene_index") or 0) == 2 and str(row.get("caption") or "").strip()]
    holds = [row for row in plan.get("shots") or [] if int(row.get("scene_index") or 0) == 1 and not str(row.get("caption") or "").strip()]
    assert spoken_hits and spoken_hits[0]["kind"] == "close"
    assert not holds or holds[0]["kind"] != "close"


def test_final_scene_pause_and_description_only_preview_lines():
    from app.core.nova.creative_studio.director_acceptance import _plan_preview_kwargs
    from app.core.nova.creative_studio.director_performance import scene_spoken_lines

    paused = insert_reaction_pauses(
        [(0.0, 2.0, "Mira Quill: One."), (2.0, 4.0, "Theo Reed: Two.")],
        after={2: 0.8},
    )
    assert paused[-1][2] == ""
    assert paused[-2][2] == "Theo Reed: Two."
    for start, end, _text in paused:
        assert end >= start
    scenes = [
        {"index": 1, "dialogue": "Mira Quill: Spoken."},
        {"index": 2, "description": "Theo Reed: Count the fog gap."},
    ]
    assert scene_spoken_lines(scenes) == ["Mira Quill: Spoken.", "Theo Reed: Count the fog gap."]
    preview = _plan_preview_kwargs(
        {"plan": {"scenes": scenes}},
        seconds=8.0,
        fallback_lines=["stale fixture"],
        characters=SIX,
    )
    assert preview["dialogue"] == ["Mira Quill: Spoken.", "Theo Reed: Count the fog gap."]


def test_empty_plan_placeholders_do_not_replace_storyboard_dialogue():
    from app.core.nova.creative_studio.director_performance import scene_spoken_lines

    placeholders = [
        {"index": 1, "dialogue": "", "description": "Original planned beat 1 for Educational cartoon."},
        {"index": 2, "dialogue": "", "description": "Original planned beat 2 for Educational cartoon."},
    ]
    assert scene_spoken_lines(placeholders) == []
    director = CreativeDirector()
    session = director.create_session("owner-a", category="educational_cartoon", prompt="Harbor Tide Lesson")
    sid = session["id"]
    director.apply_action("owner-a", sid, "update_plan", {"title": "Harbor Tide Lesson", "characters": SIX})
    board = director.apply_action("owner-a", sid, "generate_storyboard", {})
    plan = board.get("plan") or {}
    spoken = " ".join(str(row.get("dialogue") or "") for row in plan.get("scenes") or [])
    assert "Original planned beat" not in spoken
    assert "Mira Quill" in spoken
    assert "channel marks" in spoken


def test_storyboard_hydrates_placeholders_without_dropping_edits_or_expanding():
    scenes = [
        {
            "index": 1,
            "dialogue": "",
            "description": "Original planned beat 1 for Harbor Lamp Co.",
            "reaction_pause": 0.8,
            "duration_seconds": 4.0,
            "camera": "close",
        },
        {"index": 2, "dialogue": "Mira Quill: Keep this harbor line.", "description": "keep"},
        {"index": 3, "dialogue": "", "description": "Original planned beat 3 for Harbor Lamp Co."},
    ]
    filled = hydrate_placeholder_scenes(scenes, SIX, duration=12, title="Harbor Tide Lesson")
    assert len(filled) == 3
    assert filled[0]["reaction_pause"] == 0.8
    assert filled[0]["camera"] == "close"
    assert filled[0]["duration_seconds"] == 4.0
    assert "Original planned beat" not in (filled[0].get("dialogue") or "")
    assert filled[1]["dialogue"] == "Mira Quill: Keep this harbor line."
    assert "Original planned beat" not in (filled[2].get("dialogue") or "")
    director = CreativeDirector()
    session = director.create_session(
        "owner-a",
        category="social_media_video",
        prompt="Harbor Lamp Co evening, a fictional lantern shop.",
    )
    sid = session["id"]
    director.apply_action("owner-a", sid, "update_plan", {"title": "Harbor Lamp Co evening", "characters": SIX[:2]})
    director.message("owner-a", sid, "pause after scene 1")
    before = director.get_session("owner-a", sid)
    assert len((before.get("plan") or {}).get("scenes") or []) == 3
    board = director.apply_action("owner-a", sid, "generate_storyboard", {})
    after_scenes = (board.get("plan") or {}).get("scenes") or []
    assert len(after_scenes) == 3
    first = next(row for row in after_scenes if int(row.get("index") or 0) == 1)
    assert first.get("reaction_pause") == 0.8
    spoken = scene_spoken_lines(after_scenes)
    assert spoken
    assert all("Original planned beat" not in line for line in spoken)


def test_short_cast_fills_all_six_placeholder_scenes():
    placeholders = [
        {"index": index + 1, "dialogue": "", "description": f"Original planned beat {index + 1} for Educational cartoon."}
        for index in range(6)
    ]
    filled = hydrate_placeholder_scenes(placeholders, [{"name": "Mira Quill"}], duration=12, title="Harbor Tide Lesson")
    assert len(filled) == 6
    spoken = scene_spoken_lines(filled)
    assert len(spoken) == 6
    assert len(set(spoken)) == 6
    assert all("Original planned beat" not in line for line in spoken)
    director = CreativeDirector()
    session = director.create_session("owner-a", category="educational_cartoon", prompt="Harbor Tide Lesson")
    board = director.apply_action("owner-a", session["id"], "generate_storyboard", {})
    after = (board.get("plan") or {}).get("scenes") or []
    assert len(after) == 6
    assert len(scene_spoken_lines(after)) == 6
    assert all("Original planned beat" not in str(row.get("dialogue") or "") for row in after)
