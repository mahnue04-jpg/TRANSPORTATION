"""Regression: preserved chapter time bases during opening-GOP repair."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from app.core.nova.creative_studio.director_media import (
    probe_media, repair_chapter_open_seams,
)

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class DirectorSeamClockTests(unittest.TestCase):
    def test_six_short_chapters_keep_video_and_audio_clocks_aligned(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            parts = []
            for i, color in enumerate(("red", "blue", "green", "yellow", "orange", "purple")):
                part = root / f"part-{i}.mp4"
                subprocess.run([
                    "ffmpeg", "-v", "error", "-y",
                    "-f", "lavfi", "-i", f"color=c={color}:s=320x240:r=10",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                    "-t", "2", "-c:v", "libx264", "-g", "10", "-keyint_min", "10",
                    "-pix_fmt", "yuv420p", "-video_track_timescale", "10240",
                    "-c:a", "aac", str(part),
                ], check=True, capture_output=True)
                parts.append(part)
            output = root / "joined.mp4"
            repair_chapter_open_seams(parts, output, work=root / "join")
            data = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_streams", "-show_format",
                "-of", "json", str(output),
            ]))
            streams = {row["codec_type"]: row for row in data["streams"]}
            self.assertLess(abs(float(data["format"]["duration"]) - 12.0), 0.35)
            self.assertLess(abs(float(streams["video"]["duration"]) -
                                float(streams["audio"]["duration"])), 0.35)
            self.assertEqual(probe_media(output)["video"]["time_base"], "1/10240")
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(output),
                            "-f", "null", "-"], check=True, capture_output=True)
