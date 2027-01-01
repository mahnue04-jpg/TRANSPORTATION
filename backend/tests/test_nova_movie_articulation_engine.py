"""Articulated Movie Studio engine, speech visemes, and automatic rejection gates."""

from __future__ import annotations

import array
import math
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from app.core.nova.creative_studio.director_movie_bridge import director_movie_tools
from app.core.nova.creative_studio.director_protect import is_protected_project
from app.core.nova.creative_studio.flags import RELEASE_STOP_ACTIVE
from app.core.nova.creative_studio.movie_articulation import pose_character, reports_are_whole_image_only
from app.core.nova.creative_studio.movie_encode import encode_imported_movie
from app.core.nova.creative_studio.movie_lipsync import speech_driven_visemes
from app.core.nova.creative_studio.movie_quality import assert_encoded_output_acceptable
from app.core.nova.creative_studio.movie_render import MovieRenderError, render_imported_frame
from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav


def _figure(path: Path, color: tuple[int, int, int]) -> Path:
    image = Image.new("RGBA", (80, 140), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((22, 6, 58, 42), fill=color + (255,))
    draw.rectangle((24, 40, 56, 88), fill=color + (255,))
    draw.rectangle((8, 44, 24, 86), fill=color + (255,))
    draw.rectangle((56, 44, 72, 86), fill=color + (255,))
    draw.rectangle((26, 88, 38, 132), fill=color + (255,))
    draw.rectangle((42, 88, 54, 132), fill=color + (255,))
    image.save(path)
    return path


def _tone(path: Path, seconds: float = 1.0, frequency: float = 220.0) -> Path:
    return write_synthetic_tone_wav(path, seconds=seconds, frequency=frequency, amplitude=0.25)


class ArticulationEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.work = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_pose_moves_limbs_instead_of_rotating_the_whole_image(self):
        art = _figure(self.work / "walker.png", (40, 90, 160))
        sprite = Image.open(art).convert("RGBA")
        first, report_a = pose_character(sprite, gesture="walk", phase=0.2, speaking=False)
        second, report_b = pose_character(sprite, gesture="walk", phase=1.8, speaking=True, viseme="open", blink=True)
        self.assertTrue(report_a["articulated"])
        self.assertFalse(report_a["whole_image_transform"])
        self.assertGreater(report_b["parts_moved"], 0)
        diff = ImageChops.difference(first, second)
        self.assertIsNotNone(diff.getbbox())
        self.assertFalse(reports_are_whole_image_only([report_a, report_b]))

    def test_whole_image_only_reports_are_rejected(self):
        silent = self.work / "silent.wav"
        with wave.open(str(silent), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(24000)
            handle.writeframes(b"\x00\x00" * 2400)
        with self.assertRaises(MovieRenderError) as caught:
            assert_encoded_output_acceptable(
                audio_wav=silent,
                articulation_reports=[{"articulated": False, "whole_image_transform": True, "max_part_angle": 0}],
            )
        self.assertEqual(caught.exception.code, "AUDIO_SILENT")
        audible = _tone(self.work / "audible.wav")
        with self.assertRaises(MovieRenderError) as caught:
            assert_encoded_output_acceptable(
                audio_wav=audible,
                articulation_reports=[{"articulated": False, "whole_image_transform": True, "max_part_angle": 0}],
            )
        self.assertEqual(caught.exception.code, "WHOLE_IMAGE_ANIMATION")

    def test_speech_visemes_follow_audible_dialogue_and_text(self):
        voice = self.work / "line.wav"
        rate = 24000
        samples = array.array(
            "h",
            (
                int(7000 * math.sin(2 * math.pi * 240 * n / rate)) if 0.2 <= n / rate < 0.8 else 0
                for n in range(rate)
            ),
        )
        with wave.open(str(voice), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(samples.tobytes())
        result = speech_driven_visemes(voice, self.work, frames=12, fps=12, dialogue="Hello friends")
        shapes = result["visemes"]
        self.assertEqual(shapes[0], "rest")
        self.assertTrue(any(shape != "rest" for shape in shapes[3:9]))
        self.assertTrue(result["speech_driven"])
        self.assertTrue(result["phoneme_aligned_lip_sync"])

    def test_encode_rejects_silent_soundtrack_and_keeps_release_stop(self):
        art = _figure(self.work / "cast.png", (180, 70, 50))
        silent = self.work / "mute.wav"
        with wave.open(str(silent), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(24000)
            handle.writeframes(b"\x00\x00" * 24000)
        plan = {
            "preset_substituted": False,
            "scenes": [{
                "index": 1,
                "duration_seconds": 1.0,
                "camera": "static",
                "soundtrack_path": str(silent),
                "cast": [{
                    "id": "a", "name": "Fixture", "image_path": str(art),
                    "source": "imported_character_library", "role": "main",
                    "production_role": "main", "relative_height": 1.0, "rig": {},
                }],
            }],
        }
        with self.assertRaises(MovieRenderError) as caught:
            encode_imported_movie(plan, self.work / "silent.mp4", width=160, height=90)
        self.assertEqual(caught.exception.code, "AUDIO_SILENT")
        self.assertFalse((self.work / "silent.mp4").exists())
        self.assertTrue(RELEASE_STOP_ACTIVE)

    def test_three_character_walk_talk_interaction_encodes_with_audible_speech(self):
        cast = []
        for index, color in enumerate(((40, 90, 160), (180, 70, 50), (40, 140, 80))):
            path = _figure(self.work / f"c{index}.png", color)
            cast.append({
                "id": f"c{index}", "name": f"Cast {index}", "image_path": str(path),
                "source": "imported_character_library", "role": "main",
                "production_role": "main", "relative_height": 1.0, "rig": {},
            })
        scenes = []
        lines = ("We walk into the forest together.", "I can hear the river.", "Then we turn and answer.")
        for index, line in enumerate(lines):
            voice = self.work / f"line-{index}.wav"
            rate = 24000
            samples = array.array(
                "h",
                (int(6500 * math.sin(2 * math.pi * (200 + 40 * index) * n / rate)) for n in range(rate)),
            )
            with wave.open(str(voice), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(rate)
                handle.writeframes(samples.tobytes())
            scenes.append({
                "index": index + 1,
                "duration_seconds": 1.0,
                "camera": "static",
                "transition": "cut",
                "cast": cast,
                "speaker_id": cast[index]["id"],
                "dialogue": line,
                "dialogue_path": str(voice),
                "voice_id": f"v{index}",
                "interaction_enabled": True,
                "interaction": "turn toward the speaker",
                "movement": {"gesture": "walk" if index == 0 else "explain"},
            })
        output = self.work / "trio.mp4"
        encoded = encode_imported_movie({"preset_substituted": False, "scenes": scenes}, output, width=320, height=180)
        self.assertTrue(output.is_file())
        self.assertEqual(encoded["timed_dialogue_scenes"], 3)
        self.assertTrue(encoded["speech_driven_lip_sync"])
        self.assertTrue(encoded["articulated_character_animation"])
        self.assertFalse(encoded["whole_image_transform"])
        self.assertGreater(encoded["audio_peak"], 400)
        self.assertTrue(encoded["release_stop"])
        frame = render_imported_frame(scenes[1], width=320, height=180, frame_index=6, viseme="open", blink=True)
        self.assertEqual(frame.size, (320, 180))

    def test_director_tools_bind_movie_studio_and_protect_family_titles(self):
        tools = director_movie_tools()
        self.assertEqual(tools["animation"], "movie_articulation.pose_character")
        self.assertEqual(tools["rendering"], "movie_encode.encode_imported_movie")
        self.assertTrue(tools["release_stop"])
        self.assertTrue(is_protected_project(title="Magical Forest Adventure"))
        self.assertTrue(is_protected_project(title="AMICOR Kids: Little World Band"))
        self.assertFalse(is_protected_project(title="Harbor Tide Lesson"))

    def test_director_movie_bridge_ignores_product_stills_and_descriptions(self):
        from app.core.nova.creative_studio.director_movie_bridge import (
            build_director_movie_plan,
            session_has_imported_characters,
        )

        product = _figure(self.work / "product.png", (20, 20, 20))
        character = _figure(self.work / "character.png", (40, 90, 160))
        footage = self.work / "walk.mp4"
        footage.write_bytes(b"not-a-real-movie")
        product_session = {
            "library": [
                {"role": "product", "path": str(product)},
            ]
        }
        # imported_bundle resolves library rows; a product-only or footage movie
        # must stay on the existing Director movie path.
        self.assertFalse(session_has_imported_characters({"library": []}))
        character_session = {
            "owner_id": "owner-bridge",
            "id": "session-bridge",
            "library": [],
            "plan": {"scenes": [{"index": 1, "description": "A quiet forest path.", "dialogue": "", "duration_seconds": 2}]},
        }
        # Direct plan builder requires a character image; descriptions are not speech.
        from unittest.mock import patch

        with patch("app.core.nova.creative_studio.director_library.imported_bundle", return_value={"character": character}):
            self.assertTrue(session_has_imported_characters(character_session))
            plan = build_director_movie_plan(character_session, self.work / "bridge")
        self.assertEqual(plan["scenes"][0]["dialogue"], "")
        self.assertTrue(Path(plan["scenes"][0]["soundtrack_path"]).is_file())
        with patch(
            "app.core.nova.creative_studio.director_library.imported_bundle",
            return_value={"product": product, "footage": footage, "character": character},
        ):
            self.assertFalse(session_has_imported_characters(character_session))

    def test_opened_mouth_stays_with_the_posed_head(self):
        image = Image.new("RGBA", (80, 140), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((22, 6, 58, 42), fill=(40, 90, 160, 255))
        draw.rectangle((24, 40, 56, 88), fill=(40, 90, 160, 255))
        draw.rectangle((8, 44, 24, 86), fill=(40, 90, 160, 255))
        draw.rectangle((56, 44, 72, 86), fill=(40, 90, 160, 255))
        draw.rectangle((26, 88, 38, 132), fill=(40, 90, 160, 255))
        draw.rectangle((42, 88, 54, 132), fill=(40, 90, 160, 255))
        draw.rectangle((34, 32, 46, 40), fill=(180, 20, 40, 255))
        rest, _ = pose_character(image, gesture="walk", phase=1.2, speaking=True, viseme="rest")
        opened, _ = pose_character(image, gesture="walk", phase=1.2, speaking=True, viseme="wide")
        rest_mouth = [
            (x, y)
            for y in range(rest.height)
            for x in range(rest.width)
            if rest.getpixel((x, y))[0] > 140 and rest.getpixel((x, y))[1] < 60 and rest.getpixel((x, y))[3] > 20
        ]
        open_mouth = [
            (x, y)
            for y in range(opened.height)
            for x in range(opened.width)
            if opened.getpixel((x, y))[0] > 140 and opened.getpixel((x, y))[1] < 60 and opened.getpixel((x, y))[3] > 20
        ]
        self.assertTrue(rest_mouth and open_mouth)
        rest_ys = [y for _x, y in rest_mouth]
        open_ys = [y for _x, y in open_mouth]
        # Opening the mouth shifts its center a little. A split onto the torso
        # would leave part of the mouth behind while the head walks.
        self.assertLess(abs((sum(open_ys) / len(open_ys)) - (sum(rest_ys) / len(rest_ys))), 12)
        self.assertLess(max(open_ys) - min(open_ys), 16)
        self.assertLess(max(open_ys), 58)

    def test_later_dialogue_past_narration_is_spoken_locally(self):
        from unittest.mock import patch

        from app.core.nova.creative_studio.director_movie_bridge import build_director_movie_plan
        from app.core.nova.creative_studio.movie_quality import wav_levels

        character = _figure(self.work / "speaker.png", (40, 90, 160))
        narration = _tone(self.work / "short-narration.wav", seconds=1.0)
        session = {
            "plan": {
                "scenes": [
                    {"index": 1, "dialogue": "We walk into the forest.", "duration_seconds": 1.0},
                    {"index": 2, "dialogue": "The river is ahead and we answer together before the path turns.", "duration_seconds": 1.0},
                    {"index": 3, "dialogue": "", "duration_seconds": 1.0},
                ]
            }
        }
        with patch(
            "app.core.nova.creative_studio.director_library.imported_bundle",
            return_value={"character": character, "narration": narration},
        ):
            plan = build_director_movie_plan(session, self.work / "bridge-audio")
        later = Path(plan["scenes"][1]["dialogue_path"])
        silent_bed = Path(plan["scenes"][2]["soundtrack_path"])
        self.assertTrue(later.is_file())
        self.assertGreater(wav_levels(later)["peak"], 400)
        self.assertLessEqual(wav_levels(later)["duration_seconds"], 1.05)
        self.assertNotEqual(plan["scenes"][2]["soundtrack_path"], str(narration))
        self.assertTrue(silent_bed.is_file())
        self.assertGreater(wav_levels(silent_bed)["peak"], 400)

    def test_authored_dialogue_survives_an_empty_plan_cast(self):
        from app.core.nova.creative_studio.director_acceptance import _plan_preview_kwargs

        preview = _plan_preview_kwargs(
            {"plan": {"characters": [], "scenes": [{"index": 1, "dialogue": "Mira Quill: Spoken."}]}},
            seconds=4.0,
            fallback_lines=["stale fixture"],
            characters=[{"name": "Mira Quill"}],
        )
        self.assertEqual(preview["dialogue"], ["Mira Quill: Spoken."])
        generated = _plan_preview_kwargs(
            {
                "plan": {
                    "characters": [],
                    "title": "Harbor Tide Lesson",
                    "scenes": [{"index": 1, "dialogue": "Wren Solace: We start with the harbor path."}],
                    "spoken_cues": [{"start": 0, "end": 2, "text": "Wren Solace: We start with the harbor path."}],
                }
            },
            seconds=4.0,
            fallback_lines=["Mira Quill: Six buoys mark the harbor path."],
            characters=[{"name": "Mira Quill"}],
        )
        self.assertNotIn("dialogue", generated)

    def test_walk_and_explain_keep_arms_attached_to_the_torso(self):
        image = Image.new("RGBA", (180, 280), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        color = (46, 92, 140, 255)
        draw.ellipse((50, 12, 130, 92), fill=color)
        draw.rectangle((55, 88, 125, 175), fill=color)
        draw.rectangle((18, 96, 55, 168), fill=color)
        draw.rectangle((125, 96, 162, 168), fill=color)
        draw.rectangle((60, 175, 85, 262), fill=color)
        draw.rectangle((95, 175, 120, 262), fill=color)
        for gesture, phase in (("walk", 0.6), ("explain", 1.0)):
            posed, _report = pose_character(image, gesture=gesture, phase=phase, speaking=gesture == "explain", viseme="open")
            alpha = posed.getchannel("A")
            widest_gap = 0
            for y in range(110, 160):
                xs = [x for x in range(posed.width) if alpha.getpixel((x, y)) > 20]
                if not xs:
                    continue
                gap = 0
                for x in range(min(xs), max(xs)):
                    if alpha.getpixel((x, y)) <= 20:
                        gap += 1
                        widest_gap = max(widest_gap, gap)
                    else:
                        gap = 0
            self.assertLessEqual(widest_gap, 2, gesture)

    def test_torso_and_head_spans_ignore_neck_waist_and_raised_arms(self):
        from app.core.nova.creative_studio.movie_articulation import _head_span, _opaque_bbox, _torso_span

        color = (40, 90, 160, 255)
        chest = Image.new("RGBA", (180, 280), (0, 0, 0, 0))
        draw = ImageDraw.Draw(chest)
        draw.ellipse((55, 10, 125, 70), fill=color)
        draw.rectangle((78, 68, 102, 92), fill=color)
        draw.rectangle((50, 92, 130, 180), fill=color)
        draw.rectangle((18, 110, 50, 170), fill=color)
        draw.rectangle((130, 110, 162, 170), fill=color)
        draw.rectangle((60, 180, 85, 260), fill=color)
        draw.rectangle((95, 180, 120, 260), fill=color)
        bbox = _opaque_bbox(chest)
        torso_left, torso_right = _torso_span(chest, bbox)
        self.assertLessEqual(torso_left, 52)
        self.assertGreaterEqual(torso_right, 128)

        raised = Image.new("RGBA", (180, 280), (0, 0, 0, 0))
        draw = ImageDraw.Draw(raised)
        draw.ellipse((55, 12, 125, 90), fill=color)
        draw.rectangle((55, 88, 125, 175), fill=color)
        draw.rectangle((18, 20, 48, 160), fill=color)
        draw.rectangle((130, 100, 162, 168), fill=color)
        draw.rectangle((60, 175, 85, 262), fill=color)
        draw.rectangle((95, 175, 120, 262), fill=color)
        bbox = _opaque_bbox(raised)
        neck = bbox[1] + int(0.30 * (bbox[3] - bbox[1]))
        head_left, head_right = _head_span(raised, bbox, neck)
        self.assertGreaterEqual(head_left, 50)
        self.assertLessEqual(head_right, 130)

        attached = Image.new("RGBA", (180, 280), (0, 0, 0, 0))
        draw = ImageDraw.Draw(attached)
        draw.ellipse((50, 12, 130, 92), fill=color)
        draw.rectangle((55, 88, 125, 175), fill=color)
        draw.rectangle((18, 96, 55, 168), fill=color)
        draw.rectangle((125, 96, 162, 168), fill=color)
        draw.rectangle((60, 175, 85, 262), fill=color)
        draw.rectangle((95, 175, 120, 262), fill=color)
        torso_left, torso_right = _torso_span(attached, _opaque_bbox(attached))
        self.assertGreaterEqual(torso_left, 50)
        self.assertLessEqual(torso_left, 60)
        self.assertGreaterEqual(torso_right, 120)
        self.assertLessEqual(torso_right, 132)

        shoulders = Image.new("RGBA", (180, 280), (0, 0, 0, 0))
        draw = ImageDraw.Draw(shoulders)
        draw.ellipse((55, 10, 125, 78), fill=color)
        draw.rectangle((78, 76, 102, 96), fill=color)
        draw.rectangle((50, 96, 130, 180), fill=color)
        draw.rectangle((18, 96, 50, 168), fill=color)
        draw.rectangle((130, 96, 162, 168), fill=color)
        draw.rectangle((60, 180, 85, 260), fill=color)
        draw.rectangle((95, 180, 120, 260), fill=color)
        torso_left, torso_right = _torso_span(shoulders, _opaque_bbox(shoulders))
        self.assertGreaterEqual(torso_left, 46)
        self.assertLessEqual(torso_left, 56)
        self.assertGreaterEqual(torso_right, 124)
        self.assertLessEqual(torso_right, 136)

        robe = Image.new("RGBA", (180, 280), (0, 0, 0, 0))
        draw = ImageDraw.Draw(robe)
        draw.ellipse((55, 10, 125, 70), fill=color)
        draw.polygon([(30, 80), (150, 80), (160, 200), (20, 200)], fill=color)
        draw.rectangle((60, 200, 85, 260), fill=color)
        draw.rectangle((95, 200, 120, 260), fill=color)
        torso_left, torso_right = _torso_span(robe, _opaque_bbox(robe))
        self.assertLessEqual(torso_left, 36)
        self.assertGreaterEqual(torso_right, 144)

        slab = Image.new("RGBA", (120, 180), color)
        torso_left, torso_right = _torso_span(slab, _opaque_bbox(slab))
        self.assertGreater(torso_left, 20)
        self.assertLess(torso_right, 100)

    def test_short_scene_dialogue_does_not_outrun_the_scene_clock(self):
        from app.core.nova.creative_studio.director_movie_bridge import _local_dialogue_wav
        from app.core.nova.creative_studio.movie_quality import wav_levels

        fitted = _local_dialogue_wav("Go.", self.work / "short-line.wav", 0.12)
        self.assertLessEqual(wav_levels(fitted)["duration_seconds"], 0.12)

    def test_cutout_keeps_original_opaque_coverage(self):
        art = _figure(self.work / "coverage.png", (40, 90, 160))
        sprite = Image.open(art).convert("RGBA")
        posed, _report = pose_character(sprite, gesture="walk", phase=0.0)
        original = sum(1 for px in sprite.getchannel("A").tobytes() if px > 20)
        kept = sum(1 for px in posed.getchannel("A").tobytes() if px > 20)
        self.assertGreater(kept, int(original * 0.85))
