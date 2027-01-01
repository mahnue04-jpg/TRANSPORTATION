"""Focused offline regression checks for Movie Studio validation corrections.

These use synthetic geometry/PCM only; no production art, real voices or provider calls.
"""
from __future__ import annotations

import array
import math
import subprocess
import tempfile
import unittest
from unittest import mock
import wave
from pathlib import Path

from PIL import Image

from app.core.nova.creative_studio.movie_encode import encode_imported_movie, voice_activity_visemes
from app.core.nova.creative_studio.movie_render import MovieRenderError, build_render_plan, render_imported_frame
from app.core.nova.creative_studio.movie_studio import RELEASE_STOP_ACTIVE, production_gate


class ValidationCorrections(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.work = Path(self.temp.name)
        self.art = self.work / "actor.png"
        Image.new("RGBA", (64, 96), (220, 20, 20, 255)).save(self.art)
        self.cast = [{"id": "a", "name": "Fixture A", "source": "imported_character_library",
                      "image_path": str(self.art), "role": "main", "relative_height": 1.0, "rig": {}}]
        self.scene = {"index": 1, "cast": self.cast, "duration_seconds": 1.0,
                      "camera": "static", "speaker_id": "a"}

    def tearDown(self):
        self.temp.cleanup()

    def encode(self, **changes):
        scene = {**self.scene, **changes}
        if not scene.get("dialogue_path") and not scene.get("soundtrack_path"):
            from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
            bed = self.work / "bed.wav"
            write_synthetic_tone_wav(bed, seconds=max(1.0, float(scene.get("duration_seconds") or 1.0)), frequency=196, amplitude=0.2)
            scene["soundtrack_path"] = str(bed)
        return encode_imported_movie({"scenes": [scene]},
                                     self.work / "test.mp4", width=160, height=90, fps=12)

    def voice(self, *, active_start=0.25, active_end=0.75, length=1.0):
        path = self.work / "voice.wav"
        rate = 24000
        samples = array.array("h", (int(6000 * math.sin(2 * math.pi * 220 * n / rate))
                                     if active_start <= n / rate < active_end else 0
                                     for n in range(round(rate * length))))
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(samples.tobytes())
        return path

    def test_reference_sheet_pose_selection_preserves_source_and_alpha(self):
        from app.core.nova.creative_studio.movie_render import _source_sprite
        sheet = Image.new("RGBA", (120, 100), (0, 0, 255, 255))
        sheet.paste((250, 0, 0, 255), (0, 0, 60, 100))
        sheet.paste((250, 0, 0, 100), (10, 10, 30, 30))
        sheet.save(self.art)
        before = self.art.read_bytes()
        actor = {**self.cast[0], "image_asset_id": "original", "rig": {
            "source_image_asset_id": "original",
            "source_crop": {"left": 0, "top": 0, "right": 0.5, "bottom": 1},
            "source_outline": [[0, 0], [1, 0], [0, 1]],
        }}
        sprite = _source_sprite(actor)
        self.assertEqual(sprite.size, (60, 100))
        self.assertEqual(sprite.getpixel((20, 20)), (250, 0, 0, 100))
        self.assertEqual(sprite.getpixel((59, 99)), (0, 0, 0, 0))
        self.assertEqual(self.art.read_bytes(), before)
        frame = render_imported_frame({**self.scene, "cast": [actor]}, width=160, height=90)
        self.assertFalse(any(b > 220 and r < 20 for (r, g, b) in frame.getdata()))
        self.assertTrue(any(r > 220 and b < 20 for (r, g, b) in frame.getdata()))

    def test_reference_sheet_invalid_or_stale_selection_fails_closed(self):
        from app.core.nova.creative_studio.movie_render import _source_sprite
        rig = {"source_image_asset_id": "original",
               "source_crop": {"left": 0, "top": 0, "right": 0.5, "bottom": 1}}
        actor = {**self.cast[0], "image_asset_id": "original", "rig": rig}
        for bad in (
            {**actor, "image_asset_id": "replacement"},
            {**actor, "rig": {**rig, "source_crop": {"left": 0.9, "top": 0, "right": 0.5, "bottom": 1}}},
            {**actor, "rig": {**rig, "source_outline": [[0, 0], [1, 2], [0, 1]]}},
        ):
            with self.assertRaises(MovieRenderError) as caught:
                _source_sprite(bad)
            self.assertEqual(caught.exception.code, "SPRITE_SELECTION_INVALID")

    def test_full_size_artwork_is_read_once_and_parts_keep_their_proportion(self):
        from unittest import mock
        from app.core.nova.creative_studio import movie_render
        Image.new("RGB", (900, 1200), (250, 0, 0)).save(self.art)
        part = self.work / "arm.png"
        Image.new("RGBA", (300, 300), (0, 0, 250, 255)).save(part)
        actor = {**self.cast[0], "rig": {"parts": [
            {"name": "badge", "image_path": str(part), "resolved": True, "pivot_x": 0.5, "pivot_y": 0.5}]}}
        movie_render.release_sprite_cache()
        self.addCleanup(movie_render.release_sprite_cache)
        opened = movie_render._open_rgba
        with mock.patch.object(movie_render, "_open_rgba", side_effect=opened) as reads:
            for index in range(5):
                frame = render_imported_frame(
                    {**self.scene, "cast": [actor], "camera": "static"}, width=320, height=180, frame_index=index)
        self.assertEqual(reads.call_count, 2)
        red = sum(r > 200 and b < 60 for r, g, b in frame.getdata())
        blue = sum(b > 200 and r < 60 for r, g, b in frame.getdata())
        # The part covers 300x300 of the 900x1200 artwork.
        self.assertGreater(blue, 50)
        self.assertAlmostEqual(blue / (red + blue), 1 / 12, delta=0.04)

    def test_audio_clock_rests_in_silent_windows(self):
        voice = self.voice()
        shapes = voice_activity_visemes(voice, self.work, frames=12, fps=12)
        self.assertEqual(shapes[:3], ["rest"] * 3)
        self.assertTrue(all(shape != "rest" for shape in shapes[3:9]))
        self.assertEqual(shapes[9:], ["rest"] * 3)
        result = self.encode(dialogue="Synthetic utterance fixture", dialogue_path=str(voice), voice_id="v")
        self.assertTrue(result["movie_encoded"] if "movie_encoded" in result else Path(result["output"]).is_file())
        self.assertEqual(result["timed_dialogue_scenes"], 1)
        self.assertIn(result["audio_timing"], {"waveform_activity", "speech_text_aligned"})
        self.assertTrue(result["speech_driven_lip_sync"])
        self.assertTrue(result["articulated_character_animation"])
        self.assertFalse(result["whole_image_transform"])
        self.assertTrue(RELEASE_STOP_ACTIVE)
        self.assertFalse(production_gate({})["production_allowed"])

    def test_missing_voice_is_not_silent_success(self):
        with self.assertRaises(MovieRenderError) as caught:
            self.encode(dialogue="Actual voice is missing")
        self.assertEqual(caught.exception.code, "DIALOGUE_AUDIO_REQUIRED")
        self.assertFalse((self.work / "test.mp4").exists())

    def test_silent_audio_and_audible_truncation_are_rejected(self):
        with self.assertRaises(MovieRenderError) as caught:
            self.encode(dialogue="Silent", dialogue_path=str(self.voice(active_start=2, active_end=3)))
        self.assertEqual(caught.exception.code, "DIALOGUE_SILENT")
        with self.assertRaises(MovieRenderError) as caught:
            self.encode(dialogue="Too long", duration_seconds=0.25, dialogue_path=str(self.voice()))
        self.assertEqual(caught.exception.code, "DIALOGUE_TOO_LONG")

    def test_mismatched_speaker_and_voice_fail_closed(self):
        voice = self.voice()
        with self.assertRaises(MovieRenderError) as caught:
            self.encode(dialogue="Wrong speaker", dialogue_path=str(voice), dialogue_speaker_ids=["a", "b"])
        self.assertEqual(caught.exception.code, "DIALOGUE_SPEAKER_MISMATCH")
        with self.assertRaises(MovieRenderError) as caught:
            self.encode(dialogue="Wrong voice", dialogue_path=str(voice), voice_speaker_matches=False)
        self.assertEqual(caught.exception.code, "DIALOGUE_VOICE_MISMATCH")

    def test_export_is_immutable_and_exactly_bounded(self):
        from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
        bed = self.work / "bed-export.wav"
        write_synthetic_tone_wav(bed, seconds=2.0, frequency=196, amplitude=0.2)
        voiced = {**self.scene, "soundtrack_path": str(bed)}
        plan = {"scenes": [voiced, {**voiced, "index": 2}]}
        output = self.work / "frozen.mp4"
        result = encode_imported_movie(plan, output, width=160, height=90, max_seconds=1.25)
        prior = output.read_bytes()
        self.assertEqual(result["frame_count"], 15)
        self.assertLessEqual(result["duration_seconds"], 1.25)
        self.assertTrue(result["truncated"])
        with self.assertRaises(MovieRenderError) as caught:
            encode_imported_movie(plan, output, width=160, height=90, max_seconds=1.25)
        self.assertEqual(caught.exception.code, "EXPORT_EXISTS")
        self.assertEqual(output.read_bytes(), prior)

    def test_fractional_duration_keeps_dialogue_that_fits_the_scene(self):
        voice = self.voice(active_start=0.1, active_end=1.0, length=1.02)
        shapes = voice_activity_visemes(voice, self.work, frames=12, fps=12)
        self.assertEqual(len(shapes), 12)
        result = self.encode(duration_seconds=1.04, dialogue="Fits the scene", dialogue_path=str(voice), voice_id="v")
        self.assertGreaterEqual(result["frame_count"], 13)

    def test_validation_cap_keeps_earlier_scenes_when_later_dialogue_cannot_finish(self):
        voice = self.voice(active_start=0.1, active_end=0.9, length=1.0)
        from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
        bed = self.work / "bed-cap.wav"
        write_synthetic_tone_wav(bed, seconds=2.0, frequency=196, amplitude=0.2)
        plan = {"scenes": [
            {**self.scene, "soundtrack_path": str(bed)},
            {**self.scene, "index": 2, "duration_seconds": 1.0, "dialogue": "Later line", "dialogue_path": str(voice), "voice_id": "v"},
        ]}
        result = encode_imported_movie(plan, self.work / "capped.mp4", width=160, height=90, fps=12, max_seconds=1.25)
        self.assertEqual(result["frame_count"], 12)
        self.assertTrue(result["truncated"])

    def test_speaking_cast_keeps_the_speaker_in_every_segment(self):
        from app.core.nova.creative_studio.movie_render import _segments_for_scene
        segments = _segments_for_scene(["a", "b", "c", "d", "e"], 2, "a", True)
        self.assertTrue(segments)
        self.assertTrue(all("a" in segment for segment in segments))
        self.assertTrue(all(len(segment) <= 2 for segment in segments))
        self.assertEqual({item for segment in segments for item in segment}, {"a", "b", "c", "d", "e"})

    def test_segmentation_cannot_extend_validation_duration(self):
        cast = [{**self.cast[0], "id": key} for key in ("a", "b", "c")]
        with self.assertRaises(MovieRenderError) as caught:
            self.encode(cast=cast, segments=[["a"], ["b"], ["c"]], duration_seconds=0.1)
        self.assertEqual(caught.exception.code, "SEGMENT_DURATION_REQUIRED")

    def test_foreground_resolves_and_composites(self):
        bg = self.work / "bg.png"
        fg = self.work / "fg.png"
        Image.new("RGB", (160, 90), (10, 40, 10)).save(bg)
        overlay = Image.new("RGBA", (160, 90), (0, 0, 0, 0))
        overlay.paste((10, 230, 10, 255), (0, 0, 160, 10))
        overlay.save(fg)
        pkg = {"characters": [{"id": "a", "name": "Fixture A", "image_asset_id": "image", "image_url": "art"}],
               "environments": [{"id": "e", "image_url": "bg", "foreground_url": "fg"}],
               "scenes": [{"index": 1, "character_ids": ["a"], "environment_id": "e", "camera": "static"}]}
        files = {"art": self.art, "bg": bg, "fg": fg}
        plan = build_render_plan(pkg, resolve_path=files.get)
        self.assertTrue(plan["ready"])
        self.assertEqual(plan["scenes"][0]["foreground_path"], str(fg))
        frame = render_imported_frame(plan["scenes"][0], width=160, height=90)
        self.assertEqual(frame.getpixel((15, 5)), (10, 230, 10))
        fg.unlink()
        self.assertFalse(build_render_plan(pkg, resolve_path=files.get)["ready"])

    def test_partial_rig_preserves_original_and_actor_travels(self):
        piece = self.work / "part.png"
        Image.new("RGBA", (12, 16), (0, 200, 0, 255)).save(piece)
        cast = [{**self.cast[0], "rig": {"parts": [{"name": "right_arm", "resolved": True,
                                                       "image_path": str(piece), "pivot_x": 0.65, "pivot_y": 0.35}]}}]
        scene = {**self.scene, "cast": cast, "movement": {"actors": {"a": {"gesture": "walk", "start_x": -0.12, "end_x": 0.12}}}}
        first = render_imported_frame(scene, width=320, height=180, frame_index=0, scene_progress=0)
        last = render_imported_frame(scene, width=320, height=180, frame_index=12, scene_progress=1)
        def red_x(frame):
            coords = [(x, y) for y in range(frame.height) for x in range(frame.width)
                      if (lambda rgb: rgb[0] > 160 and rgb[1] < 60 and rgb[2] < 60)(frame.getpixel((x, y)))]
            self.assertGreater(len(coords), 200)
            return sum(x for x, _ in coords) / len(coords)
        self.assertGreater(red_x(last) - red_x(first), 40)



from app.core.nova.creative_studio.movie_dialogue import line_binding, prepare_dialogue_validation
from app.core.nova.creative_studio.movie_studio import MovieStudioError
from app.core.nova.creative_studio import movie_encode
from app.core.nova.creative_studio.soundtrack import _ffmpeg

class MovieDialogueLinesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        art = self.root / "actor.png"
        Image.new("RGBA", (64, 96), (200, 20, 20, 255)).save(art)
        self.cast = [{"id": "a", "name": "A", "image_path": str(art), "relative_height": 1.0,
                      "rig": {}, "role": "main", "source": "imported_character_library"}]
        self.package = {"characters": [{"id":"a","name":"A"}], "voices": [], "dialogue": []}
        self.plan = {"scenes": [{"index": i, "cast": self.cast, "speaker_id":"a",
                                 "duration_seconds": 15, "environment_name": f"scene {i}"}
                                for i in range(1, 7)]}
        for number in range(1, 17):
            offscreen = number in (4, 10, 16)
            speaker = "Offscreen" if offscreen else "A"
            row = {"line": f"line {number}", "character": speaker, "scene": min((number-1)//3+1, 6),
                   "character_id": "" if offscreen else "a"}
            self.package["dialogue"].append(row)
            voice = self.root / f"{number}.wav"
            with wave.open(str(voice), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
                w.writeframes(array.array("h", (int(4000*math.sin(2*math.pi*220*n/24000))
                                                 for n in range(9600))).tobytes())
            binding=line_binding(self.package, number, speaker, 2, offscreen)
            self.package["voices"].append({"id":f"v{number}", "url":str(voice), "line_binding":binding})
        # 16 lines / 6 scene groups. Four repeated speakers retain individual clips.

    def test_distinct_recordings_and_full_private_encode(self):
        prepared = prepare_dialogue_validation(self.package, self.plan, Path)
        self.assertEqual(len(self.plan["scenes"]), 6)
        self.assertEqual(len(prepared["scenes"]), 16)
        self.assertEqual([s["voice_id"] for s in prepared["scenes"]], [f"v{i}" for i in range(1,17)])
        self.assertEqual(sum(s["offscreen_dialogue"] for s in prepared["scenes"]), 3)
        self.assertEqual(prepared["scenes"][3]["speaker_id"], "")
        result = encode_imported_movie(prepared, self.root/"validation.mp4", width=160, height=90, fps=6, max_seconds=90)
        self.assertEqual(result["timed_dialogue_scenes"], 16)
        self.assertEqual(result["duration_seconds"], 32)
        self.assertFalse(result["truncated"])
        self.assertTrue(result["release_stop"])
        self.assertFalse(result["production_allowed"])
        self.assertFalse(production_gate(self.package)["production_allowed"])

    def test_missing_and_stale_line_fail_closed(self):
        self.package["dialogue"][2]["line"] = "changed"
        with self.assertRaises(MovieRenderError) as caught:
            prepare_dialogue_validation(self.package, self.plan, Path)
        self.assertEqual(caught.exception.code, "DIALOGUE_AUDIO_REQUIRED")

    def test_offscreen_requires_explicit_consent_and_matching_speaker(self):
        with self.assertRaises(MovieStudioError):
            line_binding(self.package, 4, "A", 2, True)
        with self.assertRaises(MovieStudioError):
            line_binding(self.package, 4, "Offscreen", 2, False)
        with self.assertRaises(MovieStudioError):
            line_binding(self.package, 1, "A", 2, True)

    def test_wrong_cast_rejected(self):
        self.plan["scenes"][0]["cast"] = []
        with self.assertRaises(MovieRenderError) as caught:
            prepare_dialogue_validation(self.package, self.plan, Path)
        self.assertEqual(caught.exception.code, "DIALOGUE_SPEAKER_REQUIRED")

    def small(self, lines, scenes=1, cast=None, **scene):
        """Record lines of (speaker, seconds[, scene]) in a new project."""
        cast = cast or self.cast
        ids = {row["name"]: row["id"] for row in cast}
        self.package.update(characters=[{"id": row["id"], "name": row["name"]} for row in cast], voices=[])
        self.package["dialogue"] = [
            {"line": f"line {n}", "character": who, "scene": (rest or [1])[0], "character_id": ids[who]}
            for n, (who, _, *rest) in enumerate(lines, 1)]
        for n, (who, seconds, *_) in enumerate(lines, 1):
            self.package["voices"].append({"id": f"v{n}", "url": str(self.root / "1.wav"),
                                           "line_binding": line_binding(self.package, n, who, seconds, False)})
        self.plan = {"scenes": [{"index": i, "cast": cast, "speaker_id": cast[0]["id"], "duration_seconds": 1, **scene}
                                for i in range(1, scenes + 1)]}
        return self.package, self.plan

    def refused(self, code, *args):
        with self.assertRaises((MovieRenderError, MovieStudioError)) as caught:
            prepare_dialogue_validation(*args, Path)
        self.assertEqual(caught.exception.code, code)
        return str(caught.exception)

    def test_movie_pcm_preserves_active_bed_with_silent_sidechain_and_effect(self):
        from app.core.nova.creative_studio.movie_render import mix_scene_audio
        def stem(name, count, frequency, audible):
            dest = self.root / name
            with wave.open(str(dest), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(24000)
                raw = array.array("h", (
                    int(18000 * math.sin(2 * math.pi * frequency * i / 24000))
                    if audible(i) else 0 for i in range(count)
                ))
                handle.writeframes(raw.tobytes())
            return dest
        voice = stem("quiet-voice.wav", 24000, 220, lambda i: i < 4800)
        bed = stem("delayed-bed.wav", 24000, 1000, lambda i: i >= 12000)
        effect = stem("silent-effect.wav", 24000, 3000, lambda i: False)
        originals = [p.read_bytes() for p in (voice, bed, effect)]
        output = self.root / "pcm-mix.wav"
        result = mix_scene_audio(dialogue_wav=voice, soundtrack_path=bed,
                                 sfx_path=effect, output_wav=output)
        self.assertTrue(result["soundtrack_mixed"])
        self.assertEqual(result["duration_seconds"], 1.0)
        with wave.open(str(output), "rb") as handle:
            samples = array.array("h", handle.readframes(handle.getnframes()))
        self.assertGreater(max(map(abs, samples[:4800])), 10000)
        self.assertGreater(max(map(abs, samples[18000:])), 2000)
        self.assertLessEqual(max(map(abs, samples)), 31129)
        self.assertEqual([p.read_bytes() for p in (voice, bed, effect)], originals)

    def test_scene_audio_continues_across_its_lines(self):
        def tone(name, seconds, hertz, start, end):
            with wave.open(str(self.root / name), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
                w.writeframes(array.array("h", (
                    int(20000 * math.sin(2 * math.pi * hertz * n / 24000)) if start <= n / 24000 < end else 0
                    for n in range(int(seconds * 24000)))).tobytes())
            return str(self.root / name)
        package, plan = self.small(
            [("A", 1), ("A", 1)], transition="cut",
            soundtrack_id="m", soundtrack_path=tone("bed.wav", 2, 1000, 1.5, 2),
            sfx_id="s", sfx_path=tone("fx.wav", 0.4, 3000, 0, 0.4))
        output = self.root / "audio.mp4"
        # The music was once lost on a CI runner and not reproduced, so report its peak at every step.
        steps = []
        fit = movie_encode._fit_wav

        def recorded(source, dest, *args):
            fit(source, dest, *args)
            for path in (source, dest):
                with wave.open(str(path)) as handle:
                    data = array.array("h", handle.readframes(handle.getnframes()))
                steps.append(f"{Path(path).name}: {len(data) / 24000:.2f}s peak {max(map(abs, data[12000:]), default=0)} after 0.5s")
            return dest
        with mock.patch.object(movie_encode, "_fit_wav", recorded):
            encode_imported_movie(prepare_dialogue_validation(package, plan, Path), output, width=160, height=90, max_seconds=90)
        decoded = self.root / "out.wav"
        subprocess.run([_ffmpeg(), "-y", "-i", str(output), "-ac", "1", "-ar", "24000", str(decoded)], check=True, capture_output=True)
        with wave.open(str(decoded)) as handle:
            samples = array.array("h", handle.readframes(handle.getnframes()))
        steps.append(f"movie: {len(samples) / 24000:.2f}s peak {max(map(abs, samples[36000:]), default=0)} after 1.5s")

        def level(hertz, start, end):
            part = samples[int(start * 24000):int(end * 24000)]
            real = sum(v * math.cos(2 * math.pi * hertz * n / 24000) for n, v in enumerate(part))
            imaginary = sum(v * math.sin(2 * math.pi * hertz * n / 24000) for n, v in enumerate(part))
            return math.hypot(real, imaginary) / len(part)
        self.assertGreater(level(3000, 0.05, 0.35), 20 * level(3000, 1.05, 1.35), steps)
        self.assertGreater(level(1000, 1.6, 1.95), 20 * level(1000, 0.6, 0.95), steps)

    def test_ninety_second_limit_counts_whole_frames(self):
        exact = prepare_dialogue_validation(*self.small([("A", 5)] * 18), Path)
        self.assertEqual(len(exact["scenes"]), 18)
        # 90.0 seconds as typed, but every line rounds up to the next frame.
        self.refused("DIALOGUE_LIMIT", *self.small([("A", 4.99), ("A", 5.01)] * 9))

    def test_long_form_keeps_all_recordings_without_relaxing_legacy_limit(self):
        package, plan = self.small([("A", 20)] * 90)
        with self.assertRaises(MovieRenderError):
            prepare_dialogue_validation(package, plan, Path)
        prepared = prepare_dialogue_validation(package, plan, Path, long_form=True)
        self.assertEqual(len(prepared["scenes"]), 90)
        self.assertEqual(sum(shot["duration_seconds"] for shot in prepared["scenes"]), 1800)
        self.assertEqual(len(plan["scenes"]), 1)

    def test_storyboard_dialogue_can_use_the_scene_voice(self):
        package, plan = self.small([("A", 1)], scenes=2)
        plan["scenes"][1].update(dialogue="Storyboard only.", dialogue_path="")
        self.assertIn("Scene 2", self.refused("DIALOGUE_AUDIO_REQUIRED", package, plan))
        plan["scenes"][1]["dialogue_path"] = str(self.root / "1.wav")
        self.assertEqual(len(prepare_dialogue_validation(package, plan, Path)["scenes"]), 2)

    def test_recording_uses_the_assigned_characters_name(self):
        package, _ = self.small([("A", 1)])
        package["dialogue"][0]["character"] = "Narrator"
        self.assertEqual(line_binding(package, 1, "A", 1, False)["character"], "Narrator")
        with self.assertRaises(MovieStudioError):
            line_binding(package, 1, "Narrator", 1, False)

    def test_lines_out_of_storyboard_order_are_refused_before_recording(self):
        with self.assertRaises(MovieStudioError) as caught:
            self.small([("A", 1, 2), ("A", 1, 1)], scenes=2)
        self.assertEqual(caught.exception.code, "DIALOGUE_ORDER")
        self.assertIn("Line 2 is in scene 1", str(caught.exception))

    def test_short_lines_share_a_large_cast(self):
        cast = [{**self.cast[0], "id": f"c{n}", "name": f"C{n}"} for n in range(7)]
        budget = {"resource_budget": {"safe_character_count": 2}}  # the speaker plus one of six others
        lines = prepare_dialogue_validation(*self.small([("C0", 0.25), ("C0", 0.25)], cast=cast, **budget), Path)["scenes"]
        self.assertEqual([len(shot["segments"]) for shot in lines], [3, 3])
        seen = [set().union(*shot["segments"]) for shot in lines]
        self.assertEqual(seen[0] | seen[1], {row["id"] for row in cast})
        self.assertTrue(all("c0" in group for shot in lines for group in shot["segments"]))
        self.refused("SEGMENT_DURATION_REQUIRED", *self.small([("C0", 0.25)], cast=cast, **budget))

    def test_low_memory_keeps_a_small_cast_together(self):
        from app.core.nova.creative_studio.movie_capacity import resource_budget
        for memory in (128, 384):
            self.assertGreaterEqual(resource_budget(3, memory)["safe_character_count"], 12)

    def test_legacy_scene_limit_is_unchanged(self):
        self.assertIs(prepare_dialogue_validation({"voices":[]}, self.plan, Path), self.plan)



class ValidationJobQueueTests(unittest.TestCase):
    """The HTTP queue does not hold a request open for the encoder."""

    def test_queue_and_reload_deduplicate_without_running_encoder(self):
        from types import SimpleNamespace
        from fastapi import BackgroundTasks
        from importlib import import_module
        routes = import_module('app.core.nova.creative_studio.router')
        job = SimpleNamespace(id="job-test", kind="movie_validation_encode", status="QUEUED",
                              created_at="2026-12-29T00:00:00Z", result_asset_ids=[])
        job.as_dict = lambda: {"id": job.id, "status": job.status}
        service = mock.Mock()
        service.store.list_jobs.return_value = []
        service.movie_studio_render_plan.return_value = {"ready": True}
        service._start_job.return_value = job
        service._finish_job.return_value = job
        user = SimpleNamespace(user_id="owner-test")
        tasks = BackgroundTasks()
        with mock.patch.object(routes, "get_service", return_value=service), mock.patch.object(routes, "_require_owner"), mock.patch.object(routes, "_movie_validation_workers", set()):
            result = routes.queue_movie_validation("project-test", tasks, user, None)
            self.assertEqual(result["job"]["status"], "QUEUED")
            self.assertTrue(result["release_stop"])
            self.assertFalse(result["production_allowed"])
            self.assertEqual(len(tasks.tasks), 1)
            service.validation_encode_movie_studio.assert_not_called()
            service.store.list_jobs.return_value = [job]
            again = routes.queue_movie_validation("project-test", tasks, user, None)
            self.assertTrue(again["already_running"])
            self.assertEqual(len(tasks.tasks), 1)
            status = routes.movie_validation_job_status("project-test", user, None)
            self.assertEqual(status["job"]["id"], job.id)
            service._start_job.assert_called_once()
            service.validation_encode_movie_studio.assert_not_called()

    def test_stale_job_is_reported_without_automatically_restarting(self):
        from types import SimpleNamespace
        from importlib import import_module
        routes = import_module('app.core.nova.creative_studio.router')
        job = SimpleNamespace(id="stale-test", kind="movie_validation_encode", status="RUNNING",
                              created_at="2026-12-29T00:00:00Z", result_asset_ids=[])
        service = mock.Mock()
        service.store.list_jobs.return_value = [job]
        service._studio_job_is_stale.return_value = True
        failed = SimpleNamespace(status="ERROR")
        service._finish_job.return_value = failed
        with mock.patch.object(routes, "_movie_validation_workers", set()):
            self.assertIs(routes._latest_movie_validation_job(service, "owner-test", "project-test"), failed)
        service._start_job.assert_not_called()
        service.validation_encode_movie_studio.assert_not_called()

if __name__ == "__main__":
    unittest.main()




import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image

from app.core.nova.creative_studio.movie_long_form import plan_chunks, encode_segmented_movie
from app.core.nova.creative_studio.movie_render import MovieRenderError


class LongFormTest(unittest.TestCase):
    def test_chunks_keep_whole_lines_and_audio_clock(self):
        plan = {"scenes": [{"index": i+1, "source_scene": 1 if i < 4 else 2,
                            "duration_seconds": 20} for i in range(6)]}
        chunks, frames = plan_chunks(plan)
        self.assertEqual([len(c) for c in chunks], [3, 3])
        self.assertEqual(frames, 120 * 12)
        self.assertEqual([s["_long_audio_offset"] for c in chunks for s in c],
                         [0, 20, 40, 60, 0, 20])
        self.assertEqual([s["index"] for c in chunks for s in c], list(range(1, 7)))

    def test_full_1800_second_plan_and_limits(self):
        chunks, frames = plan_chunks({"scenes": [{"duration_seconds": 20} for _ in range(90)]})
        self.assertEqual(len(chunks), 30)
        self.assertEqual(frames, 1800 * 12)
        for scenes in [[{"duration_seconds": 61}], [{"duration_seconds": 60}] * 31]:
            with self.assertRaises(MovieRenderError):
                plan_chunks({"scenes": scenes})

    def test_real_two_chunk_mp4(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "long.mp4"
            from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
            bed = Path(directory) / "bed.wav"
            write_synthetic_tone_wav(bed, seconds=92, frequency=180, amplitude=0.22)
            plan = {"scenes": [{"index": 1, "duration_seconds": 46, "soundtrack_path": str(bed)},
                               {"index": 2, "duration_seconds": 46, "soundtrack_path": str(bed)}]}
            # Real ffmpeg encode/concat with a small original synthetic test frame,
            # not character or audio evidence from the owner's film.
            def _frame(scene, **kw):
                scene["_articulation_reports"] = [{
                    "articulated": True, "whole_image_transform": False,
                    "parts_moved": 3, "max_part_angle": 12.0,
                }]
                return Image.new("RGB", (kw["width"], kw["height"]), (scene["index"] * 70, 120, 150))
            with patch("app.core.nova.creative_studio.movie_encode.render_imported_frame", side_effect=_frame):
                result = encode_segmented_movie(plan, output, width=96, height=54, fps=1)
            self.assertEqual(result["frame_count"], 92)
            self.assertEqual(result["duration_seconds"], 92)
            self.assertEqual(result["chunk_count"], 2)
            self.assertTrue(result["release_stop"])
            self.assertFalse(result["truncated"])
            self.assertTrue(output.is_file())
            with self.assertRaises(MovieRenderError):
                encode_segmented_movie(plan, output, width=96, height=54, fps=1)

    def test_failed_later_chunk_preserves_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "long.mp4"
            plan = {"scenes": [{"index": 1, "duration_seconds": 46},
                               {"index": 2, "duration_seconds": 46}]}
            with patch("app.core.nova.creative_studio.movie_long_form.encode_imported_movie",
                       side_effect=[{"truncated": False, "scene_count": 1, "frame_count": 46},
                                    MovieRenderError("FAIL", "failed")]):
                with self.assertRaises(MovieRenderError):
                    encode_segmented_movie(plan, output, fps=1)
            self.assertFalse(output.exists())
            self.assertEqual(list(Path(directory).iterdir()), [])


