"""Size-aware six-character staging and speaker-matched captions. Fictional only."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.core.nova.creative_studio.director import CreativeDirector
from app.core.nova.creative_studio.director_acceptance import FIXTURES, _session_fixture, render_category_preview
from app.core.nova.creative_studio.director_motion import (
    assemble_talking_clip,
    attributed_dialogue,
    clamp_overlay_bars,
    draw_motion_frame,
    parse_spoken_caption,
    safe_cast_slots,
    speaker_index_for_caption,
    timed_speech_cues,
    voice_kind_label,
)


SIX = FIXTURES["educational_cartoon"]["characters"]


def _boxes_overlap(a, b, *, pad: int = 1) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > pad and min(a[3], b[3]) - max(a[1], b[1]) > pad


def test_safe_cast_slots_six_characters_do_not_overlap_or_leave_frame():
    width, height = 960, 540
    title_bar, caption_bar = 70, 70
    heights = [float(row["relative_height"]) for row in SIX]
    slots = safe_cast_slots(6, width=width, height=height, title_bar=title_bar, caption_bar=caption_bar, relative_heights=heights)
    assert len(slots) == 6
    for slot in slots:
        left, top, right, bottom = slot["box"]
        assert left >= 0
        assert top >= title_bar - 8
        assert right <= width
        assert bottom <= height - caption_bar + 8
        assert bottom > top
        assert right > left
    for i, slot in enumerate(slots):
        for other in slots[i + 1 :]:
            assert not _boxes_overlap(slot["box"], other["box"]), (slot["box"], other["box"])


def test_safe_cast_slots_keeps_band_when_overlays_are_taller_than_frame():
    width, height = 320, 180
    title_bar, caption_bar = clamp_overlay_bars(height, 120, 90)
    assert title_bar + caption_bar + 36 <= height - 16
    slots = safe_cast_slots(
        2,
        width=width,
        height=height,
        title_bar=120,
        caption_bar=90,
        relative_heights=[1.0, 1.18],
    )
    assert len(slots) == 2
    for slot in slots:
        _left, top, _right, bottom = slot["box"]
        assert top >= title_bar - 8
        assert bottom <= height - caption_bar + 8
        assert bottom > top


def test_session_fixture_does_not_replace_attributed_captions_with_prompt():
    fx = _session_fixture(
        "educational_cartoon",
        {
            "title": FIXTURES["educational_cartoon"]["title"],
            "prompt": "Harbor Tide Lesson six friends count the buoys",
            "plan": {"title": FIXTURES["educational_cartoon"]["title"], "characters": SIX},
        },
    )
    assert fx["captions"][0].startswith("Mira Quill:")
    assert "Six buoys mark the harbor path." in fx["captions"][0]
    assert fx["characters"][1]["name"] == "Theo Reed"
    assert fx["characters"][1]["relative_height"] == 1.18
    assert fx["characters"][1]["wardrobe"] == "navy vest"


def test_speaker_caption_matches_named_cast_member():
    assert parse_spoken_caption("Mira Quill: Six buoys mark the harbor path.") == (
        "Mira Quill",
        "Six buoys mark the harbor path.",
    )
    assert speaker_index_for_caption("Calder Finch: Four leans toward the channel.", SIX) == 3
    assert speaker_index_for_caption("Unknown: hello", SIX) is None
    assert parse_spoken_caption("Lina Reed: Six, and the lesson is done.", SIX) == (
        "Lina Reed",
        "Six, and the lesson is done.",
    )
    assert speaker_index_for_caption("Lina Reed: Six, and the lesson is done.", SIX) == 5
    assert parse_spoken_caption("Remy Cole: Five is the last red mark.", SIX)[0] == "Remy Cole"


def test_long_speaker_name_is_not_reassigned_to_another_cast_member():
    long_name = "Christopher Wren Harborstone"
    assert len(long_name) > 25
    caption = f"{long_name}: I count the last red buoy."
    speaker, line = parse_spoken_caption(caption)
    assert speaker == long_name
    assert line == "I count the last red buoy."
    rows = attributed_dialogue([caption], SIX)
    assert rows[0].startswith(long_name)
    assert "Mira Quill:" not in rows[0]
    cast = [{"name": long_name, "color": (216, 140, 88)}, *SIX]
    assert speaker_index_for_caption(caption, cast) == 0


def test_lowercase_cast_prefix_does_not_duplicate_speaker():
    from app.core.nova.creative_studio.director_motion import format_spoken_caption

    pip = [{"name": "Pip Quill", "color": (216, 140, 88)}]
    captions = [(0.0, 1.0, "Pip Quill: I folded a paper moon.")]
    timed = timed_speech_cues(captions, ["pip quill: I folded a paper moon."], 1.0, characters=pip)
    assert timed[0][2] == "Pip Quill: I folded a paper moon."
    assert timed[0][2].casefold().count("pip quill:") == 1
    assert format_spoken_caption("Pip Quill", "pip quill:") == "Pip Quill:"
    empty = timed_speech_cues([(0.0, 1.0, "Pip Quill:")], ["pip quill:"], 1.0, characters=pip)
    assert empty[0][2] == "Pip Quill:"
    assert empty[0][2].casefold().count("pip quill:") == 1
    assert speaker_index_for_caption(empty[0][2], pip) == 0
    assert parse_spoken_caption("Pip Quill", pip) == (None, "Pip Quill")
    named_line = attributed_dialogue(["Pip Quill"], pip)
    assert named_line[0] == "Pip Quill: Pip Quill"


def test_casefold_prefix_does_not_slice_by_original_length():
    from app.core.nova.creative_studio.director_motion import format_spoken_caption

    street = [{"name": "Lina Straße", "color": (120, 160, 88)}]
    speaker, line = parse_spoken_caption("LINA STRASSE: The last red buoy.", street)
    assert speaker == "Lina Straße"
    assert line == "The last red buoy."
    assert format_spoken_caption("Lina Straße", "LINA STRASSE: The last red buoy.") == "Lina Straße: The last red buoy."


def test_particle_and_accented_names_stay_attributed():
    assert parse_spoken_caption("Jean de la Roche: The lamp is lit.") == (
        "Jean de la Roche",
        "The lamp is lit.",
    )
    assert parse_spoken_caption("María José: Hola.")[0] == "María José"
    rows = attributed_dialogue(["Jean de la Roche: The lamp is lit."], SIX)
    assert rows[0].startswith("Jean de la Roche:")
    assert "Mira Quill:" not in rows[0]


def test_instructional_colon_is_not_treated_as_a_speaker():
    raw = "Count with me: one, then two."
    assert parse_spoken_caption(raw) == (None, raw)
    assert parse_spoken_caption("Note: six buoys mark the harbor path.") == (
        None,
        "Note: six buoys mark the harbor path.",
    )
    heading = "End of the Lesson: six buoys remain."
    assert parse_spoken_caption(heading) == (None, heading)
    assert parse_spoken_caption("Next Step: Count the buoys.") == (None, "Next Step: Count the buoys.")
    assert parse_spoken_caption("Please Note: the lamp is lit.") == (None, "Please Note: the lamp is lit.")
    assert parse_spoken_caption("A Lesson: six buoys remain.") == (None, "A Lesson: six buoys remain.")
    assert parse_spoken_caption("Time:10:30") == (None, "Time:10:30")
    assert parse_spoken_caption("HTTP://example.com") == (None, "HTTP://example.com")
    assert parse_spoken_caption("Step:1: Count with me.") == (None, "Step:1: Count with me.")
    assert parse_spoken_caption("Mira Quill : Six buoys mark the harbor path.") == (
        "Mira Quill",
        "Six buoys mark the harbor path.",
    )
    assert parse_spoken_caption("The Count: The lamp is lit.") == ("The Count", "The lamp is lit.")
    rows = attributed_dialogue(["The Count: The lamp is lit."], SIX)
    assert rows[0].startswith("The Count:")
    assert "Mira Quill:" not in rows[0]
    rows = attributed_dialogue([raw], SIX)
    assert rows[0].startswith("Mira Quill:")
    assert "one, then two" in rows[0]
    assert speaker_index_for_caption(raw, SIX) is None


def test_commercial_lesson_is_not_routed_to_childrens_story():
    director = CreativeDirector()
    assert director._guess_category("Northwind Kettle commercial lesson") == "business_commercial"
    assert director._guess_category("educational cartoon about harbor buoys") == "educational_cartoon"
    assert director._guess_category("children bedtime story") == "childrens_story"
    assert director._guess_category("Harbor Tide Lesson") is None


def test_voice_kind_labels_recorded_synthetic_and_instrumental(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert voice_kind_label({"ok": True, "engine": "imported_audio"}) == "imported_recorded"
    assert voice_kind_label({"ok": True, "engine": "espeak-ng"}) == "synthetic_narration"
    assert voice_kind_label({"ok": False}) == "instrumental_only"
    from PIL import Image

    still = tmp_path / "still.png"
    Image.new("RGB", (16, 16), (40, 50, 60)).save(still)

    def _fake_encode(**_kwargs):
        return {"ok": True, "path": str(tmp_path / "out.mp4")}

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_motion.encode_imported_still_motion",
        _fake_encode,
    )
    result = assemble_talking_clip(
        work=tmp_path / "encode",
        output=tmp_path / "out.mp4",
        seconds=1.0,
        width=320,
        height=180,
        palette=((24, 48, 72), (196, 140, 64)),
        title="Harbor Tide Lesson",
        characters=[{"name": "Mira Quill", "color": (216, 140, 88)}],
        captions=[(0.0, 1.0, "Mira Quill: hello")],
        dialogue=["Mira Quill: hello"],
        fps=6,
        imported_still=still,
        skip_speech=True,
    )
    assert result["voice_kind"] == "instrumental_only"


def test_wrapped_title_bar_does_not_cover_cast_heads():
    title = "Harbor Tide Lesson — six friends count the buoys along the evening channel marker path"
    frame = draw_motion_frame(
        width=960,
        height=540,
        palette=((36, 64, 96), (212, 176, 112)),
        title=title,
        caption="Mira Quill: Six buoys mark the harbor path.",
        characters=SIX,
        t=0.4,
        duration=2.0,
        shot_index=0,
        shot_count=2,
        fade=1.0,
        mouth=0.5,
    )
    bar_color = (16, 14, 12)
    bar_end = 0
    for y in range(frame.size[1]):
        if frame.getpixel((12, y)) == bar_color:
            bar_end = y + 1
        else:
            break
    assert bar_end >= 64
    wardrobe = {tuple(character["color"]) for character in SIX}
    for x in range(0, 960, 3):
        for y in range(0, bar_end):
            assert frame.getpixel((x, y)) not in wardrobe


def test_short_preview_with_cta_keeps_cast_out_of_overlay_bars():
    frame = draw_motion_frame(
        width=320,
        height=180,
        palette=((36, 64, 96), (212, 176, 112)),
        title="Harbor Tide Lesson — six friends count the buoys along the evening channel",
        caption="Mira Quill: Six buoys mark the harbor path.",
        characters=SIX[:2],
        t=0.4,
        duration=2.0,
        shot_index=0,
        shot_count=2,
        fade=1.0,
        mouth=0.5,
        cta="Shop Harbor Lamp Co tonight",
    )
    bar_color = (16, 14, 12)
    top_end = 0
    for y in range(frame.size[1]):
        if frame.getpixel((8, y)) == bar_color:
            top_end = y + 1
        else:
            break
    bottom_start = frame.size[1]
    for y in range(frame.size[1] - 1, -1, -1):
        if frame.getpixel((8, y)) == bar_color:
            bottom_start = y
        else:
            break
    wardrobe = {tuple(character["color"]) for character in SIX[:2]}
    for x in range(0, 320, 3):
        for y in range(0, top_end):
            assert frame.getpixel((x, y)) not in wardrobe
        for y in range(bottom_start, 180):
            assert frame.getpixel((x, y)) not in wardrobe
    assert top_end + (180 - bottom_start) < 180 - 24


def test_timed_speech_cues_keep_speaker_prefix():
    captions = [(0.0, 1.0, "Mira Quill: Six buoys mark the harbor path."), (1.0, 2.0, "Theo Reed: Count with me.")]
    timed = timed_speech_cues(captions, ["Six buoys mark the harbor path.", "Count with me."], 2.0)
    assert timed[0][2].startswith("Mira Quill:")
    assert timed[1][2].startswith("Theo Reed:")
    assert "Six buoys" in timed[0][2]


def test_draw_motion_frame_keeps_six_distinct_wardrobe_colors():
    frame = draw_motion_frame(
        width=960,
        height=540,
        palette=((36, 64, 96), (212, 176, 112)),
        title="Harbor Tide Lesson",
        caption="Mira Quill: Six buoys mark the harbor path.",
        characters=SIX,
        t=0.4,
        duration=2.0,
        shot_index=0,
        shot_count=2,
        fade=1.0,
        mouth=0.5,
    )
    assert frame.size == (960, 540)
    pixels = set()
    for character in SIX:
        pixels.add(tuple(character["color"]))
    found = 0
    for color in pixels:
        match = 0
        for x in range(0, 960, 4):
            for y in range(80, 450, 4):
                if frame.getpixel((x, y)) == color:
                    match += 1
        if match >= 8:
            found += 1
    assert found >= 6


def test_missing_assigned_artwork_fails_closed(tmp_path: Path):
    from app.core.nova.creative_studio.director import DirectorError

    with pytest.raises(DirectorError) as exc:
        assemble_talking_clip(
            work=tmp_path / "encode",
            output=tmp_path / "missing.mp4",
            seconds=1.0,
            width=320,
            height=180,
            palette=((24, 48, 72), (196, 140, 64)),
            title="Harbor Tide Lesson",
            characters=[{"name": "Mira Quill", "color": (216, 140, 88), "image_path": str(tmp_path / "absent.png")}],
            captions=[(0.0, 1.0, "Mira Quill: hello")],
            dialogue=["Mira Quill: hello"],
            fps=6,
        )
    assert exc.value.code == "ASSET_MISSING"
    assert "generic" in exc.value.message.lower() or "substitute" in exc.value.message.lower()


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required")
def test_educational_cartoon_short_encode_speaker_captions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS", "2")
    session = {
        "id": "sess_lesson",
        "owner_id": "owner-a",
        "category": "educational_cartoon",
        "title": "Harbor Tide Lesson — six friends count the buoys",
        "prompt": "Harbor Tide Lesson six friends count the buoys",
        "preview_epoch": 0,
        "plan": {
            "title": "Harbor Tide Lesson — six friends count the buoys",
            "characters": SIX,
        },
    }
    result = render_category_preview(session, tmp_path / "accept")
    assert result["acceptance_id"] == "B01"
    assert result["quality"]["cast_count"] == 6
    assert result["quality"]["lip_sync"] is False
    assert result["quality"]["phoneme_accurate"] is False
    assert result["quality"]["voice_kind"] in {"synthetic_narration", "instrumental_only"}
    assert result["quality"]["human_av_review"] == "NOT_RUN"
    video = next(row for row in result["artifacts"] if row["kind"] == "video")
    srt = next(row for row in result["artifacts"] if row["kind"] == "caption")
    assert Path(video["path"]).is_file()
    text = Path(srt["path"]).read_text(encoding="utf-8")
    assert "Mira Quill:" in text
    assert "Lina Reed:" in text
    assert "Mahyen" not in text
    assert result["quality"]["motion_probe"]["stuck_frame"] is False
    assert result["quality"]["motion_probe"]["black_frame"] is False
